"""Philippine Securities Engine (phse) CLI - Philippine Stock Exchange analysis tool."""

from __future__ import annotations

from datetime import date, datetime

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import __version__
from .analysis import backtest_sma_crossover, compute_indicators, generate_signals
from .analysis.backtest import validate_backtest_parameters
from .analysis.models import AnalysisResult
from .config import get_settings
from .data.models import OHLCV, Quote, ScanResult
from .data.pse_edge import PseEdgeClient
from .dividends import dividend_add, dividend_list, dividend_remove, dividend_upcoming
from .fundamentals import company_fundamentals
from .recap import market_recap
from .render import safe_text, strip_ansi
from .watchlist import (
    alert_add,
    alert_check,
    alert_list,
    alert_remove,
    alert_reset,
    watchlist_add,
    watchlist_clear,
    watchlist_list,
    watchlist_remove,
)
from .why import explain_signal

app = typer.Typer(
    name="phse",
    help="Philippine Securities Engine (phse) CLI",
    add_completion=True,
    no_args_is_help=True,
)

console = Console()
settings = get_settings()


# ── quote command ───────────────────────────────────────────────────────

@app.command()
def quote(symbol: str, latest: bool = typer.Option(False, "--latest", "-l",
          help="Force fetch latest quote (skip cache)"),
):
    """Show the latest quote for a PSE stock symbol."""
    client = PseEdgeClient(settings)

    # Resolve symbol to company
    company = client.resolve_symbol(symbol)
    if not company:
        console.print(f"[bold red]Error: Symbol '{symbol}' not found in PSE directory.[/bold red]")
        console.print("Run [bold]phse list[/bold] to see all listed companies.")
        raise typer.Exit(code=1)

    # Fetch quote
    try:
        quote_data = client.get_quote(company.cmpy_id, symbol)
    except Exception as e:
        console.print(f"[bold red]Error fetching quote:[/bold red] {e}")
        raise typer.Exit(code=1)

    _print_quote(quote_data)


# ── history command ─────────────────────────────────────────────────────

@app.command()
def history(symbol: str, period: str = typer.Option("1m", "--period", "-p",
            help="Time period: 1m, 3m, 6m, 1y"),
            latest: bool = typer.Option(False, "--latest", "-l",
            help="Fetch from PSE Edge without cached or stale fallback"),
):
    """Show historical price data for a PSE stock."""
    client = PseEdgeClient(settings)

    # Resolve symbol
    company = client.resolve_symbol(symbol)
    if not company:
        console.print(f"[bold red]Error: Symbol '{symbol}' not found.[/bold red]")
        raise typer.Exit(code=1)

    # Fetch history
    try:
        series = client.get_history(company.cmpy_id, symbol, period, force=latest)
    except Exception as e:
        console.print(f"[bold red]Error fetching history:[/bold red] {e}")
        raise typer.Exit(code=1)

    console.print(series.summary(), markup=False)
    if not series.bars:
        console.print(f"[yellow]No historical data available for '{symbol}' in this period.[/yellow]")
        return

    _print_history(series.bars)


# ── list command ────────────────────────────────────────────────────────

@app.command()
def list(force: bool = typer.Option(False, "--force", "-f",
              help="Force refresh from PSE Edge (skip cache)")):
    """List all listed companies on the PSE."""
    from .data.unified import UnifiedPseClient
    client = UnifiedPseClient(settings)

    try:
        companies = client.get_companies()
    except Exception as e:
        console.print(f"[bold red]Error fetching company list:[/bold red] {e}")
        raise typer.Exit(code=1)

    if not companies:
        console.print("[yellow]No companies found.[/yellow]")
        return

    # Check if data is complete (has sectors) or degraded
    has_sectors = any(c.sector for c in companies)
    if not has_sectors:
        console.print("[yellow]⚠ PSE Edge is unavailable — showing incomplete data (no sector/listed date).[/]")

    table = Table(title=f"PSE Listed Companies ({len(companies)} total)", show_lines=True)
    table.add_column("Symbol", style="cyan", width=10)
    table.add_column("Company", style="white", width=35)
    table.add_column("Sector", style="green", width=20)
    table.add_column("Listed", style="dim", width=12)

    for c in sorted(companies, key=lambda x: x.symbol):
        listed = c.listing_date.strftime("%b %Y") if c.listing_date else "—"
        table.add_row(safe_text(c.symbol), safe_text(c.name), safe_text(c.sector or "—"), listed)

    console.print(table)


# ── scan command ────────────────────────────────────────────────────────

