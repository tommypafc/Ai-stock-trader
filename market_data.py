
import json
import math
import time
import urllib.request
import urllib.parse
import pandas as pd
import streamlit as st
import exchange_calendars as xcals


CALENDAR = xcals.get_calendar("XNYS")


def configure_market_data(db):
    st.session_state["_market_db"] = db


def expected_market_session():

    now = pd.Timestamp.now(tz="UTC")

    today = pd.Timestamp(
        now.tz_convert("America/New_York").date()
    )

    session = CALENDAR.date_to_session(
        today, direction="previous"
    )

    if now < CALENDAR.session_close(session):
        session = CALENDAR.previous_session(session)

    return str(session.date())


def read_saved_prices(db, symbol, session):

    response = db.table("market_prices").select(
        "trading_date,open,high,low,close,volume"
    ).eq(
        "symbol", symbol
    ).lte(
        "trading_date", session
    ).order(
        "trading_date", desc=True
    ).limit(100).execute()

    rows = response.data or []

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)

    df = df.rename(
        columns={"trading_date": "date"}
    )

    df["date"] = pd.to_datetime(df["date"])

    for column in [
        "open", "high", "low", "close", "volume"
    ]:
        df[column] = pd.to_numeric(
            df[column], errors="raise"
        )

    return df.sort_values(
        "date"
    ).reset_index(drop=True)


def save_prices(db, symbol, df):

    rows = []

    for _, row in df.iterrows():

        rows.append({
            "symbol": symbol,
            "trading_date": str(
                pd.Timestamp(row["date"]).date()
            ),
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": int(row["volume"]),
            "downloaded_at": (
                pd.Timestamp.now(tz="UTC").isoformat()
            )
        })

    if rows:

        db.table("market_prices").upsert(
            rows,
            on_conflict="symbol,trading_date"
        ).execute()


def reserve_api_request(db):

    blocked_until = st.session_state.get(
        "_api_blocked_until", 0
    )

    if time.time() < blocked_until:
        raise ValueError(
            "Market data provider temporarily blocked. "
            "Try again later."
        )

    response = db.rpc(
        "reserve_market_api_request", {}
    ).execute()

    if response.data is not True:
        raise ValueError(
            "Daily API safety allowance reached. "
            "No additional requests will be made."
        )


def download_prices(symbol):

    db = st.session_state.get("_market_db")

    if db is None:
        raise ValueError(
            "Market database not configured"
        )

    if "ALPHA_VANTAGE_API_KEY" not in st.secrets:
        raise ValueError(
            "API key missing from Secrets"
        )

    api_key = st.secrets["ALPHA_VANTAGE_API_KEY"]

    reserve_api_request(db)

    params = urllib.parse.urlencode({
        "function": "TIME_SERIES_DAILY",
        "symbol": symbol,
        "outputsize": "compact",
        "apikey": api_key
    })

    url = (
        "https://www.alphavantage.co/query?"
        + params
    )

    time.sleep(2)

    try:

        with urllib.request.urlopen(
            url, timeout=30
        ) as response:

            result = json.loads(response.read())

    except Exception:

        raise ValueError(
            "Market data connection failed"
        ) from None

    if "Time Series (Daily)" not in result:

        message = " ".join(
            str(result.get(key, ""))
            for key in [
                "Note", "Information", "Error Message"
            ]
        ).lower()

        if any(word in message for word in [
            "rate limit",
            "frequency",
            "requests per",
            "call limit",
            "calls per"
        ]):

            st.session_state[
                "_api_blocked_until"
            ] = time.time() + 3600

            raise ValueError(
                "API request limit reached. "
                "Requests paused for one hour "
                "in this session."
            )

        if "premium" in message:
            raise ValueError(
                "API subscription restriction"
            )

        if "api key" in message or "apikey" in message:
            raise ValueError(
                "API key or access issue"
            )

        if "Error Message" in result:
            raise ValueError(
                "Invalid market data request"
            )

        raise ValueError(
            "Market data unavailable"
        )

    rows = []

    for date, values in result[
        "Time Series (Daily)"
    ].items():

        row = {
            "date": date,
            "open": float(values["1. open"]),
            "high": float(values["2. high"]),
            "low": float(values["3. low"]),
            "close": float(values["4. close"]),
            "volume": int(values["5. volume"])
        }

        prices = [
            row["open"],
            row["high"],
            row["low"],
            row["close"]
        ]

        if not all(
            math.isfinite(v) and v > 0
            for v in prices
        ):
            continue

        if not (
            row["low"] <= row["open"] <= row["high"]
            and
            row["low"] <= row["close"] <= row["high"]
            and row["volume"] >= 0
        ):
            continue

        rows.append(row)

    if not rows:
        raise ValueError(
            "No valid market data"
        )

    df = pd.DataFrame(rows)

    df["date"] = pd.to_datetime(df["date"])

    return df.sort_values(
        "date"
    ).reset_index(drop=True)


def get_stock_data(symbol):

    symbol = symbol.strip().upper()

    allowed = [
        "AAPL", "MSFT", "NVDA", "AMZN",
        "TSLA", "GOOGL", "META", "AMD"
    ]

    if symbol not in allowed:
        raise ValueError(
            "Unsupported stock"
        )

    db = st.session_state.get("_market_db")

    if db is None:
        raise ValueError(
            "Market database not configured"
        )

    session = expected_market_session()

    saved = read_saved_prices(
        db, symbol, session
    )

    if not saved.empty:

        latest = str(
            saved["date"].iloc[-1].date()
        )

        if latest == session and len(saved) >= 22:
            return saved

    df = download_prices(symbol)

    df = df[
        df["date"] <= pd.Timestamp(session)
    ].copy()

    if df.empty:
        raise ValueError(
            "No completed market data"
        )

    save_prices(db, symbol, df)

    latest = str(
        df["date"].iloc[-1].date()
    )

    if latest != session:
        raise ValueError(
            "Latest market session unavailable"
        )

    if len(df) < 22:
        raise ValueError(
            "Insufficient market history"
        )

    return df.reset_index(drop=True)
