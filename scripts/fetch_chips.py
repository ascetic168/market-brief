# -*- coding: utf-8 -*-
"""TW chip supplement (tw-chips): fetch TWSE institutional + margin + TAIFEX
foreign futures OI daily finals, silently append them into the series memory
(data/state.jsonl) as routine facts, and AUTO-RESOLVE the matching open
threads ([待查] items this evening's data can answer) — no LLM, no report
page. The next 13:43 TW report picks them up via the 【系列記憶】digest, so it
finally has a chips section (prior trading day only — same-day T86 stays
forbidden by the honesty clause).

This closes the evening-verification loop: the 13:43 report writes open
threads like "今晚 T86 數據：檢驗外資是否由賣轉買" (topic tw-t86); before
0.2.11 those waited for the next day's LLM to notice (it never did) and died
at the 21-day deadline. Now the 21:50 run appends a deterministic resolved
record (same thread id, latest-wins) built from tonight's finals plus the
previous day's.

Why 21:50 Taipei: T86 totals publish ~17:00, margin balances ~21:30, TAIFEX
institutional futures positions publish after settlement — one run catches all.

Endpoints (quirks; verified 2026-11-13 / 2026-12-07):
  BFI82U   https://www.twse.com.tw/rwd/zh/fund/BFI82U  (UPPERCASE — lowercase
           bfi82u 404s to page-not-found)
  MI_MARGN https://www.twse.com.tw/exchangeReport/MI_MARGN  (old-style path —
           the rwd/zh/marginTrade path 404s)
  TAIFEX   https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate?queryDate=YYYY-MM-DD
           (official OpenAPI, no key; the /v1/ prefix is mandatory — without
           it every call 302s to the portal root; queryDate is YYYY-MM-DD)
Holiday rule: when EVERY source for the date answers "沒有符合條件的資料"
(TWSE) or an empty list (TAIFEX), the date is a non-trading day — exit 0 with
ok=false reason=not_trading_day (silent; never a false alert). Partial source
failures on a trading day append what arrived and exit 1 (the yml commit step
runs `if: always()`, so the appended records survive and the failure issue
names the missing source).

Usage:
    python scripts/fetch_chips.py [--date YYYYMMDD]   # default: today, Taipei

Verdict (single-line JSON, same convention as the other fetchers):
    ok=true   appended: [topics], resolved: [open thread ids], skipped: [...]
    ok=false  reason=not_trading_day            → holiday, silent (exit 0)
    ok=false  reason=partial:<missing topics>   → appended what arrived, exit 1
    ok=false  reason=<fetch/parse/stale>        → total failure (exit 1)
"""
import argparse
import json
import os
import ssl
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from state_store import (append_records, auto_resolve_topics, latest_map,  # noqa: E402
                         load_records, make_record)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_PATH = os.environ.get("MARKET_BRIEF_STATE") or os.path.join(ROOT, "data", "state.jsonl")

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
# Same TWSE quirks as fetch_tw.py: browser-ish referer + cookie jar + unverified SSL.
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
H = dict(UA, Accept="application/json,*/*;q=0.8", Referer="https://www.twse.com.tw/zh/")
_OPENER = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(),
    urllib.request.HTTPSHandler(context=CTX))

URL_T86 = "https://www.twse.com.tw/rwd/zh/fund/BFI82U?dayDate=%s&type=day&response=json"
URL_MGN = "https://www.twse.com.tw/exchangeReport/MI_MARGN?response=json&date=%s&selectType=ALL"
URL_OI = ("https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate"
          "?queryDate=%s")  # YYYY-MM-DD

TOPICS = ("tw-t86", "tw-margin", "tw-futures")
TOPIC_LABEL = {"tw-t86": "三大法人(T86)", "tw-margin": "資券", "tw-futures": "外資台指期部位"}
CONTRACT_TX, CONTRACT_MTX = "臺股期貨", "小型臺指期貨"


class _NoData(Exception):
    """Source reachable but no data for this date (holiday / not yet published)."""


def _tpe_date(ts=None):
    return time.strftime("%Y-%m-%d", time.gmtime((ts or time.time()) + 8 * 3600))


