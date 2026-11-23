"""The news collector: polls each enabled source at its interval and stores what it finds.

Runs as a long-lived process (systemd user service quant-news, scripts/news_collect.sh).  One source failing
never stops the others; every fetch is recorded in the fetches table.  A source that is not installed on this
host (SourceUnavailable) is retried only every hour, so its log line does not repeat every few minutes.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .model import now_text
from .sources import Source, SourceUnavailable
from .store import NewsStore, SaveResult

LOGGER = logging.getLogger("quant_system.news")
UNAVAILABLE_RETRY = 3600.0
SOCKET_TIMEOUT = 60.0   # many AKShare calls pass no timeout to requests; this bounds a stuck connection


@dataclass
class FetchOutcome:
    source: str
    ok: bool
    result: SaveResult | None
    seconds: float
    error: str | None = None


class Collector:
    def __init__(self, store: NewsStore, sources: list[Source], clock: Callable[[], float] = time.monotonic):
        self.store = store
        self.sources = [s for s in sources if s.enabled]
        self.clock = clock
        self.next_due: dict[str, float] = {}
        self.stop = threading.Event()
        self.stuck = 0   # fetch threads still running after their timeout
        self.join_grace = 5.0   # seconds past a source's timeout before its fetch is abandoned

    def run_source(self, source: Source) -> FetchOutcome:
        """Fetch one source (bounded by its timeout) and store the items."""
        started_text, started = now_text(), time.monotonic()
        box: dict = {}

        def work() -> None:
            try:
                box["items"] = source.fetch()
            except BaseException as exc:  # noqa: BLE001 - reported below
                box["error"] = exc

        # A thread per fetch: a source that hangs past its timeout is abandoned without blocking the others.
        thread = threading.Thread(target=work, name=f"news-{source.id}", daemon=True)
        thread.start()
        thread.join(source.timeout + self.join_grace)
        try:
            if thread.is_alive():
                self.stuck += 1
                raise TimeoutError(f"timed out after {source.timeout:g}s ({self.stuck} stuck so far)")
            if "error" in box:
                raise box["error"]
            result = self.store.save(box["items"])
            outcome = FetchOutcome(source.id, True, result, time.monotonic() - started)
        except Exception as exc:  # noqa: BLE001 - any source error is recorded, never raised
            outcome = FetchOutcome(source.id, False, None, time.monotonic() - started, f"{type(exc).__name__}: {exc}")
        self.store.log_fetch(source.id, started_text, outcome.seconds, outcome.ok, outcome.result, outcome.error)
        if outcome.ok:
            r = outcome.result
            LOGGER.info("%s: %d items, %d new, %d updated (%.1fs)", source.id, r.items, r.new, r.updated, outcome.seconds)
        else:
            LOGGER.warning("%s failed: %s", source.id, outcome.error)
        return outcome

    def due(self, now: float) -> list[Source]:
        return [s for s in self.sources if self.next_due.get(s.id, 0.0) <= now]

    def step(self) -> list[FetchOutcome]:
        """Run every source that is due; returns their outcomes."""
        outcomes = []
        for source in self.due(self.clock()):
            outcome = self.run_source(source)
            outcomes.append(outcome)
            unavailable = not outcome.ok and outcome.error and outcome.error.startswith(SourceUnavailable.__name__)
            delay = UNAVAILABLE_RETRY if unavailable else source.interval_minutes * 60
            self.next_due[source.id] = self.clock() + delay
            if self.stop.is_set():
                break
        return outcomes

    def run_forever(self) -> None:
        socket.setdefaulttimeout(SOCKET_TIMEOUT)
        LOGGER.info("news collector started: %s", ", ".join(f"{s.id}/{s.interval_minutes:g}m" for s in self.sources))
        last_prune = 0.0
        while not self.stop.is_set():
            self.step()
            if self.clock() - last_prune > 86400:
                self.store.prune_fetches()
                last_prune = self.clock()
            upcoming = min(self.next_due.values(), default=self.clock() + 60)
            self.stop.wait(max(1.0, min(60.0, upcoming - self.clock())))
        LOGGER.info("news collector stopped")
