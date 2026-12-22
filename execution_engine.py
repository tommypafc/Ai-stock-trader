import json
import math
import pandas as pd
import exchange_calendars as xcals

from market_data import get_stock_data
from paper_trader import get_open_positions
from autonomous_agent import run_agent


CALENDAR = xcals.get_calendar("XNYS")

STOCKS = {
    "AAPL", "MSFT", "NVDA", "AMZN",
    "TSLA", "GOOGL", "META", "AMD"
}


def latest_completed_session():

    now = pd.Timestamp.now(tz="UTC")

    today = pd.Timestamp(
        now.tz_convert("America/New_York").date()
    )

    session = CALENDAR.date_to_session(
        today,
        direction="previous"
    )

    if now < CALENDAR.session_close(session):
        session = CALENDAR.previous_session(session)

    return str(session.date())


def next_trading_session(session):

    return str(
        CALENDAR.next_session(
            pd.Timestamp(session)
        ).date()
    )


def previous_trading_session(session):

    return str(
        CALENDAR.previous_session(
            pd.Timestamp(session)
        ).date()
    )


def execution_enabled(db):

    settings = db.rpc(
        "get_agent_settings", {}
    ).execute().data

    return bool(
        settings and
        settings.get("auto_execution_enabled")
    )


def get_session_bar(symbol, session):

    data = get_stock_data(symbol).copy()

    dates = pd.to_datetime(
        data["date"]
    ).dt.strftime("%Y-%m-%d")

    rows = data[dates == session]

    if len(rows) != 1:
        return None

    row = rows.iloc[0]

    bar = {
        key: float(row[key])
        for key in ["open", "high", "low", "close"]
    }

    if not all(
        math.isfinite(v) and v > 0
        for v in bar.values()
    ):
        return None

    if not (
        bar["low"] <= bar["open"] <= bar["high"]
        and
        bar["low"] <= bar["close"] <= bar["high"]
    ):
        return None

    return bar


def require_session_bar(symbol, session):

    bar = get_session_bar(symbol, session)

    if bar is None:
        raise ValueError(
            f"Missing market data for "
            f"{symbol} on {session}"
        )

    return bar


def validate_scan(result, session):

    scan = result["scan"]

    if len(scan) != len(STOCKS):
        raise ValueError("Incomplete market scan")

    if set(scan["Stock"]) != STOCKS:
        raise ValueError("Missing stock data")

    if not scan["Status"].eq("OK").all():
        raise ValueError("Market data incomplete")

    if not scan["Data date"].eq(session).all():
        raise ValueError("Outdated market data")


def evaluate_exit(position, bar):

    stop = float(position["stop_loss"])
    target = float(position["take_profit"])

    if bar["open"] <= stop:
        return bar["open"], "Stop loss gap"

    if bar["open"] >= target:
        return bar["open"], "Take profit gap"

    if bar["low"] <= stop:
        return stop, "Stop loss"

    if bar["high"] >= target:
        return target, "Take profit"

    return None, "Hold"


def preview_execution(db):

    session = latest_completed_session()

    positions = get_open_positions(db)

    pending = db.rpc(
        "get_pending_orders", {}
    ).execute().data or []

    actions = []

    for position in positions:

        if not position.get("managed_by_agent"):
            continue

        symbol = position["symbol"]

        entry = position.get("entry_session")
        previous = position.get(
            "last_processed_session"
        )

        if not entry or entry > session:
            continue

        if previous and previous >= session:
            continue

        try:

            bar = require_session_bar(
                symbol, session
            )

            price, reason = evaluate_exit(
                position, bar
            )

            actions.append({
                "Stock": symbol,
                "Action": (
                    "SELL PREVIEW"
                    if price is not None
                    else "HOLD"
                ),
                "Price": (
                    price if price is not None
                    else bar["close"]
                ),
                "Reason": reason
            })

        except Exception as error:

            actions.append({
                "Stock": symbol,
                "Action": "SKIP",
                "Reason": str(error)
            })

    for order in pending:

        symbol = order["symbol"]
        execution_date = order["execution_date"]

        if execution_date < session:

            actions.append({
                "Stock": symbol,
                "Action": "EXPIRE PREVIEW",
                "Reason": "Order session has passed"
            })

            continue

        if execution_date != session:
            continue

        try:

            bar = require_session_bar(
                symbol, session
            )

            reference = float(
                order["reference_price"]
            )

            gap = abs(
                bar["open"] / reference - 1
            )

            actions.append({
                "Stock": symbol,
                "Action": (
                    "CANCEL PREVIEW"
                    if gap > 0.05
                    else "BUY PREVIEW"
                ),
                "Price": bar["open"],
                "Reason": (
                    "Opening price deviation"
                    if gap > 0.05
                    else "Scheduled paper order"
                )
            })

        except Exception as error:

            actions.append({
                "Stock": symbol,
                "Action": "SKIP",
                "Reason": str(error)
            })

    result = run_agent(db, session)

    result["session"] = session

    result["next_session"] = (
        next_trading_session(session)
    )

    result["execution_actions"] = (
        pd.DataFrame(actions)
    )

    return result


