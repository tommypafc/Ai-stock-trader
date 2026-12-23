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


def rpc(db, name, arguments=None):

    return db.rpc(
        name,
        arguments or {}
    ).execute().data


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

    settings = rpc(db, "get_agent_settings")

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


def make_operation(operation, arguments):

    return {
        "operation": operation,
        "arguments": arguments
    }


def build_exit_operations(db, end_session):

    operations = []

    for position in get_open_positions(db):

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

        if entry > end_session:
            continue

        if previous and previous >= end_session:
            continue

        current = (
            next_trading_session(previous)
            if previous else entry
        )

        while current <= end_session:

            bar = require_session_bar(
                symbol,
                current
            )

            operations.append(
                make_operation(
                    "EXIT",
                    {
                        "position_id": int(
                            position["id"]
                        ),
                        "session": current
                    }
                )
            )

            price, reason = evaluate_exit(
                position,
                bar
            )

            if price is not None:
                break

            if current == end_session:
                break

            current = next_trading_session(
                current
            )

    operations.sort(
        key=lambda item: (
            item["arguments"]["session"],
            item["arguments"]["position_id"]
        )
    )

    return operations


def build_purchase_operations(db, session):

    operations = [
        make_operation(
            "EXPIRE",
            {"session": session}
        )
    ]

    orders = rpc(
        db,
        "get_pending_orders"
    ) or []

    for order in orders:

        if order["execution_date"] != session:
            continue

        bar = require_session_bar(
            order["symbol"],
            session
        )

        operations.append(
            make_operation(
                "PURCHASE",
                {
                    "order_id": int(order["id"]),
                    "session": session,
                    "open_price": bar["open"]
                }
            )
        )

    return operations


def build_trading_plan(db, result, session):

    validate_scan(result, session)

    if session != latest_completed_session():
        raise ValueError("Outdated trading session")

    next_session = next_trading_session(session)

    portfolio = db.table("portfolio").select(
        "starting_balance"
    ).eq(
        "id", 1
    ).single().execute().data

    capital = float(
        portfolio["starting_balance"]
    )

    planned = []

    for trade in result["planned_trades"].to_dict(
        "records"
    ):

        symbol = str(trade["Stock"])
        score = int(trade["Score"])

        price = float(trade["Reference price"])
        stop = float(trade["Reference stop"])
        target = float(trade["Reference target"])

        investment = float(
            trade["Planned investment"]
        )

        if symbol not in STOCKS:
            continue

        if not 75 <= score <= 100:
            continue

        if not all(
            math.isfinite(v)
            for v in [
                price,
                stop,
                target,
                investment
            ]
        ):
            continue

        if not 0 < stop < price < target:
            continue

        stop_pct = max(
            0.02,
            (price - stop) / price
        )

        target_pct = max(
            0.04,
            (target - price) / price
        )

        if stop_pct > 0.10:
            continue

        if target_pct > 0.20:
            continue

        amount = min(
            investment,
            capital * 0.005 / stop_pct,
            capital * 0.25
        )

        amount = math.floor(
            amount * 100
        ) / 100

        if amount < 1:
            continue

        planned.append({
            "symbol": symbol,
            "signal_date": session,
            "execution_date": next_session,
            "score": score,
            "reference_price": price,
            "investment": amount,
            "stop_pct": stop_pct,
            "target_pct": target_pct
        })

    return planned


def queue_planned_trades(db, result):

    raise ValueError(
        "Direct order scheduling is disabled. "
        "Use Run Daily Trading Cycle."
    )


def get_checkpoint(db, token, session):

    checkpoint = rpc(
        db,
        "get_agent_checkpoint",
        {
            "p_token": token,
            "p_session": session
        }
    )

    if not checkpoint:
        raise ValueError(
            "Checkpoint unavailable"
        )

    if checkpoint["session_date"] != session:
        raise ValueError(
            "Checkpoint session mismatch"
        )

    return checkpoint


def advance_checkpoint(
    db,
    token,
    session,
    stage,
    operations,
    planned_orders=None
):

    if session != latest_completed_session():
        raise ValueError(
            "Trading session changed. "
            "Recovery review required."
        )

    checkpoint = rpc(
        db,
        "advance_agent_checkpoint",
        {
            "p_token": token,
            "p_session": session,
            "p_expected_stage": stage,
            "p_operations": operations,
            "p_planned_orders": planned_orders
        }
    )

    if not checkpoint:
        raise ValueError(
            "Checkpoint advancement failed"
        )

    if checkpoint["session_date"] != session:
        raise ValueError(
            "Checkpoint session mismatch"
        )

    if int(checkpoint["stage"]) != stage + 1:
        raise ValueError(
            "Unexpected checkpoint advancement"
        )

    return checkpoint


