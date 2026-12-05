# Philippine Securities Engine (phse)

CLI-first tool for monitoring and analyzing Philippine Stock Exchange (PSE) stocks. It provides heuristic signals for trade research, SQLite caching, and interactive charts.

## Features

- **Live quotes** — Real-time price, volume, change with EOD-frozen SQLite caching
- **Historical data** — OHLCV history (1m/3m/6m/1y) with multi-period support
- **Technical analysis** — SMA, EMA, RSI, MACD, Bollinger bands and ATR, with a period-weighted price only when volume units are known
- **Signal engine** — Heuristic BUY/HOLD/SELL labels from SMA/EMA alignment, RSI thresholds, Bollinger bands and MACD
- **Backtesting** — SMA crossover strategy with total return, win rate, max drawdown, Sharpe ratio
- **Interactive charts** — TradingView-style candlesticks with optional indicator overlays
- **Market scan** — Filter by sector, price range, volume; sort by change/volume/price; fast `--bulk` mode (1 HTTP call vs 368)
- **Watchlist** — Add/remove/list/clear symbols with JSON storage
- **Price alerts** — Set above/below thresholds, check triggers, reset alerts
- **Fundamentals** — P/E, P/BV, market cap, 52-week range, book value
- **Dividend tracker** — Track ex-dates, payment dates, dividend types
- **Signal explanation** — See contributing factors behind each composite signal
- **Market recap** — Top gainers, losers, volume leaders at a glance
- **Dual data sources** — PSE Edge (rich data) + frames.pse.com.ph (fast fallback) with automatic merging
- **Bootstrap** — Bulk download historical data for all or selected symbols

## Install

### From PyPI (recommended)

```bash
pip install phse-cli[chart]   # with chart support
# or
pip install phse-cli           # CLI only
```

### From Source (development)

```bash
git clone https://github.com/linellazatin/phse-cli.git
cd phse
pip install -e ".[chart]"   # with chart support
# or
pip install -e .           # CLI only
```

### Update

```bash
# From PyPI
pip install --upgrade phse-cli[chart]

# From source
git pull
pip install -e .
```

## Quick Start

```bash
# List all PSE-listed companies
phse list

# View a stock quote
phse quote DMC

# View historical prices
phse history DMC --period 6m

# Scan for top gainers/losers
phse scan --top-gainers
phse scan --top-losers
phse scan --symbols DMC,FGEN,GCASH

# Technical analysis
phse analyze DMC
phse analyze DMC --period 1y

# Signal explanation
phse why DMC

# Market recap
phse recap

# Market-wide signals
phse signals --buy
phse signals --symbols DMC,FGEN

# Backtesting
phse backtest DMC --period 1y

# Interactive charts
phse chart DMC --period 1y
phse chart FGEN --no-indicators
```

## Test Symbols

| Symbol | Company | Notes |
|--------|---------|-------|
| GCASH | Mynt, Inc. | Listed Oct 20, 2026 — limited history. Use for scraper validation. |
| DMC | DMCI Holdings, Inc. | Long history — primary test symbol |
| FGEN | First Gen Corporation | Long history — primary test symbol |

## Commands

### Market Data

| Command | Description |
|---------|-------------|
| `phse list [--force]` | List all PSE-listed companies (cached, refreshes daily) |
| `phse quote <SYMBOL> [--latest]` | Show latest stock quote (price, volume, change) |
| `phse history <SYMBOL> [-p 1m\|3m\|6m\|1y]` | Show historical OHLCV data |
| `phse-bootstrap [SYMBOLS...] [--all]` | Bootstrap historical data for symbols |

- Daily history excludes today's Manila bar and shows requested and observed dates. Invalid or conflicting rows are rejected. Session coverage and price adjustments are unverified.
- The cache reuses exact-range responses for up to 24 hours by default. If a fetch fails or returns no bars, an overlapping snapshot from the same lookback may be shown as stale. Stale bars cannot generate signals; `history --latest` skips the cache.
- Historical volume units are unknown, so the CLI omits volume-weighted indicators and chart volume.

### Analysis

| Command | Description |
|---------|-------------|
| `phse analyze <SYMBOL> [-p 1y]` | Technical indicators, heuristic signals, and 20-bar price range |
| `phse why <SYMBOL> [-p 1y]` | Actual contributing factors and indicator availability |
| `phse signals [-b/--buy] [-s/--sell] [-S symbols] [-p 1m\|3m\|6m\|1y]` | Heuristic scan grouped by last bar and rule coverage; default lookback 1y |
| `phse backtest <SYMBOL> [-p 1y] [-s 7] [-l 20] [--fee-rate 0] [--slippage-rate 0]` | SMA crossover backtest, equity-based metrics and a price benchmark |

### Charts

| Command | Description |
|---------|-------------|
| `phse chart <SYMBOL> [-p 1y] [--indicators/--no-indicators] [--block/--no-block]` | Interactive candlestick chart with optional indicator overlays |

