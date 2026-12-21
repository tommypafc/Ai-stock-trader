# AI Trader — Paper Trading Lab (MVP)

This is a research/backtesting starter, **not a live trading bot**. It does not connect to Trading 212, does not store broker credentials, and cannot place orders.

## Important Trading 212 restriction

Trading 212's UK Invest Terms state that use of its Share Dealing Services for algorithmic trading is prohibited. Do not use this project to automate orders through your Trading 212 account. Check the latest terms yourself before using any broker API.

Official references:
- https://docs.trading212.com/api
- https://www.trading212.com/legal-documentation/uk/invest/Invest-Terms_EN.pdf

## Run locally

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

## Input CSV format

Required columns:

`date,open,high,low,close,volume`

The app includes a synthetic sample dataset so you can check the interface. It is not real market data and must not be used to judge a strategy.

## Current strategy

A simple moving-average crossover with cash-only position sizing, a fixed percentage stop, and configurable fee/slippage assumptions. It is deliberately basic and is **not claimed to have an edge**.

## Cloud deployment

A simple route is Streamlit Community Cloud:
1. Put this project in a private GitHub repository.
2. Connect the repository to Streamlit Community Cloud.
3. Set `app.py` as the entry point.
4. Keep any future API credentials out of source control; use the host's secrets manager.

Do not add Trading 212 credentials to this project.