@app.command()
def scan(top_gainers: bool = typer.Option(False, "--top-gainers", "-g"),
         top_losers: bool = typer.Option(False, "--top-losers", "-l"),
         most_active: bool = typer.Option(False, "--most-active", "-m",
                                            help="Show most active stocks by trading value"),
         symbols: str | None = typer.Option(None, "--symbols", "-S",
                                                help="Comma-separated symbols to scan (e.g. DMC,FGEN)"),
         sector: str | None = typer.Option(None, "--sector", "-s",
                                               help="Filter by sector"),
         min_volume: int | None = typer.Option(None, "--min-volume",
                                                   help="Minimum volume filter"),
         price_min: float | None = typer.Option(None, "--price-min",
                                                    help="Minimum price filter"),
         price_max: float | None = typer.Option(None, "--price-max",
                                                    help="Maximum price filter"),
         limit: int = typer.Option(50, "--limit", "-n",
                                    help="Maximum number of results"),
         sort_by: str = typer.Option("symbol", "--sort",
                                      help="Sort by: symbol, change, volume, price"),
         bulk: bool = typer.Option(False, "--bulk", "-b",
                                    help="Fast scan using frames.pse.com.ph (single HTTP call)"),
         enrich: bool = typer.Option(False, "--enrich",
                                      help="Enrich bulk scan with pse_edge market_cap/P-E"),
):
    """Scan PSE stocks with filters and sorting."""
    if bulk:
        return _scan_bulk(top_gainers=top_gainers, top_losers=top_losers,
                          most_active=most_active, symbols=symbols, sector=sector,
                          min_volume=min_volume, price_min=price_min, price_max=price_max,
                          limit=limit, sort_by=sort_by, enrich=enrich)

    from .data.unified import UnifiedPseClient
    client = UnifiedPseClient(settings)

    # Get companies
    try:
        companies = client.get_companies()
    except Exception as e:
        console.print(f"[bold red]Error fetching company list:[/bold red] {e}")
        raise typer.Exit(code=1)

    if not companies:
        console.print("[yellow]No companies found.[/yellow]")
        return

    # Filter to specific symbols if provided
    if symbols:
        symbol_set = {s.strip().upper() for s in symbols.split(",")}
        companies = [c for c in companies if c.symbol.upper() in symbol_set]

    # Build company lookup for names
    companies_by_symbol = {c.symbol.upper(): c for c in companies}

    # Fetch quotes
    console.print(f"[dim]Fetching quotes for {len(companies)} companies...[/dim]")
    results = []
    for company in companies:
        try:
            q = client.get_quote(company.symbol)
            # Use company name from company list (more reliable than quote page)
            company_name = companies_by_symbol.get(company.symbol.upper(), company).name
            # Use quote.value if available (from frames), otherwise calculate
            trade_value = q.value
            if trade_value is None and q.volume and q.last_price:
                trade_value = q.volume * q.last_price
            results.append(ScanResult(
                symbol=q.symbol,
                company_name=company_name,
                last_price=q.last_price,
                change=q.change,
                percent_change=q.percent_change,
                volume=q.volume,
                value=trade_value,
                market_cap=q.market_cap,
                sector=company.sector,
                subsector=company.subsector,
                pe_ratio=q.pe_ratio,
            ))
        except Exception:
            pass

    # Apply filters
    if sector:
        sector_lower = sector.lower()
        results = [r for r in results
                   if r.symbol in companies_by_symbol
                   and sector_lower in (companies_by_symbol[r.symbol].sector or "").lower()]

    if min_volume:
        results = [r for r in results if (r.volume or 0) >= min_volume]

    if price_min:
        results = [r for r in results if (r.last_price or 0) >= price_min]

    if price_max:
        results = [r for r in results if (r.last_price or float("inf")) <= price_max]

    # Sort
    sort_key = {
        "symbol": lambda r: r.symbol,
        "change": lambda r: r.percent_change or 0,
        "volume": lambda r: r.volume or 0,
        "price": lambda r: r.last_price or 0,
    }.get(sort_by, lambda r: r.symbol)

    if top_gainers:
        results.sort(key=sort_key, reverse=True)
        results = results[:min(10, limit)]
        title = "Top 10 Gainers"
    elif top_losers:
        results.sort(key=sort_key)
        results = results[:min(10, limit)]
        title = "Top 10 Losers"
    elif most_active:
        results.sort(key=lambda r: r.value or 0, reverse=True)
        results = results[:min(10, limit)]
        title = "Top 10 Most Active"
    else:
        results.sort(key=sort_key)
        results = results[:limit]
        title = f"Stock Scan ({len(results)} results)"

    _print_scan_results(results, title)


