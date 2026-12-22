import streamlit as st
import pandas as pd

from strategy import run_backtest
from market_data import (
    get_stock_data,
    configure_market_data
)
from auth import require_login
from portfolio_ui import show_portfolio
from trade_ui import show_trade_controls
from scanner import scan_market, STOCKS
from decision_engine import evaluate_opportunity
from autonomous_agent import run_agent
from execution_engine import (
    preview_execution,
    queue_planned_trades,
    run_daily_cycle,
    latest_completed_session
)


st.set_page_config(
    page_title="AI Trader",
    layout="wide"
)

db = require_login()
configure_market_data(db)


def show_error(label, error):

    message = getattr(
        error, "message", str(error)
    )

    st.error(f"{label}: {message}")


def load_settings():

    settings = db.rpc(
        "get_agent_settings", {}
    ).execute().data

    if not settings:
        raise ValueError(
            "Agent settings unavailable"
        )

    return settings


def show_results(data, empty_message):

    if data is None or len(data) == 0:
        st.info(empty_message)
    else:
        st.dataframe(
            data,
            hide_index=True,
            use_container_width=True
        )


st.title("AI Stock Trader V3")

st.caption(
    "US Market Research and Automated "
    "Paper Trading"
)

st.warning(
    "SIMULATION ONLY - No real money "
    "or broker connection."
)


# =====================================
# AUTOMATIC EXECUTION CONTROLS
# =====================================

st.header("Trading Control Centre")

try:

    settings = load_settings()

    enabled = settings.get(
        "auto_execution_enabled", False
    )

    settings_available = True

except Exception as e:

    enabled = False
    settings_available = False

    show_error(
        "Unable to verify execution settings", e
    )


if enabled:

    st.warning(
        "AUTOMATIC PAPER EXECUTION ENABLED"
    )

else:

    st.info(
        "AUTOMATIC EXECUTION DISABLED"
    )


st.caption(
    "Latest completed US trading session: "
    + latest_completed_session()
)


if enabled:

    if st.button(
        "STOP AUTOMATIC EXECUTION",
        type="primary",
        key="stop_execution"
    ):

        try:

            db.rpc(
                "set_auto_execution",
                {"p_enabled": False}
            ).execute()

            st.rerun()

        except Exception as e:

            show_error(
                "Unable to disable execution", e
            )


elif settings_available:

    confirm = st.checkbox(
        "I understand that enabling execution "
        "allows automatic virtual purchases "
        "and sales."
    )

    if st.button(
        "Enable Automatic Paper Trading",
        disabled=not confirm,
        key="enable_execution"
    ):

        try:

            db.rpc(
                "set_auto_execution",
                {"p_enabled": True}
            ).execute()

            st.rerun()

        except Exception as e:

            show_error(
                "Unable to enable execution", e
            )


st.caption(
    "Disabling execution also suspends "
    "automatic stop-loss and target processing. "
    "Previously completed transactions "
    "are not reversed."
)


# =====================================
# PORTFOLIO OVERVIEW
# =====================================

st.divider()

st.header("My Virtual Portfolio")

try:

    portfolio = db.table("portfolio").select(
        "starting_balance,cash_balance,currency"
    ).eq("id", 1).single().execute().data

    col1, col2 = st.columns(2)

    col1.metric(
        "Available cash",
        f"${float(portfolio['cash_balance']):,.2f}"
    )

    col2.metric(
        "Starting capital",
        f"${float(portfolio['starting_balance']):,.2f}"
    )

    st.caption("Paper trading only - USD")

except Exception as e:

    show_error("Unable to load portfolio", e)
    st.stop()


col1, col2 = st.columns(2)

col1.metric("Maximum positions", 3)
col2.metric("Stocks monitored", len(STOCKS))

col1, col2 = st.columns(2)

col1.metric("Planned risk per trade", "0.5%")
col2.metric("Combined planned risk", "1.5%")


# =====================================
# DAILY AUTOMATIC TRADING CYCLE
# =====================================

st.divider()

st.header("Autonomous Trading Agent")

st.caption(
    "Uses completed daily market data. "
    "This is not real-time execution."
)

if st.button(
    "Run Daily Trading Cycle",
    type="primary",
    key="daily_agent_cycle",
    disabled=not settings_available
):

    st.session_state.pop(
        "daily_cycle_result", None
    )

    try:

        with st.spinner(
            "Checking market data, portfolio "
            "and trading conditions..."
        ):

            cycle = run_daily_cycle(db)

        st.session_state[
            "daily_cycle_result"
        ] = cycle

        st.rerun()

    except Exception as e:

        show_error("Trading cycle failed", e)


