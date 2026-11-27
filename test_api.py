from gold_api import fetch_cgb_jcj_from_rijinjia, fetch_gold_price

print("--- 测试广发银行积存金 ---")

r0 = fetch_cgb_jcj_from_rijinjia()
if r0:
    print(f"广发积存金: price={r0.price} {r0.unit}  涨跌={r0.change:+} ({r0.change_pct:+}%)  src={r0.source}")
else:
    print("广发积存金: None")

print()
d = fetch_gold_price()
if d.error:
    print("广发积存金最终结果 ERROR:", d.error)
else:
    sign = "+" if d.change >= 0 else ""
    print(f"广发积存金最终结果: {d.price} {d.unit}  涨跌:{sign}{d.change} ({sign}{d.change_pct}%)  来源:{d.source}")