def queue_planned_trades(db, result):

    if not execution_enabled(db):
        raise ValueError(
            "Automatic paper execution is disabled"
        )

    session = result["session"]
    next_session = result["next_session"]

    validate_scan(result, session)

    if session != latest_completed_session():
        raise ValueError("Outdated trading session")

    if next_session != next_trading_session(session):
        raise ValueError("Invalid execution session")

    portfolio = db.table("portfolio").select(
        "starting_balance"
    ).eq("id", 1).single().execute().data

    capital = float(
        portfolio["starting_balance"]
    )

    queued = []

    for trade in result["planned_trades"].to_dict(
        "records"
    ):

        price = float(trade["Reference price"])
        stop = float(trade["Reference stop"])
        target = float(trade["Reference target"])

        investment = float(
            trade["Planned investment"]
        )

        if not all(
            math.isfinite(v)
            for v in [
                price, stop, target, investment
            ]
        ):
            continue

        if not 0 < stop < price < target:
            continue

        stop_pct = max(
            0.02, (price - stop) / price
        )

        target_pct = max(
            0.04, (target - price) / price
        )

        if stop_pct > 0.10 or target_pct > 0.20:
            continue

        amount = min(
            investment,
            capital * 0.005 / stop_pct,
            capital * 0.25
        )

        amount = math.floor(amount * 100) / 100

        if amount < 1:
            continue

        response = db.rpc(
            "queue_paper_order",
            {
                "p_symbol": trade["Stock"],
                "p_signal_date": session,
                "p_execution_date": next_session,
                "p_score": int(trade["Score"]),
                "p_reference_price": price,
                "p_investment": amount,
                "p_stop_pct": stop_pct,
                "p_target_pct": target_pct
            }
        ).execute()

        if response.data is not None:
            queued.append(trade["Stock"])

    return queued


def process_paper_positions(db, session):

    if session > latest_completed_session():
        raise ValueError("Invalid completed session")

    positions = get_open_positions(db)

    activity = []

    for position in positions:

        if not position.get("managed_by_agent"):
            continue

        symbol = position["symbol"]

        entry = position.get("entry_session")

        previous = position.get(
            "last_processed_session"
        )

        if not entry:
            raise ValueError(
                f"Missing entry session for {symbol}"
            )

        if previous and previous >= session:
            continue

        current = (
            next_trading_session(previous)
            if previous else entry
        )

        while current <= session:

            require_session_bar(
                symbol, current
            )

            response = db.rpc(
                "process_agent_exit",
                {
                    "p_position_id": position["id"],
                    "p_session": current
                }
            ).execute()

            action = response.data

            activity.append({
                "Stock": symbol,
                "Session": current,
                "Action": action
            })

            if action not in (
                "HOLD",
                "ALREADY PROCESSED"
            ):
                break

            if current == session:
                break

            current = next_trading_session(
                current
            )

    return activity


