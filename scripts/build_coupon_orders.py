#!/usr/bin/env python3
"""コード（印刷した券・クーポン）経由のEC注文を集計して coupon_orders.json を作る。

使い方: python3 scripts/build_coupon_orders.py shopify_result.json [more_orders_page.json ...] > coupon_orders.json
入力は coupon_orders_query.graphql の結果（{"data": {...}} でも {...} でも可）。2ファイル目以降は orders の続きのページ。

分類ルール（2026-12-11 大基さん承認）：
  割引タイトルの接頭辞で「流入」を決める。Shopify の参照元（Google・direct など）は使わない。
  券を持って来た人は検索や直打ちで来るため、参照元では区別できないから。
"""
import json, sys
from datetime import datetime, timezone, timedelta

JST = timezone(timedelta(hours=9))
CHANNELS = [  # (割引タイトルの接頭辞, 表示名)
    ("コンペ協賛_", "コンペ協賛カード"),
    ("紹介お礼_", "紹介お礼券"),
]
LINE_CODES = {"TG4YKH72E4KB": "LINE登録クーポン"}


def unwrap(d):
    return d.get("data", d)


def channel_of(title, code):
    for prefix, name in CHANNELS:
        if title.startswith(prefix):
            return name
    if code in LINE_CODES:
        return LINE_CODES[code]
    return "その他のコード"


def yen(s):
    return int(round(float(s or 0)))


def main(paths):
    first = unwrap(json.load(open(paths[0], encoding="utf-8")))
    orders = list(first["orders"]["nodes"])
    for p in paths[1:]:
        orders += unwrap(json.load(open(p, encoding="utf-8")))["orders"]["nodes"]
    code_info = {}
    for n in first["discountNodes"]["nodes"]:
        d = n.get("discount") or {}
        if d.get("__typename") != "DiscountCodeBasic":
            continue
        for c in d["codes"]["nodes"]:
            code_info[c["code"].upper()] = d

    rows = []
    for o in orders:
        codes = [c.upper() for c in (o.get("discountCodes") or [])]
        if not codes:
            continue
        code = codes[0]
        title = (code_info.get(code) or {}).get("title", "")
        lv = ((o.get("customerJourneySummary") or {}).get("lastVisit") or {})
        utm = lv.get("utmParameters") or {}
        paid = yen(o["totalPriceSet"]["shopMoney"]["amount"])
        tax = yen(o["totalTaxSet"]["shopMoney"]["amount"])
        rows.append({
            "order": o["name"],
            "date": datetime.fromisoformat(o["createdAt"].replace("Z", "+00:00")).astimezone(JST).strftime("%Y-%m-%d %H:%M"),
            "code": code,
            "discount_title": title,
            "channel": channel_of(title, code),
            "items": " ＋ ".join(f'{li["title"].strip()}（{li.get("variantTitle") or "-"}）×{li["quantity"]}' for li in o["lineItems"]["nodes"]),
            "paid_incl_tax": paid,
            "paid_excl_tax": paid - tax,
            "discount": yen(o["totalDiscountsSet"]["shopMoney"]["amount"]),
            "shopify_source": lv.get("source") or "",
            "utm": "/".join(x for x in [utm.get("source"), utm.get("medium"), utm.get("campaign")] if x),
            "landing": (lv.get("landingPage") or "").replace("https://citsongolf.com", "") or "/",
            "visits": ((o.get("customerJourneySummary") or {}).get("momentsCount") or {}).get("count"),
        })
    rows.sort(key=lambda r: r["date"], reverse=True)

    issued = []
    for code, d in code_info.items():
        ch = channel_of(d["title"], code)
        if ch in ("コンペ協賛カード", "紹介お礼券"):
            issued.append({"channel": ch, "title": d["title"], "code": code, "used": d.get("asyncUsageCount", 0), "status": d.get("status")})
    issued.sort(key=lambda x: (x["channel"], x["title"]))

    summary = {}
    for r in rows:
        s = summary.setdefault(r["channel"], {"orders": 0, "paid_excl_tax": 0, "discount": 0})
        s["orders"] += 1
        s["paid_excl_tax"] += r["paid_excl_tax"]
        s["discount"] += r["discount"]
    for i in issued:
        s = summary.setdefault(i["channel"], {"orders": 0, "paid_excl_tax": 0, "discount": 0})
        s["issued"] = s.get("issued", 0) + 1
        s["used"] = s.get("used", 0) + (1 if i["used"] else 0)

    out = {
        "generated_at": datetime.now(JST).strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "since": "2026-10-30",
        "rule": "割引コードの種類で流入を判定（コンペ協賛_＝コンペ協賛カード、紹介お礼_＝紹介お礼券）。Shopifyの参照元は券を見て検索・直打ちした来訪がGoogle・directに混ざるため使わない。",
        "summary": summary,
        "orders": rows,
        "issued_codes": issued,
    }
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main(sys.argv[1:])