### Watchlist & Alerts

| Command | Description |
|---------|-------------|
| `phse watchlist list` | List watchlist symbols |
| `phse watchlist add --symbol DMC` | Add symbol to watchlist |
| `phse watchlist remove --symbol DMC` | Remove symbol from watchlist |
| `phse watchlist clear` | Clear entire watchlist |
| `phse alert add --symbol DMC --threshold 6.00 --below` | Set price alert |
| `phse alert list` | List all alerts |
| `phse alert check --symbol DMC` | Check if alerts triggered |
| `phse alert reset` | Reset triggered alerts |

### Fundamentals & Dividends

| Command | Description |
|---------|-------------|
| `phse fundamentals DMC` | Show company financial metrics |
| `phse dividend list` | List all dividend records |
| `phse dividend upcoming` | Show upcoming dividends |
| `phse dividend add --symbol DMC --ex-date 2026-12-15 --payment-date 2027-01-15 --amount 0.50` | Add dividend record |

### Utilities

| Command | Description |
|---------|-------------|
| `phse about` | Show tool info, version, data source |

## Scan Options

```bash
phse scan --top-gainers          # Top 10 gainers
phse scan --top-losers           # Top 10 losers
phse scan --most-active          # Top 10 by trading value
phse scan --symbols DMC,FGEN     # Target specific stocks (bypasses full scan)
phse scan -n 20                  # Limit results
phse scan --sort volume          # Sort by: symbol, change, volume, price
phse scan --price-min 10 --price-max 100  # Price range
phse scan --min-volume 1000      # Minimum volume filter
```
### Fast Bulk Scan

```bash
phse scan --bulk                 # All 367 stocks in ~1-2s (was 120s+)
phse scan --bulk --top-gainers   # Fast top gainers
phse scan --bulk --enrich        # Add market_cap/P-E via pse_edge
phse scan --bulk --symbols GCASH,FGEN,DMC  # Fast per-symbol lookup
```

## Technical Analysis

### Indicators

| Indicator | Period | Description |
|-----------|--------|-------------|
| SMA | 7, 20, 50, 200 | Simple Moving Average |
| EMA | 12, 26 | Exponential Moving Average |
| RSI | 14 | Relative Strength Index |
| MACD | 12, 26, 9 | Moving Average Convergence Divergence |
| Bollinger Bands | 20, 2 | Price volatility bands |
| ATR | 14 | Average True Range (volatility) |
| Period-weighted typical price | Selected lookback | Daily `(high + low + close) / 3` weighted by share volume; not intraday VWAP. Unavailable when volume units are unknown. |

### Signal Engine

- **SMA alignment**: Price and SMA 7/20 or SMA 50/200 alignment
- **EMA alignment**: EMA 12 vs EMA 26
- **RSI**: >70 overbought, <30 oversold
- **Bollinger**: Price above upper (sell), below lower (buy)
- **MACD**: MACD line relative to its signal line, counted once
- **Composite Score**: Net signed rule weights divided by the available rule families, including neutral families. BUY and SELL use thresholds of +0.30 and -0.30; scores in between are HOLD. Fewer than two families means insufficient data. Scores are not probabilities. `analyze` and `why` show available rules and missing indicators. `signals` only ranks within groups sharing the last-bar date and rule coverage; it lists skipped and failed symbols. The legacy Python `composite_confidence` field remains for compatibility but is not a probability.

### Backtesting

```bash
phse backtest DMC --period 1y --short 7 --long 20
```

- The SMA strategy starts in cash and fills crossovers at the next observed open. Final-bar signals stay unfilled. Buy-and-hold enters at the first eligible open; both mark open positions to the final close.
- Reports return, drawdown, exposure, and Sharpe (252 sessions per year, zero risk-free rate). Fewer than `long SMA + 10` bars means insufficient data.
- `--fee-rate` and `--slippage-rate` default to zero and apply per fill (`--fee-rate 0.001` is 0.1%). The model assumes fractional shares and does not model dividends, corporate actions, or failed fills. It tests SMA crossovers only.

## Architecture

