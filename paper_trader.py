
import math


def buy_position(db, symbol, price, amount,
                 stop_loss, take_profit):

    values = [price, amount, stop_loss, take_profit]

    if not all(math.isfinite(float(v)) for v in values):
        raise ValueError("Invalid trading values")

    if not 0 < stop_loss < price < take_profit:
        raise ValueError("Invalid stop or target")

    if amount <= 0:
        raise ValueError("Invalid position size")

    return db.rpc("paper_buy", {
        "p_symbol": symbol.upper(),
        "p_price": float(price),
        "p_amount": float(amount),
        "p_stop_loss": float(stop_loss),
        "p_take_profit": float(take_profit)
    }).execute().data


def sell_position(db, position_id, price,
                  reason="Manual exit"):

    if not math.isfinite(float(price)) or price <= 0:
        raise ValueError("Invalid exit price")

    return db.rpc("paper_sell", {
        "p_position_id": int(position_id),
        "p_price": float(price),
        "p_reason": reason
    }).execute().data


def get_open_positions(db):

    return db.table("positions").select("*").eq(
        "status", "OPEN"
    ).execute().data


def get_trade_history(db):

    return db.table("trade_history").select("*").order(
        "created_at", desc=True
    ).execute().data


def get_portfolio(db):

    return db.table("portfolio").select("*").eq(
        "id", 1
    ).single().execute().data