def process_paper_purchases(db, session):

    if session != latest_completed_session():
        raise ValueError("Invalid completed session")

    activity = []

    expired = db.rpc(
        "expire_paper_orders",
        {"p_session": session}
    ).execute().data

    if expired:

        activity.append({
            "Action": "ORDERS EXPIRED",
            "Count": expired
        })

    orders = db.rpc(
        "get_pending_orders", {}
    ).execute().data or []

    for order in orders:

        if order["execution_date"] != session:
            continue

        symbol = order["symbol"]

        bar = require_session_bar(
            symbol, session
        )

        response = db.rpc(
            "execute_paper_order",
            {
                "p_order_id": order["id"],
                "p_session_date": session,
                "p_open_price": bar["open"]
            }
        ).execute()

        activity.append({
            "Stock": symbol,
            "Session": session,
            "Action": (
                "PAPER BUY"
                if response.data is not None
                else "ORDER CANCELLED"
            ),
            "Price": bar["open"],
            "Position ID": response.data
        })

    return activity


def validate_recovery_data(db, session):

    positions = get_open_positions(db)

    for position in positions:

        if not position.get("managed_by_agent"):
            continue

        entry = position.get("entry_session")

        previous = position.get(
            "last_processed_session"
        )

        if not entry:
            raise ValueError(
                "Position entry session unavailable"
            )

        if previous and previous >= session:
            continue

        current = (
            next_trading_session(previous)
            if previous else entry
        )

        while current <= session:

            require_session_bar(
                position["symbol"], current
            )

            if current == session:
                break

            current = next_trading_session(
                current
            )

    orders = db.rpc(
        "get_pending_orders", {}
    ).execute().data or []

    for order in orders:

        if order["execution_date"] == session:

            require_session_bar(
                order["symbol"], session
            )


def run_daily_cycle(db):

    token = db.rpc(
        "acquire_agent_lock", {}
    ).execute().data

    if not token:
        raise ValueError(
            "Another trading cycle is running"
        )

    try:

        session = latest_completed_session()

        enabled = execution_enabled(db)

        cycles = db.rpc(
            "get_agent_cycles", {}
        ).execute().data or []

        for cycle in cycles:

            if (
                cycle["session_date"] == session
                and cycle["status"] == "COMPLETED"
            ):

                return {
                    "session": session,
                    "status": "ALREADY COMPLETED",
                    "stocks_scanned": 0,
                    "proposed_trades": 0,
                    "execution_actions": pd.DataFrame(),
                    "planned_trades": pd.DataFrame()
                }

        result = preview_execution(db)

        validate_scan(result, session)

        if not enabled:

            return {
                "session": session,
                "status": "EXECUTION DISABLED",
                "stocks_scanned": len(
                    result["scan"]
                ),
                "proposed_trades": len(
                    result["planned_trades"]
                ),
                "execution_actions": result[
                    "execution_actions"
                ],
                "planned_trades": result[
                    "planned_trades"
                ]
            }

        validate_recovery_data(db, session)

        activity = []

        previous_session = (
            previous_trading_session(session)
        )

        activity.extend(
            process_paper_positions(
                db, previous_session
            )
        )

        activity.extend(
            process_paper_purchases(
                db, session
            )
        )

        activity.extend(
            process_paper_positions(
                db, session
            )
        )

        result = run_agent(db, session)

        result["session"] = session

        result["next_session"] = (
            next_trading_session(session)
        )

        validate_scan(result, session)

        queued = queue_planned_trades(
            db, result
        )

        for symbol in queued:

            activity.append({
                "Stock": symbol,
                "Action": "ORDER SCHEDULED",
                "Session": result["next_session"]
            })

        closed = sum(
            1 for item in activity
            if str(
                item.get("Action", "")
            ).startswith("Automatic")
        )

        details = json.dumps(
            {
                "session": session,
                "activity": activity,
                "queued": queued
            },
            default=str
        )

        db.rpc(
            "record_agent_cycle",
            {
                "p_session": session,
                "p_scanned": len(result["scan"]),
                "p_orders": len(queued),
                "p_closed": closed,
                "p_details": details
            }
        ).execute()

        return {
            "session": session,
            "status": "COMPLETED",
            "stocks_scanned": len(result["scan"]),
            "proposed_trades": len(
                result["planned_trades"]
            ),
            "orders_created": len(queued),
            "positions_closed": closed,
            "execution_actions": pd.DataFrame(
                activity
            ),
            "planned_trades": result[
                "planned_trades"
            ]
        }

    finally:

        db.rpc(
            "release_agent_lock",
            {"p_token": token}
        ).execute()
