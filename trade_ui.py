
import streamlit as st

from paper_trader import (
    buy_position,
    sell_position,
    get_open_positions
)


def show_trade_controls(db):

    st.header("Paper Trade Execution")

    st.warning(
        "Test mode: manually entered simulated "
        "prices. No real orders are placed."
    )

    if "trade_notice" in st.session_state:
        st.success(
            st.session_state.pop("trade_notice")
        )

    st.subheader("Open a Position")

    with st.form("paper_buy_form"):

        symbol = st.selectbox(
            "Select stock",
            [
                "AAPL", "MSFT", "NVDA", "AMZN",
                "TSLA", "GOOGL", "META", "AMD"
            ]
        )

        price = st.number_input(
            "Simulated share price ($)",
            min_value=0.01,
            value=200.00
        )

        amount = st.number_input(
            "Investment amount ($)",
            min_value=1.00,
            max_value=62.50,
            value=25.00
        )

        stop_pct = st.number_input(
            "Stop loss (%)",
            min_value=0.5,
            max_value=20.0,
            value=4.0
        )

        target_pct = st.number_input(
            "Take profit (%)",
            min_value=0.5,
            max_value=50.0,
            value=8.0
        )

        submitted = st.form_submit_button(
            "Execute Paper Buy"
        )

    risk = amount * stop_pct / 100
    reward = amount * target_pct / 100

    st.write(f"Planned risk: ${risk:.2f}")
    st.write(f"Target profit: ${reward:.2f}")

    if submitted:

        stop = price * (1 - stop_pct / 100)
        target = price * (1 + target_pct / 100)

        try:
            buy_position(
                db, symbol, price, amount,
                stop, target
            )

            st.session_state["trade_notice"] = (
                f"Virtual purchase completed: {symbol}"
            )

            st.rerun()

        except Exception as e:
            st.error(f"Purchase rejected: {e}")

    st.divider()
    st.subheader("Close a Position")

    positions = get_open_positions(db)

    if not positions:
        st.info("No positions available to close.")
        return

    options = {
        p["id"]: p for p in positions
    }

    position_id = st.selectbox(
        "Select open position",
        list(options.keys()),
        format_func=lambda x: (
            options[x]["symbol"] +
            " - Position " + str(x)
        )
    )

    position = options[position_id]

    with st.form("paper_sell_form"):

        exit_price = st.number_input(
            "Simulated exit price ($)",
            min_value=0.01,
            value=float(position["entry_price"])
        )

        close_trade = st.form_submit_button(
            "Execute Paper Sell"
        )

    if close_trade:

        try:
            profit = sell_position(
                db,
                position_id,
                exit_price,
                "Manual paper trade"
            )

            st.session_state["trade_notice"] = (
                f"Position closed. P&L: "
                f"${float(profit):.2f}"
            )

            st.rerun()

        except Exception as e:
            st.error(f"Sale rejected: {e}")
