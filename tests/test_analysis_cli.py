"""Deterministic CLI checks for history quality and analysis decisions."""

import tomllib
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from phse import __version__, cli
from phse.data.frames_pse import FramesPseClient
from phse.data.models import HistoryResult, OHLCV
from phse.data.pse_edge import PseEdgeClient
from phse.why import why


def history_result(count=50, status="live", last=date(2026, 11, 27)):
    bars = [OHLCV(date=last - timedelta(days=count - 1 - i), open=10 + i,
                  high=10 + i, low=10 + i, close=10 + i, volume=100) for i in range(count)]
    return HistoryResult(bars=bars, requested_start=last - timedelta(days=364),
                         requested_end=last, cache_status=status)


def install_client(monkeypatch, get_history, symbols=("TEST",)):
    companies = [SimpleNamespace(cmpy_id=i, symbol=s) for i, s in enumerate(symbols, 1)]
    client = SimpleNamespace(get_history=get_history, get_companies=lambda: companies,
                             resolve_symbol=lambda _: companies[0])
    monkeypatch.setattr(cli, "PseEdgeClient", lambda settings: client)
    monkeypatch.setattr(why, "PseEdgeClient", lambda settings: client)


def test_version_surfaces_match():
    metadata = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())
    assert metadata["project"]["version"] == __version__
    result = CliRunner().invoke(cli.app, ["about"])
    assert result.exit_code == 0, result.output
    assert f"Version: {__version__}" in result.output
    for client in (FramesPseClient(), PseEdgeClient()):
        with client._client as http:
            assert http.headers["User-Agent"].startswith(f"phse-cli/{__version__} ")


def test_history_can_display_stale_data_but_directional_analysis_cannot(monkeypatch):
    install_client(monkeypatch, lambda *args, **kwargs: history_result(status="stale"))
    runner = CliRunner()
    history = runner.invoke(cli.app, ["history", "TEST"])
    assert history.exit_code == 0, history.output
    assert "stale" in history.output and "observed" in history.output
    for command in ("analyze", "why"):
        result = runner.invoke(cli.app, [command, "TEST"])
        assert result.exit_code == 0, result.output
        assert "stale" in result.output
        assert "directional signals suppressed" in result.output
        assert "Heuristic score" not in result.output


def test_chart_omits_unverified_volume_and_labels_stale_history(monkeypatch):
    pytest.importorskip("lightweight_charts")
    from phse.chart import renderer

    install_client(monkeypatch, lambda *args: history_result(status="stale"))
    options = {}

    def render(*args, **kwargs):
        options.update(kwargs)
        return SimpleNamespace(show=lambda **kwargs: None)

    monkeypatch.setattr(renderer, "render_chart", render)
    result = CliRunner().invoke(cli.app, ["chart", "TEST", "--no-block"])
    assert result.exit_code == 0, result.output
    assert "volume units: unknown" in result.output
    assert options["show_volume"] is False
    assert options["title"] == "TEST through 2026-11-27 (stale)"


def test_analyze_and_why_agree_and_explain_incomplete_coverage(monkeypatch):
    install_client(monkeypatch, lambda *args, **kwargs: history_result(30))
    runner = CliRunner()
    analyze = runner.invoke(cli.app, ["analyze", "TEST"])
    explain = runner.invoke(cli.app, ["why", "TEST"])
    for result in (analyze, explain):
        assert result.exit_code == 0, result.output
        assert "MACD" in result.output and "SMA 200" in result.output
        assert "not a probability" in result.output
        assert "2026-11-27" in result.output
        assert "unknown" in result.output
    assert "Period-weighted typical price" not in analyze.output
    assert "20-bar range low" in analyze.output
    assert "bullish alignment" in explain.output


def test_signals_scan_reports_skips_and_groups_unlike_inputs(monkeypatch):
    def fetch(_, symbol, period):
        assert period == "1y"
        if symbol == "FAIL":
            raise ValueError("malformed history")
        if symbol == "SHORT":
            return history_result(5)
        if symbol == "STALE":
            return history_result(status="stale")
        return history_result(220 if symbol == "LONG" else 30)

    install_client(monkeypatch, fetch, ("LONG", "TEST", "SHORT", "STALE", "FAIL"))
    result = CliRunner().invoke(cli.app, ["signals"])
    assert result.exit_code == 0, result.output
    assert "2 analyzed" in result.output
    assert "1 stale" in result.output and "1 insufficient" in result.output
    assert "1 failed" in result.output and "FAIL" in result.output
    assert result.output.count("Coverage group:") == 2


def test_backtest_cli_shows_evaluation_window_and_exposure(monkeypatch):
    install_client(monkeypatch, lambda *args: history_result())
    result = CliRunner().invoke(cli.app, ["backtest", "TEST", "--short", "2", "--long", "3"])
    assert result.exit_code == 0, result.output
    assert "Evaluation window" in result.output
    assert "Close exposure" in result.output
    assert "0 buys, 0 sells" in result.output
    assert "0.00%" in result.output and "N/A" in result.output


def test_backtest_cli_rejects_invalid_sma_periods_before_fetch(monkeypatch):
    def fetch(*args):
        pytest.fail("history fetched for invalid parameters")

    install_client(monkeypatch, fetch)
    result = CliRunner().invoke(cli.app, ["backtest", "TEST", "--short", "20", "--long", "7"])
    assert result.exit_code != 0
    assert "SMA periods must satisfy" in result.output
