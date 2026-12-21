
import streamlit as st
import pandas as pd

from paper_trader import (
    get_portfolio,
    get_open_positions,
    get_trade_history
)


def show_portfolio(db):

    st.header("Paper Trading Portfolio")
    st.caption("Virtual money only - USD")

    try:
        portfolio = get_portfolio(db)
        positions = get_open_positions(db)
        trades = get_trade_history(db)

        cash = float(portfolio["cash_balance"])
        starting = float(portfolio["starting_balance"])

        invested = sum(
            float(p["quantity"]) *
            float(p["entry_price"])
            for p in positions
        )

        book_value = cash + invested
        profit = book_value - starting

        col1, col2 = st.columns(2)
        col3, col4 = st.columns(2)

        col1.metric(
            "Portfolio at Cost",
            f"${book_value:,.2f}"
        )

        col2.metric(
            "Available Cash",
            f"${cash:,.2f}"
        )

        col3.metric(
            "Realised P&L",
            f"${profit:,.2f}"
        )

        col4.metric(
            "Open Positions",
            f"{len(positions)} / 3"
        )

        st.divider()
        st.subheader("Open Positions")

        if positions:
            df = pd.DataFrame(positions)

            st.dataframe(
                df[[
                    "symbol",
                    "quantity",
                    "entry_price",
                    "stop_loss",
                    "take_profit",
                    "opened_at"
                ]],
                use_container_width=True,
                hide_index=True
            )
        else:
            st.info("No active positions")

        st.divider()
        st.subheader("Trading History")

        if trades:
            st.dataframe(
                pd.DataFrame(trades),
                use_container_width=True,
                hide_index=True
            )
        else:
            st.info("No trades executed")

        st.divider()
        st.subheader("Agent Activity")

        logs = db.table("agent_logs").select(
            "*"
        ).order(
            "created_at", desc=True
        ).limit(20).execute().data

        if logs:
            st.dataframe(
                pd.DataFrame(logs),
                use_container_width=True,
                hide_index=True
            )
        else:
            st.info("No agent activity recorded")

        st.success("Paper trading mode")

    except Exception:
        st.error("Unable to load portfolio data.")
