
import streamlit as st
from auth import require_login
from backup_data import download_backup_prices
from market_data import expected_market_session

st.set_page_config(
    page_title="Backup Provider Test"
)

db = require_login()

st.title("Backup Market Data Test")

st.caption(
    "Read-only test. No trades or database changes."
)

if st.button("Test Twelve Data"):

    try:

        with st.spinner("Connecting to Twelve Data..."):

            data = download_backup_prices("MSFT")

        session = expected_market_session()

        data = data[
            data["date"].dt.strftime("%Y-%m-%d")
            <= session
        ]

        if data.empty:
            raise ValueError("No completed sessions")

        latest = str(data["date"].iloc[-1].date())

        st.metric("Historical records", len(data))

        st.metric(
            "Latest closing price",
            f"${data['close'].iloc[-1]:.2f}"
        )

        st.write("Latest data date:", latest)
        st.write("Expected session:", session)

        if latest == session and len(data) >= 22:
            st.success("Backup provider test passed")
        else:
            st.warning("Data freshness or history check failed")

        st.dataframe(data.tail(10))

    except ValueError as e:

        st.error(str(e))

    except Exception as e:

        st.error(type(e).__name__)
