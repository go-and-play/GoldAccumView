"""获取广发银行积存金和国际现货黄金报价。"""

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from math import isfinite

import requests


CGB_MARKET = "cgb_jcj"
XAU_MARKET = "xau_usd"
QUOTE_URL = "https://www.rijinjia.com/price/cgb-jcj.html"
PRODUCT_NAME = "广发银行积存金"
QUOTE_SOURCE = f"日金价（{PRODUCT_NAME}）"
PRICE_UNIT = "元/克"
GOLD_API_URL = "https://api.gold-api.com/price/XAU"


@dataclass(frozen=True)
class QuoteMarket:
    label: str
    source: str
    unit: str
    currency_symbol: str
    url: str
    minimum_interval: int = 0


QUOTE_MARKETS = {
    XAU_MARKET: QuoteMarket("国际金价", "Gold API", "美元/金衡盎司", "$", GOLD_API_URL, 30),
    CGB_MARKET: QuoteMarket("广发积存金", QUOTE_SOURCE, PRICE_UNIT, "¥", QUOTE_URL),
}


_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html, */*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

# 只在正文的实时报价区取值，避免误读页面上的其他产品或图表。
_QUOTE_SECTION = re.compile(
    r"<!--\s*实时报价区\s*-->(.*?)<!--\s*行情图表\s*-->", re.DOTALL
)
_PRODUCT_HEADING = re.compile(rf"<h1\b[^>]*>\s*{PRODUCT_NAME}\s*</h1>", re.IGNORECASE)
_PRICE = re.compile(r"<span[^>]*\btext-4xl\b[^>]*>([^<]+)</span>", re.IGNORECASE)
_CHANGE = re.compile(r"<span[^>]*\btext-lg\b[^>]*\bfont-semibold\b[^>]*>([^<]+)</span>", re.IGNORECASE)
_CHANGE_PCT = re.compile(r"<span[^>]*\brounded-xl\b[^>]*>([^<]+)</span>", re.IGNORECASE)


@dataclass
class GoldPriceData:
    """黄金报价，缺失字段用 None 表示。"""

    price: float | None = None
    open_price: float | None = None
    high: float | None = None
    low: float | None = None
    change: float | None = None
    change_pct: float | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now().astimezone())
    error: str = ""
    quoted_at: datetime | None = None


def _get_html_with_curl(timeout: float) -> str | None:
    curl_exe = shutil.which("curl.exe") or shutil.which("curl")
    if not curl_exe:
        return None

    command = [curl_exe, "-fsSL", "--max-time", str(timeout)]
    for name, value in _HEADERS.items():
        command.extend(("--header", f"{name}: {value}"))
    command.append(QUOTE_URL)
    try:
        result = subprocess.run(command, capture_output=True, timeout=timeout + 1, check=True)
        return result.stdout.decode("utf-8") or None
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None


def _number(match: re.Match[str] | None) -> float | None:
    if match is None:
        return None
    text = match[1].strip().removesuffix("元/克").removesuffix("%").replace(",", "")
    try:
        value = float(text)
    except ValueError:
        return None
    return value if isfinite(value) else None


def _detail(section: str, label: str) -> float | None:
    return _number(re.search(rf"<p\b[^>]*>\s*{label}\s*</p>\s*<p\b[^>]*>([^<]+)</p>", section))


def _parse_quote(html: str) -> GoldPriceData | None:
    section = _QUOTE_SECTION.search(html)
    if section is None or not _PRODUCT_HEADING.search(section[1]):
        return None

    quote = section[1]
    price = _number(_PRICE.search(quote))
    if price is None or price <= 0:
        return None

    change = _number(_CHANGE.search(quote))
    change_pct = _number(_CHANGE_PCT.search(quote))
    prev_close = _detail(quote, "昨收")
    if prev_close is None and change is not None:
        prev_close = price - change
    if prev_close is not None and prev_close > 0:
        if change is None:
            change = round(price - prev_close, 3)
        if change_pct is None:
            change_pct = round(change / prev_close * 100, 3)

    return GoldPriceData(
        price=price,
        open_price=_detail(quote, "今开"),
        high=_detail(quote, "最高"),
        low=_detail(quote, "最低"),
        change=change,
        change_pct=change_pct,
    )


def _fetch_cgb_quote(timeout: float) -> GoldPriceData:
    html = _get_html_with_curl(timeout)
    if html is None:
        try:
            response = requests.get(QUOTE_URL, headers=_HEADERS, timeout=timeout)
            response.raise_for_status()
            html = response.content.decode("utf-8")
        except requests.RequestException:
            return GoldPriceData(error="积存金行情暂不可用")
        except UnicodeDecodeError:
            return GoldPriceData(error="积存金报价无法识别")

    return _parse_quote(html) or GoldPriceData(error="积存金报价无法识别")


def _fetch_xau_quote(timeout: float) -> GoldPriceData:
    try:
        response = requests.get(GOLD_API_URL, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException:
        return GoldPriceData(error="国际金价暂不可用")

    try:
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("symbol") != "XAU" or payload.get("currency") != "USD":
            raise ValueError("Unexpected market")
        price = payload["price"]
        quoted_at = datetime.fromisoformat(payload["updatedAt"])
        if type(price) not in (int, float) or not isfinite(price) or price <= 0 or quoted_at.tzinfo is None:
            raise ValueError("Invalid price or timestamp")
    except (KeyError, TypeError, ValueError, OverflowError):
        return GoldPriceData(error="国际金价报价无法识别")

    return GoldPriceData(price=float(price), quoted_at=quoted_at)


def fetch_gold_price(market: str = CGB_MARKET, *, timeout: float = 10) -> GoldPriceData:
    """按品种获取报价。"""
    if market == XAU_MARKET:
        return _fetch_xau_quote(timeout)
    if market == CGB_MARKET:
        return _fetch_cgb_quote(timeout)
    raise ValueError(f"Unsupported quote market: {market}")
