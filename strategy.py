import pandas as pd
import numpy as np

REQUIRED = {"date", "open", "high", "low", "close", "volume"}

def _max_drawdown(equity):
    peak = equity.cummax()
    dd = equity / peak - 1.0
    return float(dd.min() * 100) if len(dd) else 0.0

def run_backtest(data, starting_cash=250.0, fast=9, slow=21,
                 risk_pct=0.005, stop_pct=0.02, fee_pct=0.0,
                 slippage_pct=0.0005):
    df = data.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {', '.join(sorted(missing))}")

    df["date"] = pd.to_datetime(df["date"], errors="coerce", utc=True)
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["date", "open", "high", "low", "close"]).sort_values("date")
    df = df.drop_duplicates(subset=["date"]).reset_index(drop=True)

    if len(df) < slow + 3:
        raise ValueError(f"Need at least {slow + 3} rows of price data.")
    if fast >= slow:
        raise ValueError("Fast SMA must be smaller than Slow SMA.")
    if (df["close"] <= 0).any():
        raise ValueError("Close prices must be positive.")

    df["sma_fast"] = df["close"].rolling(fast).mean()
    df["sma_slow"] = df["close"].rolling(slow).mean()
    df["buy_signal"] = (
        (df["sma_fast"] > df["sma_slow"]) &
        (df["sma_fast"].shift(1) <= df["sma_slow"].shift(1))
    )

    cash = float(starting_cash)
    qty = 0.0
    entry = None
    stop = None
    trades = []
    equity_rows = []

    for i, row in df.iterrows():
        price = float(row["close"])
        date = row["date"]

        # Exit at close if stop level was crossed during this bar.
        if qty > 0 and float(row["low"]) <= stop:
            exit_price = min(stop, float(row["open"])) * (1 - slippage_pct)
            gross = qty * exit_price
            fees = gross * fee_pct
            cash += gross - fees
            pnl = (exit_price - entry) * qty - fees
            trades.append({
                "entry_date": entry_date, "exit_date": date,
                "entry_price": round(entry, 4), "exit_price": round(exit_price, 4),
                "quantity": round(qty, 6), "pnl": round(pnl, 2),
                "exit_reason": "stop"
            })
            qty, entry, stop = 0.0, None, None

        # Entry at this bar close after signal; no look-ahead to next bar.
        if qty == 0 and bool(row["buy_signal"]) and np.isfinite(row["sma_slow"]):
            risk_cash = cash * risk_pct
            risk_per_share = price * stop_pct
            proposed_qty = risk_cash / risk_per_share
            # Cash-only sizing; no leverage. Reserve costs and slippage.
            unit_cost = price * (1 + slippage_pct) * (1 + fee_pct)
            affordable_qty = cash / unit_cost
            qty = max(0.0, min(proposed_qty, affordable_qty))
            if qty > 0:
                entry = price * (1 + slippage_pct)
                entry_date = date
                stop = entry * (1 - stop_pct)
                cash -= qty * entry * (1 + fee_pct)

        market_value = qty * price
        equity_rows.append({"date": date, "equity": cash + market_value})

    # Close any open position at final close for clean realised results.
    if qty > 0:
        last = df.iloc[-1]
        exit_price = float(last["close"]) * (1 - slippage_pct)
        gross = qty * exit_price
        fees = gross * fee_pct
        cash += gross - fees
        pnl = (exit_price - entry) * qty - fees
        trades.append({
            "entry_date": entry_date, "exit_date": last["date"],
            "entry_price": round(entry, 4), "exit_price": round(exit_price, 4),
            "quantity": round(qty, 6), "pnl": round(pnl, 2),
            "exit_reason": "end_of_data"
        })
        equity_rows[-1]["equity"] = cash

    equity = pd.DataFrame(equity_rows)
    trade_df = pd.DataFrame(trades)
    ending = float(equity["equity"].iloc[-1])
    metrics = {
        "ending_equity": ending,
        "net_return_pct": (ending / starting_cash - 1) * 100,
        "max_drawdown_pct": _max_drawdown(equity["equity"]),
        "closed_trades": len(trade_df),
        "win_rate_pct": (
            float((trade_df["pnl"] > 0).mean() * 100) if len(trade_df) else 0.0
        ),
    }
    return {"metrics": metrics, "equity": equity, "trades": trade_df, "indicators": df}