def _scan_bulk(top_gainers: bool, top_losers: bool, most_active: bool,
               symbols: str | None, sector: str | None,
               min_volume: int | None, price_min: float | None,
               price_max: float | None, limit: int, sort_by: str,
               enrich: bool) -> None:
    """Fast bulk scan via frames.pse.com.ph."""
    from .scan.screener import StockScreener

    # Build symbol set
    sym_set: set[str] | None = None
    if symbols:
        sym_set = {s.strip().upper() for s in symbols.split(",")}

    screener = StockScreener(settings, use_unified=True)

    # When specific symbols requested, use fast per-symbol lookup
    if sym_set and not any([top_gainers, top_losers, most_active]):
        results = screener.scan_symbols(sym_set, enrich=enrich)
        if not results:
            console.print("[yellow]No stocks found for the given symbols.[/yellow]")
            return
        results.sort(key=lambda r: r.symbol)
        results = results[:limit]
        title = f"Stock Scan ({len(results)} results)"
        _print_scan_results(results, title)
        return

    results, source = screener.bulk_scan(
        sector=sector,
        min_price=price_min,
        max_price=price_max,
        min_volume=min_volume,
        top_gainers=top_gainers,
        top_losers=top_losers,
        most_active=most_active,
        limit=limit,
        enrich=enrich,
        symbols=sym_set,
    )

    if not results:
        console.print("[yellow]No stocks match the given criteria.[/yellow]")
        return

    # Apply symbol filter (frames data is already filtered)
    if sym_set:
        results = [r for r in results if r.symbol.upper() in sym_set]

    # Sort if not already sorted by scan criteria
    if not any([top_gainers, top_losers, most_active]):
        sort_key = {
            "symbol": lambda r: r.symbol,
            "change": lambda r: r.percent_change or 0,
            "volume": lambda r: r.volume or 0,
            "price": lambda r: r.last_price or 0,
        }.get(sort_by, lambda r: r.symbol)
        results.sort(key=sort_key)

    source_note = f" [{source}]" if source != "frames" else ""
    title = f"Stock Scan ({len(results)} results){source_note}"
    _print_scan_results(results, title)


# ── analyze command ───────────────────────────────────────────────────

@app.command()
def analyze(symbol: str, period: str = typer.Option("1y", "--period", "-p",
            help="Time period for analysis: 1m, 3m, 6m, 1y"),
):
    """Show technical analysis and signals for a PSE stock."""
    client = PseEdgeClient(settings)

    # Resolve symbol
    company = client.resolve_symbol(symbol)
    if not company:
        console.print(f"[bold red]Error: Symbol '{symbol}' not found.[/bold red]")
        raise typer.Exit(code=1)

    # Fetch history
    try:
        series = client.get_history(company.cmpy_id, symbol, period)
    except Exception as e:
        console.print(f"[bold red]Error fetching history:[/bold red] {e}")
        raise typer.Exit(code=1)

    console.print(series.summary(), markup=False)
    if series.cache_status == "stale":
        console.print("[yellow]Stale history: directional signals suppressed.[/yellow]")
        return
    ohlcv = series.bars
    if len(ohlcv) < 20:
        console.print(f"[yellow]Insufficient data: need at least 20 bars; got {len(ohlcv)}.[/yellow]")
        return

    # Compute indicators; history volume units are unverified, so skip volume-weighted ones
    indicators = compute_indicators(ohlcv, symbol, volume_known=False)
    current_price = ohlcv[-1].close

    # Generate signals
    analysis = generate_signals(indicators, current_price)

    # Retain legacy result field names for the observed 20-bar extrema.
    window = min(20, len(ohlcv))
    recent = ohlcv[-window:]
    support = min(o.low for o in recent)
    resistance = max(o.high for o in recent)
    analysis.support_level = support
    analysis.resistance_level = resistance

    _print_analysis(analysis, current_price, symbol)


# ── watchlist command ─────────────────────────────────────────────────

@app.command()
def watchlist(
    command: str = typer.Argument("list", help="Command: list, add, remove, clear"),
    symbol: str = typer.Option("", "-s", "--symbol", help="Symbol to add/remove"),
):
    """Manage your watchlist."""
    if command == "list":
        items = watchlist_list()
        if not items:
            console.print("[dim]Watchlist is empty.[/dim]")
        else:
            console.print(f"[bold]Watchlist ({len(items)} symbols):[/bold]")
            for sym in items:
                console.print(f"  [green]{sym}[/green]")
    elif command == "add":
        if not symbol:
            console.print("[bold red]Error: --symbol is required for add.[/bold red]")
            raise typer.Exit(code=1)
        console.print(watchlist_add(symbol))
    elif command == "remove":
        if not symbol:
            console.print("[bold red]Error: --symbol is required for remove.[/bold red]")
            raise typer.Exit(code=1)
        console.print(watchlist_remove(symbol))
    elif command == "clear":
        console.print(watchlist_clear())
    else:
        console.print(f"[bold red]Unknown command: {command}[/bold red]")
        console.print("[dim]Available: list, add, remove, clear[/dim]")
        raise typer.Exit(code=1)


