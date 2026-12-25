
import json
import sys

from runtime_config import (
    enable_headless,
    get_secret
)

enable_headless()

from supabase import create_client
from market_data import configure_market_data
from execution_engine import (
    preview_execution,
    run_daily_cycle,
    execution_enabled
)


def connect_database():

    db = create_client(
        get_secret("SUPABASE_URL"),
        get_secret("SUPABASE_KEY")
    )

    response = db.auth.sign_in_with_password({
        "email": get_secret("TRADER_EMAIL"),
        "password": get_secret("TRADER_PASSWORD")
    })

    if response.session is None:
        raise ValueError(
            "Database authentication failed"
        )

    portfolio = db.table("portfolio").select(
        "id"
    ).eq(
        "id", 1
    ).execute()

    if not portfolio.data:
        raise ValueError(
            "Portfolio access denied"
        )

    return db


def main():

    db = None

    try:

        print("AI Trader runner starting")

        db = connect_database()

        print("Database authentication successful")

        configure_market_data(db)

        if "--execute" not in sys.argv:

            print("Running preview only")

            result = preview_execution(db)

            summary = {
                "session": result["session"],
                "status": "PREVIEW COMPLETED",
                "stocks_scanned": len(
                    result["scan"]
                ),
                "proposed_trades": len(
                    result["planned_trades"]
                ),
                "orders_created": 0
            }

        else:

            if not execution_enabled(db):

                print(
                    "Automatic execution disabled"
                )

                return 0

            result = run_daily_cycle(db)

            summary = {
                key: result.get(key)
                for key in [
                    "session",
                    "status",
                    "stocks_scanned",
                    "proposed_trades",
                    "orders_created",
                    "positions_closed"
                ]
            }

        print(json.dumps(summary, indent=2))

        print("AI Trader runner finished")

        return 0

    except Exception as error:

        print(
            "Runner failed:",
            type(error).__name__
        )

        return 1

    finally:

        if db is not None:

            try:
                db.auth.sign_out()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
