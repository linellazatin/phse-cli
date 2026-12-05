"""Bootstrap historical data for PSE stocks."""

from __future__ import annotations

import sys
import time

import typer

from .config import get_settings
from .data.pse_edge import PseEdgeClient

DEFAULT_SYMBOLS = ["DMC", "FGEN"]


def bootstrap(symbols: list[str], period: str = "1y", all_companies: bool = False) -> None:
    """Download historical data for the given symbols."""
    client = PseEdgeClient(get_settings())

    # Resolve symbols
    if all_companies:
        companies = client.get_companies()
        symbols = [c.symbol for c in companies]
        print(f"Bootstrapping {len(symbols)} companies for {period}...")
    else:
        companies = []
        for sym in symbols:
            company = client.resolve_symbol(sym)
            if company:
                companies.append(company)
            else:
                print(f"[WARN] Symbol '{sym}' not found, skipping")
        if not companies:
            print("[ERROR] No valid symbols to bootstrap")
            sys.exit(1)
        print(f"Bootstrapping {len(companies)} companies for {period}...")

    total = len(companies)
    for i, company in enumerate(companies, 1):
        print(f"[{i}/{total}] {company.symbol} ({company.name})...", end=" ", flush=True)
        try:
            ohlcv = client.get_price_history(company.cmpy_id, company.symbol, period)
            if ohlcv:
                print(f"{len(ohlcv)} bars (oldest: {ohlcv[0].date}, newest: {ohlcv[-1].date})")
            else:
                print("no data")
        except Exception as e:
            print(f"error: {e}")
        time.sleep(0.5)  # throttle

    print(f"\nDone. Bootstrapped {total} companies.")


app = typer.Typer(add_completion=False, help="Bootstrap historical data for PSE stocks.")


@app.command()
def main(
    symbols: list[str] | None = typer.Argument(
        None, help=f"Symbols to bootstrap (default: {', '.join(DEFAULT_SYMBOLS)})"
    ),
    period: str = typer.Option("1y", "--period", "-p", help="Time period: 1m, 3m, 6m, 1y"),
    all_companies: bool = typer.Option(False, "--all", help="Bootstrap all listed companies"),
) -> None:
    if all_companies:
        bootstrap([], period=period, all_companies=True)
    elif symbols:
        bootstrap(symbols, period=period)
    else:
        bootstrap(DEFAULT_SYMBOLS, period=period)


if __name__ == "__main__":
    app()