if "daily_cycle_result" in st.session_state:

    cycle = st.session_state[
        "daily_cycle_result"
    ]

    status = cycle.get(
        "status", "UNKNOWN"
    )

    if status == "COMPLETED":

        st.success(
            "Paper trading cycle completed"
        )

    elif status == "ALREADY COMPLETED":

        st.info(
            "This trading session has "
            "already been processed."
        )

    else:

        st.info(status)

    st.write(
        "Trading session:",
        cycle.get("session", "")
    )

    if status != "ALREADY COMPLETED":

        col1, col2 = st.columns(2)

        col1.metric(
            "Stocks analysed",
            cycle.get("stocks_scanned", 0)
        )

        col2.metric(
            "Proposed trades",
            cycle.get("proposed_trades", 0)
        )

        col1, col2 = st.columns(2)

        col1.metric(
            "Orders created",
            cycle.get("orders_created", 0)
        )

        col2.metric(
            "Positions closed",
            cycle.get("positions_closed", 0)
        )

        st.subheader("Proposed Purchases")

        show_results(
            cycle.get("planned_trades"),
            "No qualifying new trades."
        )

        st.subheader("Execution Activity")

        show_results(
            cycle.get("execution_actions"),
            "No execution activity."
        )


# =====================================
# PENDING ORDERS
# =====================================

st.divider()

st.header("Pending Paper Orders")

try:

    orders = db.rpc(
        "get_pending_orders", {}
    ).execute().data or []

    if orders:

        st.metric(
            "Pending orders", len(orders)
        )

        st.dataframe(
            pd.DataFrame(orders),
            hide_index=True,
            use_container_width=True
        )

    else:

        st.info("No pending orders.")

except Exception as e:

    show_error(
        "Unable to load pending orders", e
    )


# =====================================
# TRADING CYCLE HISTORY
# =====================================

st.header("Trading Cycle History")

try:

    cycles = db.rpc(
        "get_agent_cycles", {}
    ).execute().data or []

    if cycles:

        st.dataframe(
            pd.DataFrame(cycles),
            hide_index=True,
            use_container_width=True
        )

    else:

        st.info(
            "No completed trading cycles yet."
        )

except Exception as e:

    show_error(
        "Unable to load cycle history", e
    )


# =====================================
# MANUAL PORTFOLIO MANAGEMENT
# =====================================

st.divider()

show_portfolio(db)
show_trade_controls(db)


# =====================================
# STOCK RESEARCH AND BACKTESTING
# =====================================

st.divider()

st.header("Stock Research and Backtesting")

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

company = st.selectbox(
    "Select a company", list(stocks)
)

symbol = stocks[company]

st.subheader("Backtest settings")

starting_cash = st.number_input(
    "Virtual starting capital (USD)",
    min_value=50.0,
    value=250.0,
    step=25.0
)

fast = st.slider(
    "Fast moving average", 2, 30, 9
)

slow = st.slider(
    "Slow moving average", 10, 80, 21
)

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

st.caption(
    "These settings apply to the backtest "
    "only, not automatic portfolio execution."
)

if st.button(
    "Analyse stock", type="primary"
):

    try:

        if fast >= slow:

            raise ValueError(
                "Fast moving average must be "
                "shorter than slow moving average."
            )

        with st.spinner(
            "Retrieving market data..."
        ):

            data = get_stock_data(symbol)

        st.success(
            f"{company} market data loaded"
        )

        st.metric(
            "Latest available daily close",
            f"${data['close'].iloc[-1]:.2f}"
        )

        st.caption(
            f"Data date: "
            f"{data['date'].iloc[-1].date()}"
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

        col1, col2 = st.columns(2)

        col1.metric(
            "Ending equity",
            f"${metrics['ending_equity']:.2f}"
        )

        col2.metric(
            "Net return",
            f"{metrics['net_return_pct']:.2f}%"
        )

        col1, col2 = st.columns(2)

        col1.metric(
            "Maximum drawdown",
            f"{metrics['max_drawdown_pct']:.2f}%"
        )

        col2.metric(
            "Closed trades",
            metrics["closed_trades"]
        )

        st.subheader("Portfolio performance")

        st.line_chart(
            result["equity"]
            .set_index("date")["equity"]
        )

        st.subheader(
            "Stock price and indicators"
        )

        st.line_chart(
            result["indicators"]
            .set_index("date")[
                ["close", "sma_fast", "sma_slow"]
            ]
        )

        st.subheader(
            "Simulated trade history"
        )

        st.dataframe(
            result["trades"],
            hide_index=True
        )

        st.caption(
            "Historical simulation only. "
            "Results do not predict "
            "future profits."
        )

    except Exception as e:

        show_error("Analysis failed", e)


# =====================================
# MARKET SCANNER
# =====================================

st.divider()

st.header("Automatic US Market Scanner")

st.caption(
    "Daily market data and rules-based signals."
)

selected_stocks = st.multiselect(
    "Stocks to scan",
    STOCKS,
    default=STOCKS
)

st.info(
    "Each uncached stock may use an API request."
)

if st.button(
    "Scan US Market", type="primary"
):

    if not selected_stocks:

        st.warning(
            "Select at least one stock."
        )

    else:

        st.session_state.pop(
            "decisions", None
        )

        st.session_state.pop(
            "scan_results", None
        )

        try:

            with st.spinner(
                "Scanning selected stocks..."
            ):

                st.session_state[
                    "scan_results"
                ] = scan_market(
                    selected_stocks
                )

        except Exception as e:

            show_error("Market scan failed", e)


if "scan_results" in st.session_state:

    results = st.session_state[
        "scan_results"
    ]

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

    col1, col2 = st.columns(2)

    col1.metric(
        "Bullish setups", len(bullish)
    )

    col2.metric(
        "Bearish setups", len(bearish)
    )

    col1, col2 = st.columns(2)

    col1.metric("Neutral setups", len(neutral))

    col2.metric(
        "Unavailable stocks", len(unavailable)
    )

    if not bullish.empty:

        st.subheader("Bullish watchlist")

        st.dataframe(
            bullish, hide_index=True
        )

    st.warning(
        "Signals are not validated trade "
        "recommendations. Daily prices "
        "may be delayed."
    )


# =====================================
# DECISION ENGINE
# =====================================

st.divider()

st.header("Trading Decision Engine V4")

st.caption(
    "Experimental scoring system. "
    "Simulation only."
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

        st.session_state.pop(
            "decisions", None
        )

        try:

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

            if decisions:

                st.session_state[
                    "decisions"
                ] = pd.DataFrame(
                    decisions
                ).sort_values(
                    "Score", ascending=False
                )

            else:

                st.info(
                    "No opportunities available."
                )

        except Exception as e:

            show_error(
                "Decision engine failed", e
            )


    if "decisions" in st.session_state:

        decisions = st.session_state[
            "decisions"
        ]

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
                    max(
                        0.0,
                        min(
                            1.0,
                            float(row["Score"]) / 100
                        )
                    )
                )

                st.write(row["Reason"])

                if (
                    row["Decision"]
                    == "PAPER WATCHLIST"
                ):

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
            "Scores are not probabilities "
            "of success. Individual position "
            "sizes do not account for combined "
            "portfolio risk. No orders placed."
        )


