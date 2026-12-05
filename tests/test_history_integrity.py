"""Regression tests for historical price integrity."""

from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from phse.config import Settings
from phse.data.cache import Cache
from phse.data.exceptions import PseHttpError
from phse.data.models import OHLCV
from phse.data.pse_edge import PseEdgeClient


def test_cached_history_is_returned_in_chronological_order(tmp_path):
    cache = Cache(Settings(cache_dir=tmp_path))
    cache.set_ohlcv("TEST", [
        {"date": "2026-01-03", "close": 3},
        {"date": "2026-01-01", "close": 1},
        {"date": "2026-01-02", "close": 2},
    ])

    assert [bar["date"] for bar in cache.get_ohlcv("TEST")] == [
        "2026-01-01", "2026-01-02", "2026-01-03"
    ]


def test_partial_cache_does_not_prevent_fetching_requested_history(tmp_path, monkeypatch):
    settings = Settings(cache_dir=tmp_path, throttle_delay=0)
    today = datetime.now(ZoneInfo("Asia/Manila")).date()
    old = OHLCV(date=today - timedelta(days=10), open=1, high=1, low=1, close=1, volume=1)
    new = OHLCV(date=today - timedelta(days=1), open=2, high=2, low=2, close=2, volume=1)
    Cache(settings).set_ohlcv("TEST", [old.model_dump(mode="json")])
    client = PseEdgeClient(settings)
    monkeypatch.setattr(client, "_get", lambda *args: SimpleNamespace(text="<html></html>"))
    monkeypatch.setattr(client, "_fetch_chart_ajax", lambda *args: [old, new])

    assert client.get_price_history(1, "TEST", "1m") == [old, new]


def test_fetched_history_is_sorted_and_rejects_conflicting_dates(tmp_path, monkeypatch):
    settings = Settings(cache_dir=tmp_path, throttle_delay=0)
    today = datetime.now(ZoneInfo("Asia/Manila")).date()
    old = OHLCV(date=today - timedelta(days=2), open=1, high=1, low=1, close=1, volume=1)
    new = OHLCV(date=today - timedelta(days=1), open=2, high=2, low=2, close=2, volume=1)
    client = PseEdgeClient(settings)
    monkeypatch.setattr(client, "_get", lambda *args: SimpleNamespace(text="<html></html>"))
    monkeypatch.setattr(client, "_fetch_chart_ajax", lambda *args: [new, old])
    assert client.get_price_history(1, "TEST") == [old, new]

    conflict = new.model_copy(update={"close": 1.5, "low": 1.5})
    monkeypatch.setattr(client, "_fetch_chart_ajax", lambda *args: [new, conflict])
    with pytest.raises(ValueError, match="duplicate"):
        client.get_price_history(1, "TEST", force=True)


@pytest.mark.parametrize("changes", [
    {"close": float("nan")}, {"open": 0}, {"volume": -1},
    {"high": 0.5}, {"low": 1.5},
])
def test_invalid_price_bars_are_rejected_before_caching(tmp_path, monkeypatch, changes):
    settings = Settings(cache_dir=tmp_path, throttle_delay=0)
    yesterday = datetime.now(ZoneInfo("Asia/Manila")).date() - timedelta(days=1)
    bar = OHLCV(date=yesterday, open=1, high=1, low=1, close=1, volume=1)
    client = PseEdgeClient(settings)
    monkeypatch.setattr(client, "_get", lambda *args: SimpleNamespace(text="<html></html>"))
    monkeypatch.setattr(client, "_fetch_chart_ajax", lambda *args: [bar.model_copy(update=changes)])
    with pytest.raises(ValueError, match="Invalid"):
        client.get_price_history(1, "TEST")
    assert Cache(settings).get_ohlcv("TEST") == []


def test_history_snapshot_is_range_bound_and_stale_is_explicit(tmp_path, monkeypatch):
    settings = Settings(cache_dir=tmp_path, throttle_delay=0, cache_ttl_eod_seconds=60)
    client = PseEdgeClient(settings)
    day = date(2026, 11, 27)
    clock = [datetime(2026, 11, 28, 10, tzinfo=ZoneInfo("Asia/Manila"))]
    monkeypatch.setattr(client, "_history_now", lambda: clock[0], raising=False)
    bar = OHLCV(date=day, open=1, high=1, low=1, close=1, volume=0)
    provisional = bar.model_copy(update={"date": day + timedelta(days=1)})
    calls = []
    monkeypatch.setattr(client, "_get", lambda *args: SimpleNamespace(text="<html></html>"))

    def fetch(*args):
        calls.append(args)
        return [provisional, bar, bar]

    monkeypatch.setattr(client, "_fetch_chart_ajax", fetch)
    first = client.get_history(1, "TEST", "1m")
    assert first.bars == [bar]
    assert first.requested_end == day
    assert first.coverage == "unverified"
    assert first.volume_unit == "unknown"
    assert first.cache_status == "live"
    assert client.get_history(1, "TEST").cache_status == "cached"
    assert len(calls) == 1
    client.get_history(1, "TEST", "3m")
    assert len(calls) == 2

    def failed(*args):
        raise PseHttpError("offline")

    monkeypatch.setattr(client, "_get", failed)
    clock[0] += timedelta(minutes=2)
    stale = client.get_history(1, "TEST")
    assert stale.cache_status == "stale"
    assert stale.bars == [bar]
    with pytest.raises(PseHttpError, match="offline"):
        client.get_price_history(1, "TEST")
    with pytest.raises(PseHttpError, match="offline"):
        client.get_history(1, "TEST", force=True)
    clock[0] += timedelta(days=1)
    shifted = client.get_history(1, "TEST")
    assert shifted.cache_status == "stale"
    assert shifted.requested_end == day + timedelta(days=1)
    assert shifted.bars == [bar]


def test_malformed_ajax_rows_cannot_be_silently_cached(tmp_path, monkeypatch):
    client = PseEdgeClient(Settings(cache_dir=tmp_path, throttle_delay=0))
    html = '<select name="security_id"><option selected value="1"></option></select>'
    monkeypatch.setattr(client, "_get", lambda *args: SimpleNamespace(text=html))
    monkeypatch.setattr(client, "_post", lambda *args, **kwargs: SimpleNamespace(
        status_code=200, json=lambda: {"chartData": [{"CHART_DATE": "bad date"}]}
    ))
    with pytest.raises(ValueError, match="Malformed"):
        client.get_price_history(1, "TEST")


def test_invalid_snapshot_cannot_be_fresh_or_a_stale_fallback(tmp_path, monkeypatch):
    settings = Settings(cache_dir=tmp_path, throttle_delay=0)
    client = PseEdgeClient(settings)
    monkeypatch.setattr(client, "_get", lambda *args: SimpleNamespace(text="<html></html>"))
    day = client._history_now().date() - timedelta(days=1)
    bar = OHLCV(date=day, open=1, high=1, low=1, close=1, volume=1)
    monkeypatch.setattr(client, "_fetch_chart_ajax", lambda *args: [bar])
    assert client.get_history(1, "TEST").bars == [bar]
    cache = Cache(settings)
    key = f"history:v1:{client.base_url}:1:TEST:1m"
    snapshot = cache.get(key)
    snapshot["bars"][0]["close"] = 0
    cache.set(key, snapshot)
    monkeypatch.setattr(client, "_fetch_chart_ajax", lambda *args: [])
    empty = client.get_history(1, "TEST")
    assert empty.cache_status == "unavailable"
    assert empty.bars == []