# ── why command ───────────────────────────────────────────────────────

@app.command()
def why(symbol: str, period: str = typer.Option("1y", "--period", "-p")):
    """Explain why a stock got its current signal."""
    explain_signal(symbol, period)


# ── dividend command ──────────────────────────────────────────────────

@app.command()
def dividend(
    command: str = typer.Argument("list", help="Command: list, upcoming, add, remove"),
    symbol: str = typer.Option("", "-s", "--symbol", help="Stock symbol"),
    ex_date: str = typer.Option("", "-e", "--ex-date", help="Ex-date (YYYY-MM-DD)"),
    payment_date: str = typer.Option("", "-p", "--payment-date", help="Payment date (YYYY-MM-DD)"),
    amount: float = typer.Option(0.0, "-a", "--amount", help="Amount per share (PHP)"),
):
    """Track dividend payments."""
    if command == "list":
        items = dividend_list(symbol if symbol else None)
        if not items:
            console.print("[dim]No dividend records.[/dim]")
        else:
            console.print(f"[bold]Dividend Records ({len(items)}):[/bold]")
            for d in items:
                console.print(f"  [bold]{d['symbol']}[/bold] ex-{d['ex_date']} → {d['payment_date']}  P{d['amount_per_share']:.4f}/share  [{d['dividend_type']}]")
    elif command == "upcoming":
        items = dividend_upcoming()
        if not items:
            console.print("[dim]No upcoming dividends.[/dim]")
        else:
            console.print(f"[bold]Upcoming Dividends ({len(items)}):[/bold]")
            for d in items:
                console.print(f"  [bold]{d['symbol']}[/bold] ex-{d['ex_date']}  P{d['amount_per_share']:.4f}/share")
    elif command == "add":
        if not symbol:
            console.print("[bold red]Error: --symbol is required for add.[/bold red]")
            raise typer.Exit(code=1)
        if not ex_date or not payment_date or amount <= 0:
            console.print("[bold red]Error: --ex-date, --payment-date, and --amount are required for add.[/bold red]")
            raise typer.Exit(code=1)
        console.print(dividend_add(symbol, ex_date, payment_date, amount))
    elif command == "remove":
        if not symbol:
            console.print("[bold red]Error: --symbol is required for remove.[/bold red]")
            raise typer.Exit(code=1)
        console.print(dividend_remove(symbol, ex_date if ex_date else None))
    else:
        console.print(f"[bold red]Unknown command: {command}[/bold red]")
        console.print("[dim]Available: list, upcoming, add, remove[/dim]")
        raise typer.Exit(code=1)


# ── fundamentals command ──────────────────────────────────────────────

@app.command()
def fundamentals(symbol: str):
    """Show company fundamentals and key financial metrics."""
    company_fundamentals(symbol)


# ── recap command ─────────────────────────────────────────────────────

@app.command()
def recap():
    """Show a market recap with top gainers, losers, and volume leaders."""
    market_recap()


# ── alert command ─────────────────────────────────────────────────────

@app.command()
def alert(
    command: str = typer.Argument("list", help="Command: add, list, remove, check, reset"),
    symbol: str = typer.Option("", "-s", "--symbol", help="Stock symbol"),
    threshold: float = typer.Option(0.0, "-t", "--threshold", help="Price threshold"),
    above: bool = typer.Option(True, "--above/--below", help="Alert when price is above/below threshold"),
):
    """Set and manage price alerts."""
    if command == "list":
        items = alert_list()
        if not items:
            console.print("[dim]No alerts set.[/dim]")
        else:
            console.print(f"[bold]Price Alerts ({len(items)}):[/bold]")
            for a in items:
                direction = "↑" if a["above"] else "↓"
                status = "[dim]triggered[/dim]" if a["triggered"] else "[green]active[/green]"
                console.print(f"  {direction} [bold]{a['symbol']}[/bold] at {a['threshold']:.2f} — {status}")
    elif command == "add":
        if not symbol:
            console.print("[bold red]Error: --symbol is required for add.[/bold red]")
            raise typer.Exit(code=1)
        if threshold <= 0:
            console.print("[bold red]Error: --threshold must be positive.[/bold red]")
            raise typer.Exit(code=1)
        console.print(alert_add(symbol, threshold, above))
    elif command == "remove":
        if not symbol:
            console.print("[bold red]Error: --symbol is required for remove.[/bold red]")
            raise typer.Exit(code=1)
        console.print(alert_remove(symbol, threshold if threshold > 0 else None))
    elif command == "check":
        if not symbol:
            console.print("[bold red]Error: --symbol is required for check.[/bold red]")
            raise typer.Exit(code=1)
        # Fetch current price
        from phse.config import get_settings
        from phse.data.pse_edge import PseEdgeClient
        client = PseEdgeClient(get_settings())
        quote = client.get_quote(0, symbol)
        if quote is None or quote.last_price is None:
            console.print(f"[bold red]Could not fetch quote for '{symbol}'.[/bold red]")
            raise typer.Exit(code=1)
        triggered, triggering_price = alert_check(quote.last_price, symbol)
        if triggered:
            console.print(f"[bold red]⚠ ALERT TRIGGERED for {symbol}![/bold red]")
            for a in triggered:
                direction = "above" if a.above else "below"
                ts = datetime.fromisoformat(a.triggered_at).strftime("%Y-%m-%d %H:%M:%S UTC") if a.triggered_at else ""
                ts_str = f" ({ts})" if ts else ""
                console.print(f"  Price {triggering_price:.2f} crossed {direction} {a.threshold:.2f}{ts_str}")
        else:
            console.print(f"[dim]No alerts triggered for {symbol} (current: {quote.last_price:.2f})[/dim]")
    elif command == "reset":
        console.print(alert_reset(symbol if symbol else None))
    else:
        console.print(f"[bold red]Unknown command: {command}[/bold red]")
        console.print("[dim]Available: add, list, remove, check, reset[/dim]")
        raise typer.Exit(code=1)


