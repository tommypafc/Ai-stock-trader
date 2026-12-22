
import streamlit as st
import pandas as pd
from strategy import run_backtest
from market_data import get_stock_data

st.set_page_config(
    page_title="AI Trader",
    layout="wide"
)

from auth import require_login
from auth import require_login
from portfolio_ui import show_portfolio

db = require_login()
from market_data import configure_market_data

configure_market_data(db)
from portfolio_ui import show_portfolio
from trade_ui import show_trade_controls
from autonomous_agent import run_agent
from execution_engine import (
    preview_execution,
    queue_planned_trades,
    run_daily_cycle
)
st.header("My Virtual Portfolio")

try:
    portfolio = db.table("portfolio").select(
        "starting_balance,cash_balance,currency"
    ).eq("id", 1).single().execute().data

    st.metric(
        "Available cash",
        f"${float(portfolio['cash_balance']):,.2f}"
    )

    st.metric(
        "Starting capital",
        f"${float(portfolio['starting_balance']):,.2f}"
    )

    st.caption("Paper trading only - USD")

except Exception:
    st.error("Unable to load portfolio.")
    st.stop()

st.divider()


st.title("AI Stock Trader V2")
st.caption("US Market Research and Simulation")

st.warning(
    "Simulation only. No real money or broker connection."
)

stocks = {
    "Apple": "AAPL",
    "Microsoft": "MSFT",
    "Nvidia": "NVDA",
    "Amazon": "AMZN",
    "Tesla": "TSLA",
    "Alphabet": "GOOGL",
    "Meta": "META",
    
    "AMD": "AMD"
}

company = st.selectbox("Select a company", list(stocks))
symbol = stocks[company]

st.subheader("Trading settings")

starting_cash = st.number_input(
    "Virtual starting capital (USD)",
    min_value=50.0,
    value=250.0,
    step=25.0
)

fast = st.slider("Fast moving average", 2, 30, 9)
slow = st.slider("Slow moving average", 10, 80, 21)

risk = st.slider(
    "Risk budget per trade (%)",
    0.1, 2.0, 0.5, 0.1
)

stop = st.slider(
    "Stop loss distance (%)",
    0.5, 10.0, 2.0, 0.5
)

fee = st.number_input(
    "Estimated fee per side (%)",
    min_value=0.0,
    value=0.0,
    step=0.01
)

slippage = st.number_input(
    "Estimated slippage per side (%)",
    min_value=0.0,
    value=0.05,
    step=0.01
)

if st.button("Analyse stock", type="primary"):

    try:
        with st.spinner("Retrieving market data..."):
            data = get_stock_data(symbol)

        st.success(f"{company} market data loaded")

        st.metric(
            "Latest available daily close",
            f"${data['close'].iloc[-1]:.2f}"
        )

        st.caption(
            f"Data date: {data['date'].iloc[-1].date()}"
        )

        result = run_backtest(
            data=data,
            starting_cash=starting_cash,
            fast=fast,
            slow=slow,
            risk_pct=risk / 100,
            stop_pct=stop / 100,
            fee_pct=fee / 100,
            slippage_pct=slippage / 100
        )

        metrics = result["metrics"]

        st.subheader("Backtest performance")

        st.metric(
            "Ending equity",
            f"${metrics['ending_equity']:.2f}"
        )

        st.metric(
            "Net return",
            f"{metrics['net_return_pct']:.2f}%"
        )

        st.metric(
            "Maximum drawdown",
            f"{metrics['max_drawdown_pct']:.2f}%"
        )

        st.metric(
            "Closed trades",
            metrics["closed_trades"]
        )

        st.subheader("Portfolio performance")

        st.line_chart(
            result["equity"].set_index("date")["equity"]
        )

        st.subheader("Stock price and indicators")

        indicators = result["indicators"]

        st.line_chart(
            indicators.set_index("date")[
                ["close", "sma_fast", "sma_slow"]
            ]
        )

        st.subheader("Simulated trade history")

        st.dataframe(result["trades"])

        st.caption(
            "Historical simulation only. Results do not "
            "predict future profits."
        )

        except ValueError as e:
        st.error(str(e))

    except Exception as e:
        st.error(
            f"Analysis failed: {type(e).__name__}"
        )
        if hasattr(e, "code"):
            st.write("Error code:", e.code)
        if hasattr(e, "message"):
            st.write("Error message:", e.message)

