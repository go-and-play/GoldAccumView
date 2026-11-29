"""独立于浮窗计时器的后台行情轮询。"""

from dataclasses import dataclass
from threading import Condition
from time import monotonic

from PySide6.QtCore import QThread

from gold_api import QUOTE_MARKETS, GoldPriceData, fetch_gold_price
from quote_cache import load_cached_quote, save_cached_quote


POLL_DELAY_SECONDS = 0.0001
_MAX_RETRY_DELAY = 300
_MIN_RETRY_DELAY = 1
_CACHE_WRITE_INTERVAL = 1


@dataclass(frozen=True)
class QuoteSnapshot:
    quote: GoldPriceData | None = None
    cached: bool = False
    error: str = ""


class QuotePoller(QThread):
    def __init__(self, market: str, parent=None):
        super().__init__(parent)
        self._condition = Condition()
        self._market = market
        self._stopping = False
        self._snapshots: dict[str, QuoteSnapshot] = {}
        for name in QUOTE_MARKETS:
            quote = load_cached_quote(name)
            self._snapshots[name] = QuoteSnapshot(quote, cached=quote is not None)

    def select_market(self, market: str):
        with self._condition:
            self._market = market
            self._condition.notify()

    def snapshot(self, market: str) -> QuoteSnapshot:
        with self._condition:
            return self._snapshots[market]

    def stop(self):
        with self._condition:
            self._stopping = True
            self._condition.notify()
        self.wait()

    def run(self):
        next_request: dict[str, float] = {}
        retry_delays: dict[str, float] = {}
        next_cache_write: dict[str, float] = {}
        pending_cache: dict[str, GoldPriceData] = {}

        while True:
            with self._condition:
                if self._stopping:
                    break
                market = self._market
                remaining = next_request.get(market, 0) - monotonic()
                if remaining > 0:
                    self._condition.wait(remaining)
                    continue

            interval = max(POLL_DELAY_SECONDS, QUOTE_MARKETS[market].minimum_interval)
            result = fetch_gold_price(market)
            finished_at = monotonic()
            success = not result.error and result.price is not None

            if success:
                retry_delays.pop(market, None)
                next_request[market] = finished_at + interval
                snapshot = QuoteSnapshot(result)
                pending_cache[market] = result
            else:
                delay = min(_MAX_RETRY_DELAY, max(_MIN_RETRY_DELAY, 2 * retry_delays.get(market, interval)))
                retry_delays[market] = delay
                next_request[market] = finished_at + delay
                previous = self.snapshot(market).quote
                snapshot = QuoteSnapshot(previous, cached=previous is not None, error=result.error or "报价无法识别")

            with self._condition:
                self._snapshots[market] = snapshot

            if market in pending_cache and finished_at >= next_cache_write.get(market, 0):
                save_cached_quote(pending_cache.pop(market), market)
                next_cache_write[market] = finished_at + _CACHE_WRITE_INTERVAL

        for market, quote in pending_cache.items():
            save_cached_quote(quote, market)
