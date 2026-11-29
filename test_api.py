"""手动检查两个公开报价源是否能正常获取和解析。"""

from gold_api import QUOTE_MARKETS, fetch_gold_price


def main() -> int:
    failed = False
    for market, definition in QUOTE_MARKETS.items():
        quote = fetch_gold_price(market)
        if quote.error or quote.price is None:
            print(quote.error or f"{definition.label}报价无法识别")
            failed = True
            continue

        print(f"{definition.source}  {quote.price:.2f} {definition.unit}")
        if quote.quoted_at is not None:
            print(f"报价时间 {quote.quoted_at.astimezone():%Y-%m-%d %H:%M:%S %z}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