from scanner import scan_market, STOCKS

st.divider()

st.header("Automatic US Market Scanner")

st.caption(
    "Daily market data and rules-based signals. "
    "Research and simulation only."
)

selected_stocks = st.multiselect(
    "Stocks to scan",
    STOCKS,
    default=STOCKS
)

st.info(
    "Each uncached stock may use one API request."
)

if st.button("Scan US Market", type="primary"):

    if not selected_stocks:
        st.warning("Select at least one stock.")

    else:
        with st.spinner("Scanning selected stocks..."):
            results = scan_market(selected_stocks)

        st.session_state["scan_results"] = results

if "scan_results" in st.session_state:

    results = st.session_state["scan_results"]

    st.subheader("Market scan results")

    st.dataframe(
        results,
        use_container_width=True,
        hide_index=True
    )

    bullish = results[
        results["Signal"] == "Bullish setup"
    ]

    bearish = results[
        results["Signal"] == "Bearish setup"
    ]

    neutral = results[
        results["Signal"] == "Neutral"
    ]

    unavailable = results[
        results["Signal"] == "Unavailable"
    ]

    st.metric("Bullish setups", len(bullish))
    st.metric("Bearish setups", len(bearish))
    st.metric("Neutral setups", len(neutral))
    st.metric("Unavailable stocks", len(unavailable))

    if not bullish.empty:
        st.subheader("Bullish watchlist")
        st.dataframe(bullish, hide_index=True)

    st.warning(
        "Signals are not validated trade recommendations. "
        "Daily prices may be delayed."
    )

from decision_engine import evaluate_opportunity

st.divider()

st.header("Trading Decision Engine V4")

st.caption(
    "Experimental scoring system. Simulation only."
)

decision_capital = st.number_input(
    "Decision engine capital (USD)",
    min_value=50.0,
    value=250.0,
    step=25.0
)

decision_risk = st.slider(
    "Decision engine risk per trade (%)",
    0.1, 1.0, 0.5, 0.1
)

if "scan_results" not in st.session_state:

    st.info("Run a market scan first.")

else:

    if st.button(
        "Evaluate Trading Opportunities",
        type="primary"
    ):

        decisions = []

        for stock in st.session_state[
            "scan_results"
        ].to_dict("records"):

            decision = evaluate_opportunity(
                stock,
                capital=decision_capital,
                risk_pct=decision_risk
            )

            decisions.append(decision)

        st.session_state["decisions"] = (
            pd.DataFrame(decisions)
            .sort_values("Score", ascending=False)
        )

    if "decisions" in st.session_state:

        decisions = st.session_state["decisions"]

        st.subheader("Opportunity Rankings")

        st.dataframe(
            decisions,
            use_container_width=True,
            hide_index=True
        )

        for _, row in decisions.iterrows():

            with st.expander(
                f"{row['Stock']} - "
                f"{row['Score']}/100 - "
                f"{row['Decision']}"
            ):

                st.progress(
                    int(row["Score"]) / 100
                )

                st.write(row["Reason"])

                if row["Decision"] == "PAPER WATCHLIST":

                    st.metric(
                        "Reference price",
                        f"${row['Reference price ($)']:.2f}"
                    )

                    st.metric(
                        "Hypothetical position",
                        f"${row['Position value ($)']:.2f}"
                    )

                    st.metric(
                        "Stop level",
                        f"${row['Stop level ($)']:.2f}"
                    )

                    st.metric(
                        "Target level",
                        f"${row['Target level ($)']:.2f}"
                    )

        st.warning(
            "Scores are not probabilities of success. "
            "Position sizes are calculated independently "
            "and do not account for combined portfolio risk. "
            "No orders have been placed."
        )
show_portfolio(db)
show_trade_controls(db)

st.divider()

st.header("Autonomous Agent Control Centre")

st.info(
    "Agent preview mode. No automatic "
    "trades will be executed."
)

session_date = st.date_input(
    "Expected completed US market session"
)

if st.button(
    "Run Autonomous Agent",
    type="primary"
):

    try:
        with st.spinner(
            "Agent analysing market opportunities..."
        ):

            st.session_state["agent_result"] = (
                run_agent(
                    db,
                    str(session_date)
                )
            )

    except Exception:
        st.session_state.pop("agent_result", None)
        st.error("Agent cycle failed.")

