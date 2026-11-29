"""按品种保存最近一次成功获取的报价。"""

import json
import logging
from dataclasses import asdict
from datetime import datetime
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile

from config import CONFIG_DIR
from gold_api import CGB_MARKET, QUOTE_MARKETS, GoldPriceData


_CACHE_DIR = Path(CONFIG_DIR)
_NUMBER_FIELDS = ("price", "open_price", "high", "low", "change", "change_pct")
_logger = logging.getLogger(__name__)


def load_cached_quote(market: str = CGB_MARKET) -> GoldPriceData | None:
    source = QUOTE_MARKETS[market].url
    cache_path = _CACHE_DIR / f"quote_{market}.json"
    try:
        record = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("source") != source:
            return None
        timestamp = datetime.fromisoformat(record["timestamp"])
        if timestamp.tzinfo is None:
            return None
        values = {}
        for name in _NUMBER_FIELDS:
            value = record.get(name)
            if value is not None and (type(value) not in (int, float) or not isfinite(value)):
                return None
            values[name] = value
        if values["price"] is None or values["price"] <= 0:
            return None
        raw_quote_time = record.get("quoted_at")
        quoted_at = datetime.fromisoformat(raw_quote_time) if raw_quote_time else None
        if quoted_at is not None and quoted_at.tzinfo is None:
            return None
        return GoldPriceData(**values, timestamp=timestamp, quoted_at=quoted_at)
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return None


def save_cached_quote(quote: GoldPriceData, market: str = CGB_MARKET) -> None:
    if quote.error or quote.price is None or not isfinite(quote.price) or quote.price <= 0:
        return

    record = asdict(quote)
    record.pop("error")
    record["timestamp"] = quote.timestamp.astimezone().isoformat(timespec="seconds")
    record["quoted_at"] = quote.quoted_at.isoformat() if quote.quoted_at else None
    record["source"] = QUOTE_MARKETS[market].url
    cache_path = _CACHE_DIR / f"quote_{market}.json"
    temporary_path = None
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=_CACHE_DIR, delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            json.dump(record, handle, allow_nan=False)
        temporary_path.replace(cache_path)
    except (OSError, ValueError) as exc:
        _logger.warning("无法保存报价缓存 (%s)", exc)
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                _logger.debug("无法移除报价缓存临时文件", exc_info=True)