# =====================================
# AUTONOMOUS AGENT PREVIEW
# =====================================

st.divider()

st.header("Autonomous Agent Preview")

st.info(
    "Research mode. This section "
    "does not execute trades."
)

session_date = st.date_input(
    "Expected completed US market session",
    value=pd.Timestamp(
        latest_completed_session()
    ).date()
)

if st.button(
    "Run Autonomous Agent",
    type="primary"
):

    st.session_state.pop(
        "agent_result", None
    )

    try:

        with st.spinner(
            "Agent analysing opportunities..."
        ):

            st.session_state[
                "agent_result"
            ] = run_agent(
                db, str(session_date)
            )

    except Exception as e:

        show_error("Agent cycle failed", e)


if "agent_result" in st.session_state:

    result = st.session_state[
        "agent_result"
    ]

    st.subheader("Agent Market Scan")

    show_results(
        result["scan"],
        "No market scan results."
    )

    st.subheader("Agent Decision Rankings")

    show_results(
        result["decisions"],
        "No qualifying decisions."
    )

    st.subheader("Proposed Paper Trades")

    show_results(
        result["planned_trades"],
        "No qualifying new trades."
    )

    st.metric(
        "Projected Remaining Cash",
        f"${result['remaining_cash']:.2f}"
    )

    if not result["activity"].empty:

        st.subheader(
            "Skipped Opportunities"
        )

        show_results(
            result["activity"],
            "No skipped opportunities."
        )


# =====================================
# EXECUTION PREVIEW
# =====================================

st.divider()

st.header("Execution Preview")

st.info(
    "Preview potential purchases, sales "
    "and order cancellations without "
    "executing transactions."
)

if st.button("Preview Trading Cycle"):

    try:

        with st.spinner(
            "Preparing execution preview..."
        ):

            result = preview_execution(db)

        st.write(
            "Completed session:",
            result["session"]
        )

        st.write(
            "Next trading session:",
            result["next_session"]
        )

        st.subheader("Position Management")

        show_results(
            result["execution_actions"],
            "No existing orders to process."
        )

        st.subheader("Proposed New Trades")

        show_results(
            result["planned_trades"],
            "No qualifying opportunities."
        )

    except Exception as e:

        show_error(
            "Execution preview failed", e
        )


# =====================================
# SYSTEM MAINTENANCE
# =====================================

st.divider()

with st.expander("System Maintenance"):

    st.warning(
        "Only recover a lock if the previous "
        "trading worker has definitely stopped."
    )

    st.caption(
        "Recovery requires automatic execution "
        "to be disabled and the lock to be "
        "more than 30 minutes old."
    )

    confirm_recovery = st.checkbox(
        "I confirm that no trading cycle "
        "is still running."
    )

    if st.button(
        "Recover Abandoned Trading Lock",
        disabled=(
            enabled
            or not settings_available
            or not confirm_recovery
        )
    ):

        try:

            recovered = db.rpc(
                "recover_agent_lock", {}
            ).execute().data

            if recovered:

                st.success(
                    "Abandoned lock recovered."
                )

            else:

                st.info(
                    "No eligible abandoned lock."
                )

        except Exception as e:

            show_error(
                "Lock recovery failed", e
            )


st.divider()

st.caption(
    "AI Stock Trader V3 | Paper Trading Only | "
    "Daily Market Data | Experimental Strategy"
)