def checkpoint_activity(checkpoint):

    activity = []

    for item in checkpoint.get(
        "activity", []
    ):

        operation = item.get("operation")

        arguments = item.get(
            "arguments", {}
        )

        result = item.get("result")

        row = {
            "Stage": item.get("stage"),
            "Operation": operation,
            "Session": arguments.get(
                "session",
                arguments.get("signal_date")
            ),
            "Stock": arguments.get("symbol"),
            "Position ID": arguments.get(
                "position_id"
            ),
            "Order ID": arguments.get(
                "order_id"
            ),
            "Result": result
        }

        if operation == "PURCHASE":

            row["Action"] = (
                "PAPER BUY"
                if result is not None
                else "ORDER CANCELLED"
            )

            row["Price"] = arguments.get(
                "open_price"
            )

            row["Position ID"] = result

        elif operation == "EXIT":

            row["Action"] = result

        elif operation == "EXPIRE":

            row["Action"] = "ORDERS EXPIRED"
            row["Count"] = result

        elif operation == "QUEUE":

            row["Action"] = (
                "ORDER SCHEDULED"
                if result is not None
                else "ORDER ALREADY EXISTS"
            )

            row["Order ID"] = result

        activity.append(row)

    return pd.DataFrame(activity)


def checkpoint_plan(checkpoint):

    rows = []

    for order in checkpoint.get(
        "planned_orders"
    ) or []:

        price = float(
            order["reference_price"]
        )

        investment = float(
            order["investment"]
        )

        stop_pct = float(
            order["stop_pct"]
        )

        target_pct = float(
            order["target_pct"]
        )

        rows.append({
            "Stock": order["symbol"],
            "Score": order["score"],
            "Signal date": order["signal_date"],
            "Execution date": order[
                "execution_date"
            ],
            "Reference price": price,
            "Planned investment": investment,
            "Planned risk": round(
                investment * stop_pct, 4
            ),
            "Reference stop": round(
                price * (1 - stop_pct), 4
            ),
            "Reference target": round(
                price * (1 + target_pct), 4
            ),
            "Action": "SAVED PLAN"
        })

    return pd.DataFrame(rows)


def checkpoint_result(checkpoint):

    activity = checkpoint.get(
        "activity", []
    )

    orders_created = sum(
        1 for item in activity
        if item.get("operation") == "QUEUE"
        and item.get("result") is not None
    )

    positions_closed = sum(
        1 for item in activity
        if item.get("operation") == "EXIT"
        and str(
            item.get("result", "")
        ).startswith("Automatic")
    )

    planned = checkpoint_plan(checkpoint)

    return {
        "session": checkpoint["session_date"],
        "status": "COMPLETED",
        "stocks_scanned": len(STOCKS),
        "proposed_trades": len(planned),
        "orders_created": orders_created,
        "positions_closed": positions_closed,
        "execution_actions": checkpoint_activity(
            checkpoint
        ),
        "planned_trades": planned
    }