def get_json(url, tries=3):
    """First requests may bootstrap an empty session and land on an HTML page
    (page-not-found or a gate) — retry with the warmed-up cookie jar."""
    last_err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=H)
            with _OPENER.open(req, timeout=30) as r:
                final_url, raw = r.geturl(), r.read()
            if raw.lstrip()[:1] in (b"{", b"["):
                return json.loads(raw.decode("utf-8", "ignore"))
            last_err = RuntimeError("non-json response (final url %s)" % final_url)
        except Exception as e:  # noqa: BLE001
            last_err = e
        time.sleep(3)
    raise last_err


def _num(s):
    return int(str(s).replace(",", "").strip())


def _diff(v):
    """買賣差額 in 億元, media phrasing (買超/賣超)."""
    y = v / 1e8
    if abs(y) < 0.05:
        return "買賣持平"
    return "買超 {:,.1f} 億".format(y) if y > 0 else "賣超 {:,.1f} 億".format(-y)


def _twse_nodata(d):
    """TWSE holiday/absent-date reply carries a non-OK stat string."""
    stat = d.get("stat")
    if stat == "OK":
        return None
    if stat and "沒有符合" in stat:
        return _NoData("TWSE: %s" % stat)
    raise RuntimeError("stat=%s" % stat)


def parse_t86(d, date_req):
    nd = _twse_nodata(d)
    if nd:
        raise nd
    if d.get("date") != date_req:
        raise RuntimeError("BFI82U stale: api date %s != requested %s" % (d.get("date"), date_req))
    fdi = inv = own = total = None
    for row in d.get("data") or []:
        name, diff = row[0], _num(row[3])
        if name.startswith("外資及陸資") or name == "外資自營商":
            fdi = (fdi or 0) + diff
        elif name.startswith("自營商"):
            own = (own or 0) + diff
        elif name == "投信":
            inv = diff
        elif name == "合計":
            total = diff
    if total is None or inv is None or fdi is None or own is None:
        raise RuntimeError("BFI82U missing expected rows (外資/投信/自營商/合計)")
    return "三大法人合計%s；外資%s、投信%s、自營商%s" % (_diff(total), _diff(fdi), _diff(inv), _diff(own))


def parse_mgn(d, date_req):
    nd = _twse_nodata(d)
    if nd:
        raise nd
    if d.get("date") != date_req:
        raise RuntimeError("MI_MARGN stale: api date %s != requested %s" % (d.get("date"), date_req))
    tbl = next((t for t in d.get("tables") or [] if "信用交易統計" in (t.get("title") or "")), None)
    if tbl is None:
        raise RuntimeError("MI_MARGN: no 信用交易統計 table")
    rows = {r[0]: r for r in tbl.get("data") or []}
    fin, shr = rows.get("融資金額(仟元)"), rows.get("融券(交易單位)")
    if fin is None or shr is None:
        raise RuntimeError("MI_MARGN missing 融資金額/融券 rows")
    # 仟元 → 億元 (÷1e5); balances: [前日餘額, 今日餘額]
    fin_bal, fin_chg = _num(fin[5]) / 1e5, (_num(fin[5]) - _num(fin[4])) / 1e5
    shr_bal, shr_chg = _num(shr[5]), _num(shr[5]) - _num(shr[4])
    return "融資餘額 {:,.1f} 億（{:+,.1f} 億）；融券 {:,} 張（{:+,} 張）".format(
        fin_bal, fin_chg, shr_bal, shr_chg)


def parse_oi(rows, date_req):
    """Foreign net open interest on Taiex futures (TX) + mini (MTX), in lots."""
    if not isinstance(rows, list) or not rows:
        raise _NoData("TAIFEX: empty list")
    got = next((r.get("Date") for r in rows if r.get("Date")), "?")
    if got != date_req:
        # TAIFEX serves the latest available session instead of an error when
        # the requested date has no data (holiday / not yet published).
        raise _NoData("TAIFEX: no data for %s (serving %s)" % (date_req, got))

    def net(contract):
        row = next((r for r in rows if r.get("ContractCode") == contract
                    and r.get("Item") == "外資及陸資"), None)
        if row is None:
            raise RuntimeError("TAIFEX rows missing %s 外資及陸資" % contract)
        return _num(row["OpenInterest(Net)"])

    return "台指期(TX)外資淨部位 {:+,} 口；小台(MTX) {:+,} 口".format(net(CONTRACT_TX), net(CONTRACT_MTX))


def _fetch_source(fn):
    try:
        return ("ok", fn())
    except _NoData as e:
        return ("nodata", str(e))
    except Exception as e:  # noqa: BLE001
        return ("error", "%s: %s" % (type(e).__name__, str(e)[:150]))