# ── chart command ─────────────────────────────────────────────────────

@app.command()
def chart(symbol: str, period: str = typer.Option("1y", "--period", "-p",
            help="Time period: 1m, 3m, 6m, 1y"),
          indicators: bool = typer.Option(True, "--indicators/--no-indicators",
            help="Show indicator overlays (SMA, Bollinger Bands)"),
          block: bool = typer.Option(True, "--block/--no-block",
            help="Block until chart window is closed"),
):
    """Open an interactive candlestick chart for a PSE stock."""
    client = PseEdgeClient(settings)

    # Resolve symbol
    company = client.resolve_symbol(symbol)
    if not company:
        console.print(f"[bold red]Error: Symbol '{symbol}' not found.[/bold red]")
        raise typer.Exit(code=1)

    # Fetch history
    try:
        series = client.get_history(company.cmpy_id, symbol, period)
    except Exception as e:
        console.print(f"[bold red]Error fetching history:[/bold red] {e}")
        raise typer.Exit(code=1)

    console.print(series.summary(), markup=False)
    ohlcv = series.bars
    if len(ohlcv) < 20:
        console.print(f"[yellow]Need at least 20 bars for chart. Got {len(ohlcv)}.[/yellow]")
        return

    # Compute indicators for overlays
    indicators_data = compute_indicators(ohlcv, symbol, volume_known=False) if indicators else None

    # Render chart
    try:
        from .chart.renderer import render_chart

        # Volume units are unverified for history, so the chart omits volume
        chart = render_chart(symbol, ohlcv, indicators_data,
                             title=f"{symbol} through {ohlcv[-1].date} ({series.cache_status})",
                             show_volume=False)
        console.print(f"[dim]Opening chart for {symbol}...[/dim]")
        chart.show(block=block)
    except Exception as e:
        console.print(f"[bold red]Error rendering chart:[/bold red] {e}")
        console.print("[dim]Tip: Ensure lightweight-charts is installed (pip install lightweight-charts)[/dim]")
        raise typer.Exit(code=1)


# ── backtest command ──────────────────────────────────────────────────