def preview_execution(db):

    session = latest_completed_session()

    actions = []

    for position in get_open_positions(db):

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
                symbol,
                session
            )

            price, reason = evaluate_exit(
                position,
                bar
            )

            actions.append({
                "Stock": symbol,
                "Action": (
                    "SELL PREVIEW"
                    if price is not None
                    else "HOLD"
                ),
                "Price": (
                    price
                    if price is not None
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

    orders = rpc(
        db,
        "get_pending_orders"
    ) or []

    for order in orders:

        symbol = order["symbol"]

        execution_date = order[
            "execution_date"
        ]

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
                symbol,
                session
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

    validate_scan(result, session)

    result["session"] = session

    result["next_session"] = (
        next_trading_session(session)
    )

    result["execution_actions"] = (
        pd.DataFrame(actions)
    )

    return result


def run_daily_cycle(db):

    token = rpc(
        db,
        "acquire_agent_lock"
    )

    if not token:
        raise ValueError(
            "Another trading cycle is running"
        )

    try:

        session = latest_completed_session()

        if not execution_enabled(db):

            result = preview_execution(db)

            return {
                "session": session,
                "status": "EXECUTION DISABLED",
                "stocks_scanned": len(
                    result["scan"]
                ),
                "proposed_trades": len(
                    result["planned_trades"]
                ),
                "orders_created": 0,
                "positions_closed": 0,
                "execution_actions": result[
                    "execution_actions"
                ],
                "planned_trades": result[
                    "planned_trades"
                ]
            }

        cycles = rpc(
            db,
            "get_agent_cycles"
        ) or []

        for cycle in cycles:

            if (
                cycle["session_date"] == session
                and cycle["status"] == "COMPLETED"
            ):

                return {
                    "session": session,
                    "status": "ALREADY COMPLETED",
                    "stocks_scanned": cycle[
                        "stocks_scanned"
                    ],
                    "proposed_trades": 0,
                    "orders_created": cycle[
                        "orders_created"
                    ],
                    "positions_closed": cycle[
                        "positions_closed"
                    ],
                    "execution_actions": (
                        pd.DataFrame()
                    ),
                    "planned_trades": (
                        pd.DataFrame()
                    )
                }

        initial_scan = run_agent(
            db,
            session
        )

        validate_scan(
            initial_scan,
            session
        )

        checkpoint = get_checkpoint(
            db,
            token,
            session
        )

        while int(checkpoint["stage"]) < 6:

            if session != latest_completed_session():
                raise ValueError(
                    "Trading session changed. "
                    "Recovery review required."
                )

            if not execution_enabled(db):
                raise ValueError(
                    "Automatic execution disabled"
                )

            stage = int(
                checkpoint["stage"]
            )

            # Stage 0:
            # Recover historical position exits.

            if stage == 0:

                previous = (
                    previous_trading_session(
                        session
                    )
                )

                operations = (
                    build_exit_operations(
                        db,
                        previous
                    )
                )

                checkpoint = advance_checkpoint(
                    db,
                    token,
                    session,
                    stage,
                    operations
                )

            # Stage 1:
            # Expire old orders and process purchases.

            elif stage == 1:

                operations = (
                    build_purchase_operations(
                        db,
                        session
                    )
                )

                checkpoint = advance_checkpoint(
                    db,
                    token,
                    session,
                    stage,
                    operations
                )

            # Stage 2:
            # Process current-session exits.

            elif stage == 2:

                operations = (
                    build_exit_operations(
                        db,
                        session
                    )
                )

                for operation in operations:

                    if operation["arguments"][
                        "session"
                    ] != session:

                        raise ValueError(
                            "Historical exit recovery "
                            "is incomplete"
                        )

                checkpoint = advance_checkpoint(
                    db,
                    token,
                    session,
                    stage,
                    operations
                )

            # Stage 3:
            # Generate and persist trading decisions.

            elif stage == 3:

                result = run_agent(
                    db,
                    session
                )

                validate_scan(
                    result,
                    session
                )

                planned = build_trading_plan(
                    db,
                    result,
                    session
                )

                checkpoint = advance_checkpoint(
                    db,
                    token,
                    session,
                    stage,
                    [],
                    planned
                )

            # Stage 4:
            # Schedule orders from the saved plan.

            elif stage == 4:

                planned = checkpoint.get(
                    "planned_orders"
                )

                if not isinstance(
                    planned, list
                ):

                    raise ValueError(
                        "Saved trading plan unavailable"
                    )

                operations = []

                for order in planned:

                    if order["signal_date"] != session:

                        raise ValueError(
                            "Invalid saved signal date"
                        )

                    if order["execution_date"] != (
                        next_trading_session(session)
                    ):

                        raise ValueError(
                            "Invalid saved execution date"
                        )

                    operations.append(
                        make_operation(
                            "QUEUE",
                            order
                        )
                    )

                checkpoint = advance_checkpoint(
                    db,
                    token,
                    session,
                    stage,
                    operations
                )

            # Stage 5:
            # Record successful cycle completion.

            elif stage == 5:

                checkpoint = rpc(
                    db,
                    "complete_agent_checkpoint",
                    {
                        "p_token": token,
                        "p_session": session
                    }
                )

                if not checkpoint:
                    raise ValueError(
                        "Cycle completion failed"
                    )

                if int(
                    checkpoint["stage"]
                ) != 6:

                    raise ValueError(
                        "Final checkpoint incomplete"
                    )

            else:

                raise ValueError(
                    "Unknown checkpoint stage"
                )

        return checkpoint_result(
            checkpoint
        )

    finally:

        released = rpc(
            db,
            "release_agent_lock",
            {"p_token": token}
        )

        if released is not True:

            raise RuntimeError(
                "Trading lock release could not "
                "be confirmed. Review required."
            )