def _prev_routine(latest, topic, date_req):
    """Previous routine record of this topic (compact session_date compare)."""
    cands = [r for r in latest.values()
             if r.get("status") == "routine" and r.get("topic") == topic
             and r.get("session_date") and r["session_date"] < date_req]
    return max(cands, key=lambda r: r["session_date"], default=None)


def _resolve_text(topic, cur_text, prev_rec, date_dash):
    label = TOPIC_LABEL.get(topic, topic)
    parts = ["結論（21:50 籌碼 run 自動結案，%s %s）：%s。" % (label, date_dash, cur_text)]
    if prev_rec:
        prev_d = prev_rec.get("session_date", "")
        prev_dash = "%s-%s-%s" % (prev_d[:4], prev_d[4:6], prev_d[6:]) if len(prev_d) == 8 else prev_d
        parts.append("前一日（%s）：%s。" % (prev_dash, prev_rec.get("text", "")))
    parts.append("解讀由次一交易日報告完成。")
    return "".join(parts)[:400]


def main():
    ap = argparse.ArgumentParser(description="fetch TWSE T86 + margin + TAIFEX OI finals into series memory")
    ap.add_argument("--date", default=None, help="YYYYMMDD; default today Taipei (backfill/debug)")
    a = ap.parse_args()

    today = _tpe_date()
    date_req = a.date or today.replace("-", "")
    if a.date and a.date > today.replace("-", ""):
        print(json.dumps({"ok": False, "error": "future date %s" % a.date}))
        sys.exit(1)
    date_dash = "%s-%s-%s" % (date_req[:4], date_req[4:6], date_req[6:])

    latest = latest_map(load_records(STATE_PATH))
    # Dedup keys off the session_date field (id prefixes are creation-day based,
    # so a backfilled older date must still block a second ingest of that date).
    have = {r["topic"] for r in latest.values()
            if r["topic"] in TOPICS and r.get("session_date") == date_req}
    want = [t for t in TOPICS if t not in have]

    sources = {}
    if "tw-t86" in want:
        sources["tw-t86"] = _fetch_source(lambda: parse_t86(get_json(URL_T86 % date_req), date_req))
    if "tw-margin" in want:
        sources["tw-margin"] = _fetch_source(lambda: parse_mgn(get_json(URL_MGN % date_req), date_req))
    if "tw-futures" in want:
        sources["tw-futures"] = _fetch_source(lambda: parse_oi(get_json(URL_OI % date_dash), date_req))

    # Holiday / late-publish: every attempted source says "no data for date".
    if sources and all(st == "nodata" for st, _ in sources.values()):
        print(json.dumps({"ok": False, "session_date": date_req,
                          "reason": "not_trading_day (all sources report no data)"},
                         ensure_ascii=False))
        sys.exit(0)

    texts = {t: txt for t, (st, txt) in sources.items() if st == "ok"}
    failed = {t: msg for t, (st, msg) in sources.items() if st != "ok"}

    existing_ids = tuple(latest_map(load_records(STATE_PATH)).keys())
    appended, resolved_all, new_ids = [], {}, ()
    for topic, text in texts.items():
        prev = _prev_routine(latest_map(load_records(STATE_PATH)), topic, date_req)
        resolved_all[topic] = auto_resolve_topics(STATE_PATH, topic,
                                                  _resolve_text(topic, text, prev, date_dash),
                                                  data_date=date_dash)
        rec = make_record("routine", topic, text, today=today, existing_ids=existing_ids + new_ids)
        rec["session_date"] = date_req  # ingest dedup key (survives backfills)
        n = append_records(STATE_PATH, [rec])
        new_ids += (rec["id"],)
        if n:
            appended.append(topic)

    verdict = {"ok": not failed, "session_date": date_req,
               "appended": appended, "resolved": {k: v for k, v in resolved_all.items() if v},
               "skipped": sorted(have), "duplicate": not appended and not failed}
    if failed:
        if not texts:
            verdict["reason"] = "all sources failed: %s" % "; ".join(
                "%s=%s" % (t, m.split(":", 1)[-1][:80]) for t, m in sorted(failed.items()))
        else:
            verdict["reason"] = "partial: %s" % ",".join(sorted(failed))
        verdict["failed"] = failed
    verdict.update(texts)
    print(json.dumps(verdict, ensure_ascii=False))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
