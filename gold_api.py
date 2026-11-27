"""
ITGeeker Gold Widget - 黄金价格数据获取模块

数据源：
  广发银行积存金（第三方日金价公开页面）

开发者: 技术奇客ITGeeker.net
版本: v1.3.5.0
"""

import re
import shutil
import subprocess
from datetime import datetime
from typing import Optional

import requests


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
class GoldPriceData:
    """黄金价格数据容器"""

    def __init__(self):
        self.price: float = 0.0
        self.open_price: float = 0.0
        self.change: float = 0.0
        self.change_pct: float = 0.0
        self.high: float = 0.0
        self.low: float = 0.0
        self.prev_close: float = 0.0
        self.currency: str = "CNY"
        self.unit: str = "元/克"
        self.timestamp: datetime = datetime.now()
        self.source: str = ""
        self.error: str = ""

    @property
    def is_up(self) -> bool:
        return self.change >= 0


# ---------------------------------------------------------------------------
# 通用请求辅助
# ---------------------------------------------------------------------------
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def _get(url: str, timeout=10, extra_headers: dict = None, encoding=None) -> Optional[requests.Response]:
    h = dict(_HEADERS)
    if extra_headers:
        h.update(extra_headers)
    try:
        resp = requests.get(url, headers=h, timeout=timeout)
        if encoding:
            resp.encoding = encoding
        return resp
    except Exception:
        return None


def _get_html_with_curl(url: str, timeout=10) -> Optional[str]:
    """用系统 curl 拉取页面文本。"""
    curl_exe = shutil.which("curl.exe") or shutil.which("curl")
    if not curl_exe:
        return None

    command = [
        curl_exe,
        "-sSLf",
        "--max-time",
        str(timeout),
        "-A",
        _HEADERS["User-Agent"],
        "-H",
        "Accept-Language: zh-CN,zh;q=0.9,en;q=0.8",
        url,
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout + 3,
            check=False,
        )
    except Exception:
        return None

    if result.returncode != 0:
        return None
    return result.stdout or None


def _to_float(value, default: float = 0.0) -> float:
    """接口字段可能为空字符串或 '--'，统一安全转浮点。"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_signed_number(value, default: float = 0.0) -> float:
    """解析网页中带正负号、百分号或逗号的价格数字。"""
    if value is None:
        return default
    cleaned = str(value).strip().replace(",", "").replace("%", "").replace("元/克", "")
    return _to_float(cleaned, default)


def _extract_label_value(html: str, label: str) -> Optional[str]:
    """从日金价详情区提取“今开/最高/昨收/最低”等标签后的数字。"""
    pattern = re.compile(
        r"<p[^>]*>\s*"
        + re.escape(label)
        + r"\s*</p>\s*<p[^>]*>\s*([+-]?\d+(?:\.\d+)?)\s*</p>",
        re.IGNORECASE | re.DOTALL,
    )
    match = pattern.search(html)
    return match.group(1) if match else None


# ---------------------------------------------------------------------------
# 数据源：广发银行积存金（第三方日金价公开页面）
# ---------------------------------------------------------------------------
def fetch_cgb_jcj_from_rijinjia(timeout=10) -> Optional[GoldPriceData]:
    """
    从日金价公开页面读取广发银行积存金实时行情。

    支付宝/蚂蚁财富内目前没有公开、稳定、免登录的官方行情接口；
    因此这里使用明确标注的第三方公开页面，仅作价格显示参考。
    """
    try:
        html = _get_html_with_curl(
            "https://www.rijinjia.com/price/cgb-jcj.html",
            timeout=timeout,
        )
        if html is None:
            resp = _get("https://www.rijinjia.com/price/cgb-jcj.html", timeout=timeout)
            if not resp or resp.status_code != 200:
                return None
            html = resp.text

        quote_match = re.search(
            r'<div class="text-right">(.*?)</div>\s*</div>',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        quote = quote_match.group(1) if quote_match else html

        price_match = re.search(
            r'<span[^>]*text-4xl[^>]*>([^<]+)</span>',
            quote,
            re.IGNORECASE,
        )
        change_match = re.search(
            r'<span[^>]*text-lg[^>]*font-semibold[^>]*>([^<]+)</span>',
            quote,
            re.IGNORECASE,
        )
        pct_match = re.search(r'rounded-xl">([^<]+)</span>', quote, re.IGNORECASE)

        if not price_match:
            return None

        price = _parse_signed_number(price_match.group(1))
        if price <= 0:
            return None

        change = _parse_signed_number(change_match.group(1) if change_match else None)
        change_pct = _parse_signed_number(pct_match.group(1) if pct_match else None)
        open_price = _parse_signed_number(_extract_label_value(html, "今开"))
        high = _parse_signed_number(_extract_label_value(html, "最高"))
        prev_close = _parse_signed_number(_extract_label_value(html, "昨收"))
        low = _parse_signed_number(_extract_label_value(html, "最低"))

        # 第三方页面字段不完整时，用价格与昨收/涨跌互相补齐。
        if not prev_close and change:
            prev_close = round(price - change, 3)
        if not change and prev_close:
            change = round(price - prev_close, 3)
        if not change_pct and prev_close:
            change_pct = round(change / prev_close * 100, 3) if change else 0.0

        data = GoldPriceData()
        data.currency = "CNY"
        data.unit = "元/克"
        data.price = round(price, 3)
        data.open_price = round(open_price, 3)
        data.high = round(high, 3)
        data.low = round(low, 3)
        data.prev_close = round(prev_close, 3)
        data.change = round(change, 3)
        data.change_pct = round(change_pct, 3)
        data.timestamp = datetime.now()
        data.source = "日金价(广发银行积存金)"
        return data
    except Exception:
        return None


def fetch_gold_price(currency: str = "CNY", data_source: Optional[str] = "cgb_jcj") -> GoldPriceData:
    """获取广发银行积存金价格。"""
    result = fetch_cgb_jcj_from_rijinjia()
    if result and not result.error:
        return result

    err = GoldPriceData()
    err.currency = "CNY"
    err.unit = "元/克"
    err.error = "积存金价格获取失败，请检查网络"
    err.timestamp = datetime.now()
    return err
