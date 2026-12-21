import streamlit as st
import pandas as pd
from strategy import run_backtest

st.set_page_config(page_title="AI Trader — Paper Lab", page_icon="📈", layout="wide")
st.title("AI Trader — Paper Trading Lab")
st.caption("Research and simulation only. This app does not connect to a broker or place orders.")

st.warning(
    "Trading 212's UK Invest terms prohibit use of its Share Dealing Services for "
    "algorithmic trading. This starter therefore has no Trading 212 connection and "
    "cannot send live orders."
)

uploaded = st.file_uploader("Upload historical OHLCV data (CSV)", type=["csv"])
st.markdown(
    "Required columns: `date, open, high, low, close, volume`. "
    "Use daily or intraday candles from a data source whose terms permit your use."
)

with st.sidebar:
    st.header("Simulation settings")
    starting_cash = st.number_input("Starting cash (£)", min_value=50.0, value=250.0, step=25.0)
    fast = st.number_input("Fast SMA", min_value=2, max_value=50, value=9)
    slow = st.number_input("Slow SMA", min_value=3, max_value=200, value=21)
    risk_pct = st.slider("Risk budget per trade (%)", 0.1, 1.0, 0.5, 0.1)
    stop_pct = st.slider("Stop distance (%)", 0.5, 5.0, 2.0, 0.25)
    fee_pct = st.number_input("Estimated fee per side (%)", min_value=0.0, value=0.0, step=0.01)
    slippage_pct = st.number_input("Estimated slippage per side (%)", min_value=0.0, value=0.05, step=0.01)

if uploaded is not None:
    data = pd.read_csv(uploaded)
else:
    st.info("Upload a CSV to run the first backtest. A sample CSV is included in the project ZIP.")
    data = pd.read_csv("data/sample_ohlcv.csv")

if st.button("Run paper backtest", type="primary"):
    try:
        result = run_backtest(
            data=data,
            starting_cash=starting_cash,
            fast=fast,
            slow=slow,
            risk_pct=risk_pct / 100,
            stop_pct=stop_pct / 100,
            fee_pct=fee_pct / 100,
            slippage_pct=slippage_pct / 100,
        )
        metrics = result["metrics"]
        cols = st.columns(4)
        cols[0].metric("Ending equity", f"£{metrics['ending_equity']:.2f}")
        cols[1].metric("Net return", f"{metrics['net_return_pct']:.2f}%")
        cols[2].metric("Max drawdown", f"{metrics['max_drawdown_pct']:.2f}%")
        cols[3].metric("Closed trades", str(metrics["closed_trades"]))

        st.subheader("Equity curve")
        st.line_chart(result["equity"].set_index("date")["equity"])

        st.subheader("Price and moving averages")
        chart = result["indicators"].set_index("date")[["close", "sma_fast", "sma_slow"]]
        st.line_chart(chart)

        st.subheader("Trade log")
        if result["trades"].empty:
            st.write("No completed trades under these settings.")
        else:
            st.dataframe(result["trades"], use_container_width=True)

        st.caption(
            "Backtests are hypothetical. They can be misleading due to overfitting, "
            "data quality, survivorship bias, market impact, spreads, taxes and execution differences."
        )
    except Exception as exc:
        st.error(f"Could not run backtest: {exc}")