@app.command()
def backtest(symbol: str, period: str = typer.Option("1y", "--period", "-p",
            help="Time period: 1m, 3m, 6m, 1y"),
            short: int = typer.Option(7, "--short", "-s",
            help="Short SMA period"),
            long: int = typer.Option(20, "--long", "-l",
            help="Long SMA period"),
            fee_rate: float = typer.Option(0.0, "--fee-rate", help="Proportional fee per fill (e.g. 0.001 = 0.1%)"),
            slippage_rate: float = typer.Option(0.0, "--slippage-rate", help="Proportional slippage per fill"),
):
    """Backtest SMA crossovers with next-observed-open fills (not the composite signal)."""
    try:
        validate_backtest_parameters(short, long, fee_rate, slippage_rate)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    client = PseEdgeClient(settings)

    # Resolve symbol
    company = client.resolve_symbol(symbol)
    if not company:
        console.print(f"[bold red]Error: Symbol '{symbol}' not found.[/bold red]")
        raise typer.Exit(code=1)

    # Fetch history
    try:
        series = client.get_history(company.cmpy_id, symbol, period)
    except Exception as e:
        console.print(f"[bold red]Error fetching history:[/bold red] {e}")
        raise typer.Exit(code=1)

    console.print(series.summary(), markup=False)
    ohlcv = series.bars
    # Run backtest
    try:
        result = backtest_sma_crossover(ohlcv, symbol, short, long,
                                        fee_rate=fee_rate, slippage_rate=slippage_rate)
    except ValueError as e:
        console.print(f"[bold red]Error: {e}[/bold red]")
        raise typer.Exit(code=1)

    if not result.equity_curve:
        console.print(f"[yellow]Insufficient data: need at least {long + 10} bars; got {len(ohlcv)}.[/yellow]")
        return
    win_rate = f"{result.win_rate:.0f}%" if result.win_rate is not None else "N/A"
    sharpe = f"{result.sharpe_ratio:.2f}" if result.sharpe_ratio is not None else "N/A"
    benchmark = f"{result.benchmark_return_pct:+.2f}%" if result.benchmark_return_pct is not None else "N/A"
    # Print results
    console.print()
    console.print(Panel(
        f"[bold]{result.strategy}[/bold] on {result.symbol}\n\n"
        f"[dim]Evaluation window:[/dim] {result.equity_curve[0][0]} to {result.equity_curve[-1][0]} "
        f"({len(result.equity_curve) - 1} return observations; {result.period_days} input bars)\n"
        f"[dim]Strategy price return:[/dim] {result.total_return_pct:+.2f}%\n"
        f"[dim]Win Rate:[/dim]  {win_rate} ({result.buy_count} buys, {result.sell_count} sells)\n"
        f"[dim]Max Drawdown:[/dim]  {result.max_drawdown_pct:.2f}%\n"
        f"[dim]Sharpe Ratio (daily, zero risk-free):[/dim]  {sharpe}\n"
        f"[dim]Buy-and-hold price return:[/dim]  {benchmark}\n"
        f"[dim]Execution:[/dim] next open (observed bars); fee {fee_rate:.2%}, "
        f"slippage {slippage_rate:.2%} per fill\n"
        f"[dim]Close exposure:[/dim] {result.exposure_pct:.1f}%\n"
        f"[dim]Open position:[/dim] {'marked to final close' if result.open_position else 'no'}\n"
        f"[dim]Unfilled final signal:[/dim] {result.pending_order or 'none'}\n"
        "[dim]Dividends and corporate actions are not modeled; this is not the composite strategy.[/dim]",
        title="Backtest Results",
        border_style="blue",
    ))
    console.print()


# ── signals command ───────────────────────────────────────────────────

@app.command()
def signals(top_gainers: bool = typer.Option(False, "--buy", "-b",
              help="Show stocks with buy signals"),
            top_losers: bool = typer.Option(False, "--sell", "-s",
              help="Show stocks with sell signals"),
            symbols: str | None = typer.Option(None, "--symbols", "-S",
              help="Comma-separated symbols to analyze"),
            period: str = typer.Option("1y", "--period", "-p",
              help="History lookback: 1m, 3m, 6m, 1y"),
):
    """Scan stocks by heuristic score; compare matching dates and rule coverage."""
    client = PseEdgeClient(settings)

    # Get companies
    try:
        companies = client.get_companies()
    except Exception as e:
        console.print(f"[bold red]Error fetching company list:[/bold red] {e}")
        raise typer.Exit(code=1)

    if symbols:
        symbol_set = {s.strip().upper() for s in symbols.split(",")}
        companies = [c for c in companies if c.symbol.upper() in symbol_set]

    console.print(f"[dim]Analyzing {len(companies)} stocks ({period} lookback)...[/dim]")
    groups: dict[tuple[date, tuple[str, ...]], list[tuple[str, AnalysisResult]]] = {}
    skipped: dict[str, list[str]] = {reason: [] for reason in ("stale", "insufficient", "failed")}
    for company in companies:
        try:
            series = client.get_history(company.cmpy_id, company.symbol, period)
            bars = series.bars
            if series.cache_status == "stale":
                skipped["stale"].append(company.symbol)
                continue
            if len(bars) < 20:
                skipped["insufficient"].append(company.symbol)
                continue
            indicators = compute_indicators(bars, company.symbol, volume_known=False)
            analysis = generate_signals(indicators, bars[-1].close)
            if analysis.composite_signal == "INSUFFICIENT DATA":
                skipped["insufficient"].append(company.symbol)
                continue
            key = bars[-1].date, analysis.signal_coverage
            groups.setdefault(key, []).append((company.symbol, analysis))
        except Exception as e:
            skipped["failed"].append(f"{company.symbol} ({e})")

    console.print(f"{sum(map(len, groups.values()))} analyzed; " + "; ".join(
        f"{len(names)} {reason}" for reason, names in skipped.items()
    ))
    for reason, names in skipped.items():
        if names:
            console.print(strip_ansi(f"{reason.title()}: {', '.join(names)}"), markup=False)
    console.print("Scores are heuristic, not probabilities. Prior Manila dates only; coverage, "
                  "price adjustment and volume units are unverified.")
    for (last, coverage), results in sorted(groups.items(), reverse=True):
        console.print(f"Coverage group: {last} | {', '.join(coverage)} | {len(results)} analyzed")
        buys = [entry for entry in results if entry[1].composite_signal == "BUY"]
        sells = [entry for entry in results if entry[1].composite_signal == "SELL"]
        console.print(f"{len(buys)} BUY, {len(sells)} SELL, {len(results) - len(buys) - len(sells)} HOLD")
        if buys and (top_gainers or not top_losers):
            buys.sort(key=lambda row: row[1].composite_score, reverse=True)
            _print_signals_table("Buy Signals", buys[:10 if top_gainers else 5])
        if sells and (top_losers or not top_gainers):
            sells.sort(key=lambda row: row[1].composite_score)
            _print_signals_table("Sell Signals", sells[:10 if top_losers else 5])


