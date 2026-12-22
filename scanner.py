
import pandas as pd
from market_data import get_stock_data

STOCKS = [
    "AAPL", "MSFT", "NVDA", "AMZN",
    "TSLA", "GOOGL", "META", "AMD"
]


def analyse_stock(symbol):

    df = get_stock_data(symbol).copy()

    if len(df) < 22:
        raise ValueError(
            "Insufficient price history"
        )

    close = df["close"]

    fast = close.rolling(9).mean()
    slow = close.rolling(21).mean()

    price = float(close.iloc[-1])

    momentum = (
        price / close.iloc[-6] - 1
    ) * 100

    volatility = (
        close.pct_change().tail(20).std() * 100
    )

    delta = close.diff()

    gain = delta.clip(
        lower=0
    ).rolling(14).mean()

    loss = (
        -delta.clip(upper=0)
    ).rolling(14).mean()

    if loss.iloc[-1] == 0:

        rsi = (
            100 if gain.iloc[-1] > 0 else 50
        )

    else:

        rs = gain.iloc[-1] / loss.iloc[-1]

        rsi = 100 - (100 / (1 + rs))

    bullish = fast.iloc[-1] > slow.iloc[-1]

    if bullish and momentum > 0 and 45 <= rsi <= 70:

        signal = "Bullish setup"

    elif not bullish and momentum < 0:

        signal = "Bearish setup"

    else:

        signal = "Neutral"

    return {
        "Stock": symbol,
        "Data date": str(
            df["date"].iloc[-1].date()
        ),
        "Close ($)": round(price, 2),
        "5-day return (%)": round(momentum, 2),
        "Volatility (%)": round(volatility, 2),
        "RSI": round(float(rsi), 1),
        "Signal": signal,
        "Status": "OK"
    }


def scan_market(symbols=None):

    results = []

    safe_messages = [
        "API request limit reached",
        "Daily API safety allowance reached",
        "Market data provider temporarily blocked",
        "API subscription restriction",
        "API key or access issue",
        "API key missing from Secrets",
        "Market data connection failed",
        "Invalid market data request",
        "Market data unavailable",
        "Insufficient price history",
        "Insufficient market history",
        "Latest market session unavailable",
        "No completed market data",
        "No valid market data",
        "Market database not configured",
        "Unsupported stock"
    ]

    for symbol in (
        STOCKS if symbols is None else symbols
    ):

        try:

            results.append(
                analyse_stock(symbol)
            )

        except ValueError as error:

            message = str(error)

            status = next(
                (
                    safe for safe in safe_messages
                    if message.startswith(safe)
                ),
                "Data processing failed"
            )

            results.append({
                "Stock": symbol,
                "Signal": "Unavailable",
                "Status": status
            })

        except Exception as error:

            status = (
                "Processing error: "
                + type(error).__name__
            )

            results.append({
                "Stock": symbol,
                "Signal": "Unavailable",
                "Status": status
            })

    columns = [
        "Stock",
        "Data date",
        "Close ($)",
        "5-day return (%)",
        "Volatility (%)",
        "RSI",
        "Signal",
        "Status"
    ]

    return pd.DataFrame(
        results,
        columns=columns
    )
