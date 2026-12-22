
import math
import pandas as pd
import exchange_calendars as xcals

from market_data import get_stock_data
from paper_trader import get_open_positions
from autonomous_agent import run_agent


CALENDAR = xcals.get_calendar("XNYS")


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

    next_session = CALENDAR.next_session(
        pd.Timestamp(session)
    )

    return str(next_session.date())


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
    next_session = next_trading_session(session)

    positions = get_open_positions(db)

    pending = db.rpc(
        "get_pending_orders", {}
    ).execute().data or []

    actions = []

    for position in positions:

        symbol = position["symbol"]

        try:
            opened = pd.Timestamp(
                position["opened_at"]
            )

            if opened.tzinfo is None:
                opened = opened.tz_localize("UTC")

            opened_date = str(
                opened.tz_convert(
                    "America/New_York"
                ).date()
            )

            if opened_date >= session:
                continue

            bar = get_session_bar(
                symbol, session
            )

            if bar is None:
                continue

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

        except Exception:
            actions.append({
                "Stock": symbol,
                "Action": "SKIP",
                "Reason": "Position data unavailable"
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
            bar = get_session_bar(
                symbol, session
            )

            if bar is None:
                continue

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

        except Exception:
            actions.append({
                "Stock": symbol,
                "Action": "SKIP",
                "Reason": "Market data unavailable"
            })

    result = run_agent(db, session)

    result["session"] = session
    result["next_session"] = next_session
    result["execution_actions"] = pd.DataFrame(
        actions
    )

    return result

def queue_planned_trades(db, result):
    scan = result["scan"]

    expected = {
        "AAPL", "MSFT", "NVDA", "AMZN",
        "TSLA", "GOOGL", "META", "AMD"
    }

    if len(scan) != len(expected):
        raise ValueError("Incomplete market scan")

    if set(scan["Stock"]) != expected:
        raise ValueError("Missing stock data")

    if not scan["Status"].eq("OK").all():
        raise ValueError("Market data incomplete")

    if not scan["Data date"].eq(
        result["session"]
    ).all():
        raise ValueError("Outdated market data")
    session = result["session"]
    next_session = result["next_session"]

    if session != latest_completed_session():
        raise ValueError("Outdated trading session")

    if next_session != next_trading_session(session):
        raise ValueError("Invalid execution session")

    portfolio = db.table("portfolio").select(
        "starting_balance"
    ).eq("id", 1).single().execute().data

    capital = float(portfolio["starting_balance"])

    queued = []

    for trade in result["planned_trades"].to_dict(
        "records"
    ):

        price = float(trade["Reference price"])

        stop = float(trade["Reference stop"])

        target = float(trade["Reference target"])

        stop_pct = max(
            0.02, (price - stop) / price
        )

        target_pct = max(
            0.04, (target - price) / price
        )

        if stop_pct > 0.10 or target_pct > 0.20:
            continue

        amount = min(
            float(trade["Planned investment"]),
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

    if session != latest_completed_session():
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

        current = (
            next_trading_session(previous)
            if previous else entry
        )

        while current <= session:

            bar = get_session_bar(
                symbol, current
            )

            if bar is None:
                raise ValueError(
                    f"Missing market data for "
                    f"{symbol} on {current}"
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

    expired = db.rpc(
        "expire_paper_orders",
        {"p_session": session}
    ).execute().data

    orders = db.rpc(
        "get_pending_orders", {}
    ).execute().data or []

    activity = []

    if expired:
        activity.append({
            "Action": "ORDERS EXPIRED",
            "Count": expired
        })

    for order in orders:

        if order["execution_date"] != session:
            continue

        symbol = order["symbol"]

        bar = get_session_bar(symbol, session)

        if bar is None:
            raise ValueError(
                f"Missing market data for {symbol}"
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

        settings = db.rpc(
            "get_agent_settings", {}
        ).execute().data

        enabled = settings.get(
            "auto_execution_enabled", False
        )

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
                    "status": "ALREADY COMPLETED"
                }

        result = preview_execution(db)

        scan = result["scan"]

        expected = {
            "AAPL", "MSFT", "NVDA", "AMZN",
            "TSLA", "GOOGL", "META", "AMD"
        }

        if len(scan) != len(expected):
            raise ValueError(
                "Incomplete market scan"
            )

        if set(scan["Stock"]) != expected:
            raise ValueError(
                "Missing stock data"
            )

        if not scan["Status"].eq("OK").all():
            raise ValueError(
                "Market data incomplete"
            )

        if not scan["Data date"].eq(session).all():
            raise ValueError(
                "Outdated market data"
            )

        if not enabled:

            return {
                "session": session,
                "status": "EXECUTION DISABLED",
                "stocks_scanned": len(scan),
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

        raise ValueError(
            "Automatic execution awaiting "
            "final recovery integration"
        )

    finally:

        db.rpc(
            "release_agent_lock",
            {"p_token": token}
        ).execute()