# ── Help / About ───────────────────────────────────────────────────────

@app.command()
def about():
    """Show phse cli info."""
    console.print(Panel(
        Text("Philippine Securities Engine (phse) CLI\n"
             "A modular tool for scanning, analyzing, and charting PSE stocks.\n\n"
             "Data source: PSE Edge (edge.pse.com.ph)\n"
             f"Version: {__version__}",
             style="cyan"),
        title="[bold]phse cli[/bold]",
        border_style="blue",
    ))


# ── Output helpers ─────────────────────────────────────────────────────

def _print_quote(quote: Quote):
    """Print a formatted quote table."""
    # Header
    color = "green" if (quote.percent_change or 0) > 0 else "red" if (quote.percent_change or 0) < 0 else "yellow"
    arrow = "▲" if (quote.percent_change or 0) > 0 else "▼" if (quote.percent_change or 0) < 0 else "—"

    console.print()
    console.print(Panel(
        Text(f"{strip_ansi(quote.symbol)} — {strip_ansi(quote.company_name)}", style="bold white"),
        title=f"[{color}]{arrow} {quote.last_price or 'N/A'}[/{color}]",
        subtitle=f"Change: {quote.change:+.2f} ({quote.percent_change:+.2f}%)",
    ))
    console.print()

    # Price table
    table = Table(show_header=True, header_style="bold cyan", box=None)
    table.add_column("Metric", style="dim")
    table.add_column("Value", style="white")

    table.add_row("Open", f"{quote.open:,.2f}" if quote.open else "N/A")
    table.add_row("Previous Close", f"{quote.previous_close:,.2f}" if quote.previous_close else "N/A")
    table.add_row("High", f"{quote.high:,.2f}" if quote.high else "N/A")
    table.add_row("Low", f"{quote.low:,.2f}" if quote.low else "N/A")
    table.add_row("Volume", f"{quote.volume:,}" if quote.volume else "N/A")
    table.add_row("Avg Price", f"{quote.average_price:,.2f}" if quote.average_price else "N/A")
    table.add_row("Market Cap", f"{quote.market_cap:,.0f}" if quote.market_cap else "N/A")
    table.add_row("P/E Ratio", f"{quote.pe_ratio:.2f}" if quote.pe_ratio else "N/A")
    table.add_row("P/BV Ratio", f"{quote.pb_ratio:.2f}" if quote.pb_ratio else "N/A")
    table.add_row("Book Value", f"{quote.book_value:,.2f}" if quote.book_value else "N/A")
    table.add_row("52W High", f"{quote.week_52_high:,.2f}" if quote.week_52_high else "N/A")
    table.add_row("52W Low", f"{quote.week_52_low:,.2f}" if quote.week_52_low else "N/A")

    console.print(table)

    if quote.stale:
        console.print("[dim]⚠ Data may be stale (market open)[/dim]")


def _print_history(ohlcv: list[OHLCV]):
    """Print historical OHLCV data as a table."""
    table = Table(title="Historical Price Data", show_lines=True)
    table.add_column("Date", style="dim", width=12)
    table.add_column("Open", style="white", width=12)
    table.add_column("High", style="green", width=12)
    table.add_column("Low", style="red", width=12)
    table.add_column("Close", style="white", width=12)
    table.add_column("Reported volume", style="dim", width=16)

    for bar in reversed(ohlcv):  # oldest first
        close_color = "green" if len(ohlcv) > 1 and bar.close >= ohlcv[max(0, ohlcv.index(bar) - 1)].close else "red"
        table.add_row(
            bar.date.strftime("%Y-%m-%d"),
            f"{bar.open:,.2f}",
            f"{bar.high:,.2f}",
            f"{bar.low:,.2f}",
            f"[{close_color}]{bar.close:,.2f}[/{close_color}]",
            f"{bar.volume:,}",
        )

    console.print(table)
    console.print(f"[dim]{len(ohlcv)} rows shown[/dim]")