if "agent_result" in st.session_state:

    result = st.session_state["agent_result"]

    st.subheader("Agent Market Scan")
    st.dataframe(
        result["scan"],
        hide_index=True
    )

    st.subheader("Agent Decision Rankings")
    st.dataframe(
        result["decisions"],
        hide_index=True
    )

    st.subheader("Proposed Paper Trades")

    if result["planned_trades"].empty:
        st.info("No qualifying new trades.")
    else:
        st.dataframe(
            result["planned_trades"],
            hide_index=True
        )

    st.metric(
        "Projected Remaining Cash",
        f"${result['remaining_cash']:.2f}"
    )

    if not result["activity"].empty:

        st.subheader("Skipped Opportunities")

        st.dataframe(
            result["activity"],
            hide_index=True
        )

    st.success("Agent analysis cycle completed.")

st.divider()

st.header("Automatic Execution Centre")

st.info(
    "Preview mode - no trades executed."
)

if st.button("Run Automatic Trading Cycle"):

    try:
        with st.spinner("Running trading cycle..."):

            result = preview_execution(db)

        st.success("Trading cycle completed")

        st.write(
            "Completed session:",
            result["session"]
        )

        st.write(
            "Next trading session:",
            result["next_session"]
        )

        st.subheader("Position Management")

        if result["execution_actions"].empty:
            st.info("No existing orders to process.")
        else:
            st.dataframe(
                result["execution_actions"],
                hide_index=True
            )

        st.subheader("Proposed New Trades")

        if result["planned_trades"].empty:
            st.info("No qualifying opportunities.")
        else:
            st.dataframe(
                result["planned_trades"],
                hide_index=True
            )

    except Exception as e:
        st.error(
            f"Trading cycle failed: {type(e).__name__}"
        )

st.divider()

st.header("Paper Order Scheduling")

st.info(
    "Simulation only. No real money is used."
)

if st.button("Schedule Paper Orders"):

    try:
        with st.spinner("Evaluating opportunities..."):

            result = preview_execution(db)

            queued = queue_planned_trades(
                db, result
            )

        if queued:
            st.success(
                "Orders scheduled: "
                + ", ".join(queued)
            )
        else:
            st.info(
                "No new qualifying orders."
            )

    except Exception as e:
        st.error(
            f"Scheduling failed: {type(e).__name__}"
        )

st.subheader("Pending Paper Orders")

try:

    orders = db.rpc(
        "get_pending_orders", {}
    ).execute().data or []

    if orders:
        st.dataframe(
            pd.DataFrame(orders),
            hide_index=True
        )
    else:
        st.info("No pending orders.")

except Exception as e:
    st.error(
        f"Unable to load orders: {type(e).__name__}"
    )

st.divider()

st.header("Autonomous Trading Agent")

st.warning(
    "PAPER TRADING - No real money is used."
)

st.caption(
    "Automatic execution is currently disabled."
)

if st.button(
    "Run Daily Trading Cycle",
    key="daily_agent_cycle"
):

    try:

        with st.spinner(
            "Checking market data and trading conditions..."
        ):

            cycle = run_daily_cycle(db)

        st.success(cycle["status"])

        st.write(
            "Trading session:", cycle["session"]
        )

        if "stocks_scanned" in cycle:

            col1, col2 = st.columns(2)

            col1.metric(
                "Stocks analysed",
                cycle["stocks_scanned"]
            )

            col2.metric(
                "Proposed trades",
                cycle["proposed_trades"]
            )

            st.subheader("Proposed Purchases")

            st.dataframe(
                cycle["planned_trades"],
                hide_index=True
            )

            st.subheader("Position Management")

            st.dataframe(
                cycle["execution_actions"],
                hide_index=True
            )

    except ValueError as e:

        st.warning(str(e))

    except Exception as e:

        st.error(
            f"Trading cycle failed: {type(e).__name__}"
        )

st.subheader("Trading Cycle History")

try:

    cycles = db.rpc(
        "get_agent_cycles", {}
    ).execute().data or []

    if cycles:

        st.dataframe(
            pd.DataFrame(cycles),
            hide_index=True
        )

    else:

        st.info("No completed trading cycles yet.")

except Exception:

    st.warning("Cycle history unavailable.")
