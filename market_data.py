
import json
import math
import time
import urllib.request
import urllib.parse
import pandas as pd
import streamlit as st
import exchange_calendars as xcals

from backup_data import download_backup_prices


CALENDAR = xcals.get_calendar("XNYS")

ALLOWED_STOCKS = [
    "AAPL", "MSFT", "NVDA", "AMZN",
    "TSLA", "GOOGL", "META", "AMD"
]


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

    df = pd.DataFrame(rows).rename(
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


def save_prices(
    db, symbol, df, provider="unknown"
):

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
            "data_provider": provider,
            "downloaded_at": (
                pd.Timestamp.now(tz="UTC").isoformat()
            )
        })

    if rows:

        db.table("market_prices").upsert(
            rows,
            on_conflict="symbol,trading_date",
            ignore_duplicates=True
        ).execute()


def reserve_api_request(db):

    blocked_until = st.session_state.get(
        "_api_blocked_until", 0
    )

    if time.time() < blocked_until:

        raise ValueError(
            "Market data provider temporarily blocked"
        )

    response = db.rpc(
        "reserve_market_api_request", {}
    ).execute()

    if response.data is not True:

        raise ValueError(
            "Daily API safety allowance reached"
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

    reserve_api_request(db)

    params = urllib.parse.urlencode({
        "function": "TIME_SERIES_DAILY",
        "symbol": symbol,
        "outputsize": "compact",
        "apikey": st.secrets[
            "ALPHA_VANTAGE_API_KEY"
        ]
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
                "API request limit reached"
            )

        if "premium" in message:

            raise ValueError(
                "API subscription restriction"
            )

        if "api key" in message or "apikey" in message:

            raise ValueError(
                "API key or access issue"
            )

        raise ValueError(
            "Market data unavailable"
        )

    rows = []

    for date, values in result[
        "Time Series (Daily)"
    ].items():

        rows.append({
            "date": date,
            "open": float(values["1. open"]),
            "high": float(values["2. high"]),
            "low": float(values["3. low"]),
            "close": float(values["4. close"]),
            "volume": int(values["5. volume"])
        })

    return pd.DataFrame(rows)


def validate_prices(df, session):

    if df.empty:

        raise ValueError(
            "No valid market data"
        )

    df = df.copy()

    df["date"] = pd.to_datetime(df["date"])

    df = df[
        df["date"] <= pd.Timestamp(session)
    ]

    for column in [
        "open", "high", "low", "close", "volume"
    ]:

        df[column] = pd.to_numeric(
            df[column], errors="coerce"
        )

    df = df.dropna()

    for column in [
        "open", "high", "low", "close"
    ]:

        df = df[
            df[column].map(math.isfinite)
            & (df[column] > 0)
        ]

    df = df[
        (df["low"] <= df["open"])
        & (df["open"] <= df["high"])
        & (df["low"] <= df["close"])
        & (df["close"] <= df["high"])
        & (df["volume"] >= 0)
        & df["volume"].map(math.isfinite)
    ]

    df = df.drop_duplicates(
        subset=["date"]
    ).sort_values("date")

    if len(df) < 22:

        raise ValueError(
            "Insufficient market history"
        )

    expected_dates = CALENDAR.sessions_in_range(
        df["date"].iloc[0],
        pd.Timestamp(session)
    )

    actual_dates = [
        str(d.date()) for d in df["date"]
    ]

    if actual_dates != [
        str(d.date()) for d in expected_dates
    ]:

        raise ValueError(
            "Latest market session unavailable "
            "or incomplete history"
        )

    return df.reset_index(drop=True)


def get_stock_data(symbol):

    symbol = symbol.strip().upper()

    if symbol not in ALLOWED_STOCKS:

        raise ValueError("Unsupported stock")

    db = st.session_state.get("_market_db")

    if db is None:

        raise ValueError(
            "Market database not configured"
        )

    session = expected_market_session()

    saved = read_saved_prices(
        db, symbol, session
    )

    try:

        return validate_prices(saved, session)

    except ValueError:

        pass

    try:

        df = validate_prices(
            download_prices(symbol),
            session
        )

        provider = "alpha_vantage"

    except ValueError:

        last_request = st.session_state.get(
            "_backup_last_request", 0
        )

        wait = 9 - (time.time() - last_request)

        if wait > 0:
            time.sleep(wait)

        st.session_state[
            "_backup_last_request"
        ] = time.time()

        df = validate_prices(
            download_backup_prices(symbol),
            session
        )

        provider = "twelve_data"

    if not saved.empty:

        overlap = saved.merge(
            df,
            on="date",
            suffixes=("_old", "_new")
        )

        if overlap.empty:

            raise ValueError(
                "Market data consistency check failed"
            )

        for column in [
            "open", "high", "low", "close"
        ]:

            difference = (
                overlap[column + "_new"]
                / overlap[column + "_old"] - 1
            ).abs()

            if (difference > 0.005).any():

                raise ValueError(
                    "Market data consistency check failed"
                )

    save_prices(
        db, symbol, df, provider
    )

    return validate_prices(
        read_saved_prices(db, symbol, session),
        session
    )
