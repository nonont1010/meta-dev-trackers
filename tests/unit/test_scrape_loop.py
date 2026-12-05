"""serve --scrape-every: the loop scrapes on each tick and survives tracker errors."""

import threading

from metatrack import commands, web
from metatrack.errors import NotFound


def test_loop_scrapes_each_tick_and_logs_each_error_once(tmp_path, monkeypatch):
    stop = threading.Event()
    calls, logs = [], []
    outcomes = [NotFound("no_plan", "x"), NotFound("no_plan", "x"), None, NotFound("no_plan", "x")]

    def fake_scrape(store, *, now):
        calls.append(now)
        out = outcomes[len(calls) - 1]
        if len(calls) == len(outcomes):
            stop.set()
        if out:
            raise out
        return {}

    monkeypatch.setattr(commands, "scrape", fake_scrape)
    web.scrape_loop(object(), 0.001, stop, now=lambda: "t", log=logs.append)
    assert len(calls) == 4
    assert logs == ["scrape: no_plan", "scrape: no_plan"]


def test_start_scraper_stops(tmp_path, monkeypatch):
    seen = threading.Event()
    monkeypatch.setattr(commands, "scrape", lambda store, *, now: seen.set() or {})
    stop = web.start_scraper(object(), 0.01)
    try:
        assert seen.wait(2)
    finally:
        stop.set()
