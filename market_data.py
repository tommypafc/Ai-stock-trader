
import json
import urllib.request
import urllib.parse
import pandas as pd
import streamlit as st
import time


@st.cache_data(ttl=14400, show_spinner=False)
def get_stock_data(symbol):

    symbol = symbol.strip().upper()

    if "ALPHA_VANTAGE_API_KEY" not in st.secrets:
        raise ValueError("API key missing from Secrets")

    api_key = st.secrets["ALPHA_VANTAGE_API_KEY"]

    params = urllib.parse.urlencode({
        "function": "TIME_SERIES_DAILY",
        "symbol": symbol,
        "outputsize": "compact",
        "apikey": api_key
    })

    url = "https://www.alphavantage.co/query?" + params

    time.sleep(2)

    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            result = json.loads(response.read())

    except Exception:
        raise ValueError(
            "Market data connection failed"
        ) from None

    if "Time Series (Daily)" not in result:

        message = " ".join(
            str(result.get(key, ""))
            for key in ["Note", "Information", "Error Message"]
        ).lower()

        if any(word in message for word in [
            "rate limit", "frequency", "requests per",
            "call limit", "calls per"
        ]):
            raise ValueError("API request limit reached")

        if "premium" in message:
            raise ValueError("API subscription restriction")

        if "api key" in message or "apikey" in message:
            raise ValueError("API key or access issue")

        if "Error Message" in result:
            raise ValueError("Invalid market data request")

        raise ValueError("Market data unavailable")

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