def _print_scan_results(results: list[ScanResult], title: str):
    """Print scan results as a table."""
    table = Table(title=title, show_lines=True)
    table.add_column("Symbol", style="cyan", width=10)
    table.add_column("Company", style="white", width=30)
    table.add_column("Price", style="white", width=12)
    table.add_column("Change", style="green", width=12)
    table.add_column("Volume", style="dim", width=15)
    table.add_column("Value", style="dim", width=18)
    table.add_column("Mkt Cap", style="dim", width=15)
    table.add_column("Sector", style="green", width=20)

    for r in results:
        change_str = f"{r.percent_change:+.2f}%" if r.percent_change is not None else "—"
        change_style = "green" if (r.percent_change or 0) > 0 else "red" if (r.percent_change or 0) < 0 else "yellow"
        table.add_row(
            safe_text(r.symbol),
            safe_text(r.company_name[:28]),
            f"{r.last_price:,.2f}" if r.last_price else "N/A",
            f"[{change_style}]{change_str}[/{change_style}]",
            f"{r.volume:,}" if r.volume else "N/A",
            f"₱{r.value:,.0f}" if r.value else "N/A",
            f"{r.market_cap:,.0f}" if r.market_cap else "N/A",
            safe_text(r.sector or "—"),
        )

    console.print(table)


def _print_analysis(analysis: AnalysisResult, current_price: float, symbol: str):
    """Print comprehensive analysis output."""

    # Header
    color = {"BUY": "green", "SELL": "red", "HOLD": "yellow"}.get(analysis.composite_signal, "white")

    console.print()
    console.print(Panel(
        Text(f"{symbol} — Technical Analysis", style="bold white"),
        title=f"[{color}]{analysis.composite_signal}[/{color}]",
        subtitle=f"Last close: {current_price:.2f}",
    ))
    console.print(analysis.score_label())
    console.print(analysis.coverage_summary())
    console.print()

    # Indicators table
    ind = analysis.indicators
    table = Table(title="Technical Indicators", show_lines=False)
    table.add_column("Indicator", style="dim")
    table.add_column("Value", style="white", width=14)
    for label, value, decimals in (
        ("SMA 7", ind.sma_7, 2), ("SMA 20", ind.sma_20, 2),
        ("SMA 50", ind.sma_50, 2), ("SMA 200", ind.sma_200, 2),
        ("EMA 12", ind.ema_12, 2), ("EMA 26", ind.ema_26, 2),
        ("RSI 14", ind.rsi_14, 1), ("MACD", ind.macd_line, 3),
        ("BB Upper", ind.bb_upper, 2), ("BB Lower", ind.bb_lower, 2),
        ("ATR 14", ind.atr_14, 2), ("Period-weighted typical price", ind.vwap, 2),
    ):
        if value is not None:
            table.add_row(label, f"{value:.{decimals}f}")

    console.print(table)
    console.print()

    # Signals
    if analysis.signals:
        table2 = Table(title="Signal Details", show_lines=False)
        table2.add_column("Signal", style="dim", width=14)
        table2.add_column("Direction", width=10)
        table2.add_column("Weight", width=10)
        table2.add_column("Reason", style="white")
        for s in analysis.signals:
            dir_color = {"BUY": "green", "SELL": "red", "NEUTRAL": "yellow"}.get(s.direction, "white")
            table2.add_row(
                s.name,
                f"[{dir_color}]{s.direction}[/{dir_color}]",
                f"{s.strength:.1f}",
                s.reason,
            )
        console.print(table2)
        console.print()

    if analysis.support_level is not None and analysis.resistance_level is not None:
        console.print(f"20-bar range low: {analysis.support_level:.2f} | high: {analysis.resistance_level:.2f}")


def _print_signals_table(title: str, signals: list[tuple[str, AnalysisResult]]):
    """Print a signals table."""
    table = Table(title=title, show_lines=False)
    table.add_column("Symbol", style="cyan", width=10)
    table.add_column("Signal", width=10)
    table.add_column("Score", width=10)
    table.add_column("Key Reason", style="white")

    for symbol, analysis in signals:
        dir_color = {"BUY": "green", "SELL": "red", "HOLD": "yellow"}.get(analysis.composite_signal, "white")
        strongest = max((s for s in analysis.signals if s.direction == analysis.composite_signal),
                        key=lambda s: s.strength, default=None)
        key_reason = strongest.reason if strongest else "—"
        table.add_row(
            safe_text(symbol),
            f"[{dir_color}]{analysis.composite_signal}[/{dir_color}]",
            f"{analysis.composite_score:+.3f}",
            key_reason,
        )

    console.print(table)
    console.print()


if __name__ == "__main__":
    app()
