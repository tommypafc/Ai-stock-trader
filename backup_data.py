
import json
import math
import urllib.request
import urllib.parse
import pandas as pd
import streamlit as st


def download_backup_prices(symbol):

    if "TWELVE_DATA_API_KEY" not in st.secrets:
        raise ValueError(
            "Backup API key missing"
        )

    params = urllib.parse.urlencode({
        "symbol": symbol,
        "interval": "1day",
        "outputsize": 100,
        "apikey": st.secrets[
            "TWELVE_DATA_API_KEY"
        ]
    })

    url = (
        "https://api.twelvedata.com/time_series?"
        + params
    )

    try:

        with urllib.request.urlopen(
            url, timeout=30
        ) as response:

            result = json.loads(
                response.read()
            )

    except Exception:

        raise ValueError(
            "Backup provider connection failed"
        ) from None

    if result.get("status") == "error":

        code = str(result.get("code", ""))

        if code == "429":
            raise ValueError(
                "Backup API limit reached"
            )

        if code in ["401", "403"]:
            raise ValueError(
                "Backup API access restricted"
            )

        raise ValueError(
            "Backup market data unavailable"
        )

    values = result.get("values", [])

    rows = []

    for item in values:

        row = {
            "date": item["datetime"],
            "open": float(item["open"]),
            "high": float(item["high"]),
            "low": float(item["low"]),
            "close": float(item["close"]),
            "volume": int(item["volume"])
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
            row["low"]
            <= row["open"]
            <= row["high"]
            and row["low"]
            <= row["close"]
            <= row["high"]
            and row["volume"] >= 0
        ):
            continue

        rows.append(row)

    if not rows:
        raise ValueError(
            "No valid backup market data"
        )

    df = pd.DataFrame(rows)

    df["date"] = pd.to_datetime(
        df["date"]
    )

    return df.sort_values(
        "date"
    ).reset_index(drop=True)