```
phse-cli/
├── phse/
│   ├── cli.py              # Typer CLI with all commands
│   ├── config.py           # Settings (cache dir, throttle, etc.)
│   ├── bootstrap.py        # Historical data bootstrap (phse-bootstrap CLI)
│   ├── analysis/
│   │   ├── __init__.py     # Package exports
│   │   ├── models.py       # IndicatorResult, Signal, AnalysisResult
│   │   ├── indicators.py   # SMA, EMA, RSI, MACD, BB, ATR, VWAP
│   │   ├── signals.py      # Signal engine + composite scoring
│   │   └── backtest.py     # SMA crossover backtest engine
│   ├── chart/
│   │   ├── __init__.py     # Package exports
│   │   └── renderer.py     # lightweight-charts-python renderer
│   ├── data/
│   │   ├── __init__.py     # Package exports
│   │   ├── pse_edge.py     # PSE Edge scraper (HTML/AJAX)
│   │   ├── frames_pse.py   # frames.pse.com.ph JSON parser
│   │   ├── unified.py      # Auto-merges frames_pse + pse_edge
│   │   ├── cache.py        # SQLite caching layer
│   │   ├── exceptions.py   # Custom exceptions
│   │   └── models.py       # Company, Quote, OHLCV models
│   ├── scan/
│   │   ├── __init__.py     # Package exports
│   │   └── screener.py     # Stock screener with filters
│   ├── watchlist/
│   │   ├── __init__.py     # Package exports
│   │   ├── watchlist.py    # Watchlist CRUD
│   │   └── alerts.py       # Price alert management
│   ├── recap/
│   │   ├── __init__.py     # Package exports
│   │   └── recap.py        # Market recap (top gainers/losers)
│   ├── fundamentals/
│   │   ├── __init__.py     # Package exports
│   │   └── fundamentals.py # Company financial metrics
│   ├── dividends/
│   │   ├── __init__.py     # Package exports
│   │   └── dividends.py    # Dividend tracking
│   └── why/
│       ├── __init__.py     # Package exports
│       └── why.py          # Signal explanation
├── tests/
│   ├── test_phse_cli.py   # Core scraper & model tests
│   ├── test_analysis.py    # Indicator, signal, backtest tests
│   └── test_chart.py       # Chart rendering tests
├── scripts/
│   └── bootstrap_data.py   # Shim to phse.bootstrap (not packaged)
├── pyproject.toml
└── README.md
```

## Data Source

Primary: [PSE Edge](https://edge.pse.com.ph) via HTML/AJAX scraping

- **Company list**: `POST /companyDirectory/search.ax` (paginated)
- **Quote**: `GET /companyPage/stockData.do?cmpy_id=X`
- **History**: `POST /common/DisclosureCht.ax` (AJAX with cmpy_id, security_id, dates)

Secondary: [frames.pse.com.ph](https://frames.pse.com.ph) via JSON parsing

- **Quote**: Embedded JSON in hidden input field (fast, lightweight)
- **Company list**: Same JSON (388 entries, filters to ~367 stocks)

Unified client merges both: frames price + pse_edge OHLC/market cap/P/E.

No API key required. Historical prices come from PSE Edge; Frames does not provide history.

## Caching

The default SQLite cache is `~/.phse-cli/cache/phse.db`. Quotes use a separate date-keyed cache. History is reused from validated snapshots in `metadata`, keyed by provider, security and lookback; legacy `ohlcv` rows are not used to infer freshness or coverage.

## Tech Stack

- **CLI**: Typer (auto-help, fast development)
- **HTTP**: httpx (async HTTP client)
- **HTML Parsing**: lxml
- **Data Models**: Pydantic
- **Analysis**: pandas + ta library
- **Charts**: lightweight-charts (TradingView engine)
- **Cache**: SQLite (zero-config)
- **Testing**: pytest

## Tests

```bash
python -m pytest -q  # Includes live PSE checks
python -m pytest -q -k 'not real_data and not TestFramesPseClient and not TestUnifiedPseClient and (not TestPseEdgeClient or test_parse)'  # Offline regression suite
```

## CLI Reference

```bash
phse --help                          # Show all commands
phse COMMAND --help                  # Show command help
phse watchlist --help                # Watchlist help
phse alert --help                    # Alert help
phse dividend --help                 # Dividend help
```
## Known Issues

- **Chart semaphore leak**: `phse chart` may leave leaked multiprocessing semaphores on exit. This is a known issue with `lightweight-charts-python` and doesn't affect functionality.
- **P/E, P/BV, Book Value**: These fields show "N/A" because PSE Edge doesn't provide them in the quote page. They would need to be scraped from a fundamentals page or fetched from an alternative source.
- **Sector display**: Sector information is populated from PSE Edge. If PSE Edge is down, `phse list` falls back to frames.pse.com.ph data with empty sector/listed date columns and shows a warning.
- **PSE Edge availability**: `phse list` now includes a health check for PSE Edge. When PSE Edge is down, the command degrades gracefully using frames.pse.com.ph data (symbol + name only, no sector). The health check is cached for 5 minutes.

## Development

This small tool was built alongside a fully local [Qwen3.6 model](https://huggingface.co/llmfan46/Qwen3.6-35B-A3B-uncensored-heretic-Native-MTP-Preserved-GGUF), served under the following specifications:
- Inference server: [llama.cpp](https://github.com/ggml-org/llama.cpp) (llama-server)
- Consumer-grade, mid-tier PC
  - OS: Fedora 45 Workstation Edition (through isolate multi-user.target)
  - GPU: AMD Ryzen 7 7700X
  - GPU: AMD Radeon RX 7700XT 12GiB
  - RAM: 32GiB

## License

MIT
