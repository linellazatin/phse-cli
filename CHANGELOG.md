# Changelog

## [0.2.1] - 2026-12-05

### Added

- **`phse backtest`**: Added `--fee-rate`, `--slippage-rate`, close exposure, and a buy-and-hold price benchmark. Python results include dated fills and an equity curve.
- **`PseEdgeClient.get_history()`**: Returns bars with requested and observed dates, source, and cache status. `get_price_history()` still returns a list and never serves stale data.

### Fixed

- **`phse backtest`**: Simulates fills at the next observed open after an SMA crossover. Return, drawdown, and Sharpe use marked-to-market equity. The final open position is not counted as a sell, and insufficient history no longer reports zero return.
- **Historical OHLCV**: Sorts bars by date and rejects invalid values or conflicting duplicate dates before caching.
- **`phse analyze`**: Counts MACD once. Neutral rules contribute zero to the score, and fewer than two available rule families yields insufficient data. Zero total volume no longer produces NaN.
- **`phse-bootstrap`**: The console script resolves from installed wheels. Bootstrap logic moved to `phse.bootstrap`; the old entry point targeted `scripts.bootstrap_data`, which the wheel does not package.

### Changed

- **`phse analyze` / `phse why`**: Show the same heuristic score and reasons instead of confidence percentages. List missing indicators and distinguish SMA alignment from crossovers and the 20-bar range from support/resistance.
- **`phse signals`**: Defaults to one year, ranks stocks with matching last-bar dates and rule coverage, and lists skipped and failed symbols.
- **`phse history`**: Excludes the current Manila date and reuses only recent snapshots for the same date range. Shows stale fallback data as such; `--latest` bypasses the cache. Stale bars cannot generate directional signals. Session coverage, volume units, and price adjustment remain unverified.

## [0.2.0] - 2026-01-15

### Added

- **`phse scan --bulk` / `-b`**: Fast full-market scan using frames.pse.com.ph single JSON response. Reduces 368 HTTP calls to 1. Runs in ~1-2s vs 120s+ for traditional mode.
- **`phse scan --enrich`**: Optional pse_edge enrichment for bulk scan — adds market_cap and P/E data to results. Only fetches quotes for requested symbols (not all 367).
- **`StockScreener.bulk_scan()`**: New method that fetches all stocks in one HTTP call, processes in-memory. Supports sorting by gainers/losers/most-active.
- **`StockScreener.scan_symbols()`**: Quick per-symbol lookup for specific symbols — bypasses bulk sort entirely.
- **`PseEdgeClient.get_price_history()`**: New `force` parameter to bypass cache on demand.

### Fixed

- **`phse backtest`**: Fixed fundamentally broken return calculation. Returns are now compounded (geometric mean) instead of arithmetic-summed. Entry/exit prices use actual trade points instead of evenly-spaced approximations. Sharpe ratio uses proper standard deviation of returns instead of max drawdown / 20. Handles initial golden cross when short SMA is already above long SMA at the first valid point.
- **`phse scan` / `StockScreener`**: Fixed `scan/screener.py` returning 0 results with unified client. `get_quote()` now calls the correct signature per client type (1 arg for unified, 2 args for pse_edge).
- **`phse analyze` / `_rsi_signal()`**: Fixed RSI "STRONG" label showing red (bearish color) for bullish range 55-70. Changed to green "APPROACHING OB". Renamed 30-45 range from "WEAK" to "APPROACHING OS" for semantic accuracy.
- **`phse history`**: `--latest` / `-l` flag now actually forces a fresh fetch by passing `force=True` to skip cache.
- **`phse analyze` output**: Fixed unused `arrow` variable in `_print_analysis()` — now properly assigned.

### Changed

- **`UnifiedPseClient.get_companies()`**: Improved fallback chain — triple fallback (frames+edge → edge → frames) instead of single fallback, preventing silent data loss during merge.
- **`phse/data/models.py`**: Removed dead `AnalysisResult` and `TechnicalSignal` Pydantic models (never imported outside this module). Use `phse.analysis.models.AnalysisResult` and `phse.analysis.models.Signal` instead.
- **`phse scan`**: When `--symbols` is used with `--bulk`, switches to fast per-symbol lookup instead of bulk sort.

## [0.1.1] - 2026-01-15

### Fixed

