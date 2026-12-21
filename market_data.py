import json
import urllib.request
import urllib.parse
import pandas as pd
import streamlit as st


@st.cache_data(ttl=14400, show_spinner=False)
def get_stock_data(symbol):

    symbol = symbol.strip().upper()

    api_key = st.secrets["ALPHA_VANTAGE_API_KEY"]

    params = urllib.parse.urlencode({
        "function": "TIME_SERIES_DAILY",
        "symbol": symbol,
        "outputsize": "compact",
        "apikey": api_key
    })

    url = "https://www.alphavantage.co/query?" + params

    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            result = json.loads(response.read())
    except Exception:
        raise ValueError("Unable to connect to market data provider.") from None

    if "Time Series (Daily)" not in result:
        raise ValueError(
            "Market data unavailable. Check the stock symbol, "
            "API key and API usage limits."
        )

    rows = []

    for date, values in result["Time Series (Daily)"].items():
        rows.append({
            "date": date,
            "open": float(values["1. open"]),
            "high": float(values["2. high"]),
            "low": float(values["3. low"]),
            "close": float(values["4. close"]),
            "volume": int(values["5. volume"])
        })

    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])

    return df.sort_values("date").reset_index(drop=True)
