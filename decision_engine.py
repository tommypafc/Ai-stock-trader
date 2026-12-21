
import math


def evaluate_opportunity(stock, capital=250.0,
                         risk_pct=0.5):

    result = {
        "Stock": stock.get("Stock", ""),
        "Score": 0,
        "Decision": "NO TRADE",
        "Reference price ($)": None,
        "Stop level ($)": None,
        "Target level ($)": None,
        "Position value ($)": 0.0,
        "Risk budget ($)": 0.0,
        "Reason": ""
    }

    if stock.get("Status") != "OK":
        result["Reason"] = "Market data unavailable"
        return result

    price = float(stock["Close ($)"])
    momentum = float(stock["5-day return (%)"])
    volatility = float(stock["Volatility (%)"])
    rsi = float(stock["RSI"])
    signal = stock["Signal"]

    values = [price, momentum, volatility, rsi]

    if not all(math.isfinite(v) for v in values):
        result["Reason"] = "Invalid market data"
        return result

    if price <= 0 or capital <= 0:
        result["Reason"] = "Invalid price or capital"
        return result

    score = 0
    reasons = []

    if signal == "Bullish setup":
        score += 30
        reasons.append("Bullish trend")

    if 1 <= momentum <= 8:
        score += 25
        reasons.append("Positive momentum")
    elif momentum > 8:
        reasons.append("Price may be overextended")
    else:
        reasons.append("Weak momentum")

    if 45 <= rsi <= 65:
        score += 25
        reasons.append("RSI in preferred range")
    elif rsi > 70:
        reasons.append("Potentially overbought")
    elif rsi < 30:
        reasons.append("Potentially oversold")

    if 0 < volatility <= 3:
        score += 20
        reasons.append("Moderate volatility")
    else:
        reasons.append("Volatility outside preferred range")

    result["Score"] = score
    result["Reason"] = "; ".join(reasons)

    if (
        score < 75
        or signal != "Bullish setup"
        or rsi > 70
        or momentum > 8
        or volatility > 5
        or volatility <= 0
    ):
        return result

    stop_pct = max(0.02, volatility / 100 * 2)

    if stop_pct > 0.10:
        return result

    risk_budget = capital * min(
        max(risk_pct, 0), 1.0
    ) / 100

    stop_distance = price * stop_pct

    shares = risk_budget / stop_distance

    # Limit each hypothetical position to 25% of capital.
    shares = min(shares, capital * 0.25 / price)

    result.update({
        "Decision": "PAPER WATCHLIST",
        "Reference price ($)": round(price, 2),
        "Stop level ($)": round(
            price - stop_distance, 2
        ),
        "Target level ($)": round(
            price + stop_distance * 2, 2
        ),
        "Position value ($)": round(shares * price, 2),
        "Risk budget ($)": round(risk_budget, 2)
    })

    return result