- **`phse alert check`**: Alert output now shows the actual triggering price (not the threshold repeated twice) and includes the UTC datetime when the alert was triggered. 
  - Previously: `Price 7.00 crossed below 7.00`. Now: `Price 6.64 crossed below 7.00 (2026-01-15 14:30:00 UTC)`.
- **pyproject**: fixed chart extra pypi name → `lightweight-charts` (was `lightweight-charts-python`)
- **README**: Fixed architecture diagram (`phse/watchlist/` is a directory, not a file), added missing `phse/data/exceptions.py`, added `--most-active`/`-m` and `--min-volume` scan flags, added `--period` to signals command, fixed chart toggle syntax
- **ruff checks**: fixed source files per ruff check results

### Added

- **PSE Edge health check**: Added `HealthCheckResult` dataclass and `health_check()` to `PseEdgeClient`. Pings `/companyDirectory/search.ax`, validates >50 entries, caches result 5 min. `UnifiedPseClient.get_companies()` uses health check: 
  - when pse_edge healthy, merges frames + pse_edge (original)
  - when down, returns frames-only with empty sector
  - `phse list` detects degraded data and shows warning
- Updated `alert_check()` to return `(alerts, triggering_price)` tuple and fixed alert output to show actual price + datetime.

## [0.1.0] - 2026-11-12

### Added

- **CLI commands**: `quote`, `history`, `list`, `scan`, `analyze`, `signals`, `backtest`, `chart`, `watchlist`, `alert`, `fundamentals`, `dividend`, `why`, `recap`, `about`
- **Data sources**: PSE Edge scraper (HTML/AJAX) + frames.pse.com.ph JSON parser with unified client that merges both
- **Technical indicators**: SMA (7/20/50/200), EMA (12/26), RSI (14), MACD (12/26/9), Bollinger Bands (20,2), ATR (14), VWAP
- **Signal engine**: SMA/EMA crossovers, RSI thresholds, Bollinger breaks, MACD histogram, composite scoring → BUY/HOLD/SELL
- **Backtesting**: SMA crossover strategy with P&L stats (total return, win rate, max drawdown, Sharpe ratio)
- **Interactive charts**: lightweight-charts-python candlestick renderer with volume + indicator overlays
- **Watchlist CRUD**: add/remove/list/clear with JSON storage under `~/.phse-cli/watchlist/`
- **Price alerts**: add/remove/list/check/reset with above/below threshold support
- **Market recap**: `phse recap` shows top gainers, losers, volume leaders
- **Company fundamentals**: P/E, P/BV, market cap, 52-week range, book value
- **Dividend tracker**: list/upcoming/add/remove with ex-date and payment-date
- **Signal explanation**: `phse why <SYMBOL>` shows contributing factors for composite signal
- **Bootstrap script**: `phse-bootstrap [SYMBOLS...] [--all]` for bulk historical data download
- **SQLite caching**: `~/.phse-cli/cache.db` with tables for companies (daily), quotes/ohlcv (EOD-frozen)
- **15 CLI commands** with Typer auto-help and completion

### Technical

- **Architecture**: Domain-separated modules (`data/`, `scan/`, `analysis/`, `chart/`, `watchlist/`, `recap/`, `fundamentals/`, `dividends/`, `why/`)
- **PSE Edge endpoints**: `/companyDirectory/search.ax` (POST, paginated), `/companyPage/stockData.do` (GET), `/common/DisclosureCht.ax` (POST, MM/DD/YYYY dates)
- **frames.pse.com.ph**: Embedded JSON parser from hidden `<input id="JsonId">` field, 367 stocks filtered from 388 entries
- **Unified client**: frames price + pse_edge OHLC/market cap/P/E merging
- **Test symbols**: GCASH (709, limited history), DMC (188, long history), FGEN (600, long history)
- **46 tests** passing (models, scraper, indicators, signals, backtest, chart)
- **Pydantic models**: Company, Quote, OHLCV, TechnicalSignal, AnalysisResult, ScanResult, WatchlistEntry, Alert, MarketSummary
- **Tech stack**: Typer, httpx, lxml, Pydantic, pandas, ta, lightweight-charts-python, rich, aiosqlite
- **Recap performance**: `phse recap` now runs in ~1.3s using a single frames.pse.com.ph API call (previously ~24s with per-stock fetching). All 367 companies are analyzed for gainers/losers/volume.

### Known Issues

see the [section in README](README.md#known-issues).
