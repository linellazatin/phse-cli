"""Signal explanation based on the signal engine's actual output."""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel

from ..analysis import compute_indicators, generate_signals
from ..config import get_settings
from ..data.pse_edge import PseEdgeClient

console = Console()


def explain_signal(symbol: str, period: str = "1y") -> None:
    """Explain why a stock got its current signal."""
    client = PseEdgeClient(get_settings())
    try:
        series = client.get_history(0, symbol, period)
    except Exception as e:
        console.print(f"Error fetching history: {e}", style="bold red", markup=False)
        return
    console.print(series.summary(), markup=False)
    if series.cache_status == "stale":
        console.print("[yellow]Stale history: directional signals suppressed.[/yellow]")
        return
    ohlcv = series.bars
    if len(ohlcv) < 20:
        console.print(f"[yellow]Insufficient data: need at least 20 bars; got {len(ohlcv)}.[/yellow]")
        return

    # History volume units are unverified, so skip volume-weighted indicators
    indicators = compute_indicators(ohlcv, symbol, volume_known=False)
    result = generate_signals(indicators, ohlcv[-1].close)
    color = {"BUY": "green", "SELL": "red", "HOLD": "yellow"}.get(
        result.composite_signal, "white"
    )
    console.print()
    console.print(Panel(
        f"[bold]{symbol}[/bold] — Signal Explanation\n"
        f"[dim]Period: {period} | Bars: {len(ohlcv)} | "
        f"Last bar: {ohlcv[-1].date}[/dim]",
        title=f"[bold]Why {symbol}?[/bold]",
        border_style="blue",
    ))
    console.print(f"\n[bold]Composite Signal:[/bold] [{color}]{result.composite_signal}[/{color}]")
    console.print(result.score_label())
    console.print(result.coverage_summary())
    console.print("\n[bold]Contributing Factors:[/bold]")
    if not result.signals:
        console.print("  No rule cast a directional vote.")
    for i, signal in enumerate(result.signals, 1):
        console.print(f"  {i}. {signal.reason}")
    console.print()
