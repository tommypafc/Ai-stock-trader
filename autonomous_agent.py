
import math
import pandas as pd

from scanner import scan_market, STOCKS
from decision_engine import evaluate_opportunity
from paper_trader import (
    get_portfolio,
    get_open_positions
)


def run_agent(db, expected_session):

    portfolio = get_portfolio(db)
    positions = get_open_positions(db)

    cash = float(portfolio["cash_balance"])
    capital = float(portfolio["starting_balance"])

    open_symbols = {
        p["symbol"] for p in positions
    }

    existing_risk = sum(
        float(p["quantity"]) *
        max(
            0,
            float(p["entry_price"]) -
            float(p["stop_loss"])
        )
        for p in positions
    )

    remaining_slots = max(0, 3 - len(positions))
    remaining_risk = max(
        0, capital * 0.015 - existing_risk
    )

    scan = scan_market(STOCKS)
    candidates = []
    activity = []
    planned = []

    for stock in scan.to_dict("records"):

        symbol = stock.get("Stock", "")

        if stock.get("Status") != "OK":
            activity.append({
                "Stock": symbol,
                "Action": "SKIP",
                "Reason": "Market data unavailable"
            })
            continue

        if stock.get("Data date") != expected_session:
            activity.append({
                "Stock": symbol,
                "Action": "SKIP",
                "Reason": "Incorrect market session"
            })
            continue

        decision = evaluate_opportunity(
            stock,
            capital=capital,
            risk_pct=0.5
        )

        candidates.append(decision)

    candidates.sort(
        key=lambda x: x["Score"],
        reverse=True
    )

    for decision in candidates:

        symbol = decision["Stock"]

        if decision["Decision"] != "PAPER WATCHLIST":
            continue

        if symbol in open_symbols:
            continue

        if remaining_slots <= 0:
            break

        price = float(
            decision["Reference price ($)"]
        )

        stop = float(
            decision["Stop level ($)"]
        )

        target = float(
            decision["Target level ($)"]
        )

        if not all(
            math.isfinite(v)
            for v in [price, stop, target]
        ):
            continue

        if not 0 < stop < price < target:
            continue

        risk_fraction = (price - stop) / price

        amount = min(
            cash,
            capital * 0.25,
            capital * 0.005 / risk_fraction,
            remaining_risk / risk_fraction,
            float(decision["Position value ($)"])
        )

        amount = math.floor(amount * 100) / 100

        if amount < 1:
            continue

        risk = amount * risk_fraction

        planned.append({
            "Stock": symbol,
            "Score": decision["Score"],
            "Signal date": expected_session,
            "Reference price": price,
            "Planned investment": amount,
            "Planned risk": round(risk, 2),
            "Reference stop": stop,
            "Reference target": target,
            "Action": "PREVIEW ONLY"
        })

        cash -= amount
        remaining_risk -= risk
        remaining_slots -= 1
        open_symbols.add(symbol)

    return {
        "scan": scan,
        "decisions": pd.DataFrame(candidates),
        "planned_trades": pd.DataFrame(planned),
        "activity": pd.DataFrame(activity),
        "remaining_cash": round(cash, 2)
    }
