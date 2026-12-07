# -*- coding: utf-8 -*-
"""US extended-hours snapshot (23x5 regime, live since 2026-12-06 ET): the
latest extended-session trade vs the regular-session close, plus a session
phase label. Shared by fetch_us.py (post-market view at 05:33 Taipei) and
fetch_tw.py (overnight-session view at 13:43 Taipei).

Yahoo v8 chart with includePrePost=true adds pre/post/overnight points to the
5m series while the regular-session meta fields stay regular-session only —
so `last` (tail of the extended series) minus `reg_close`
(meta.regularMarketPrice) isolates the extended-hours move. At 05:33 Taipei
(= 16:33 ET winter) that is the post-market; at 13:43 Taipei (= 00:43 ET
winter) that is the official overnight session (21:00-04:00 ET).

Extended sessions are thin: every consumer must present these numbers as a
contextual signal with a liquidity caveat, never as "the close".

Stdlib only. All fetchers degrade gracefully: per-symbol errors return
{"error": ...} records instead of raising.
"""
import json
import time
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120"}

SYMBOL_NAMES = {
    "^GSPC": "S&P 500",
    "^IXIC": "那斯達克指數",
    "^SOX": "費城半導體",
    "NVDA": "Nvidia",
    "TSM": "台積電ADR",
    "QQQ": "納指100 ETF(QQQ)",
    "SPY": "S&P500 ETF(SPY)",
    "SOXX": "費半ETF(SOXX)",
}

# ET minute-of-day phases under the 23x5 regime (daily maintenance 20:00-21:00).
_PHASES = (
    (240, 570, "盤前"),
    (570, 960, "常規盤"),
    (960, 1200, "盤後"),
    (1200, 1260, "維護休息"),
    (1260, 1441, "隔夜盤"),  # 21:00-24:00
    (0, 240, "隔夜盤"),      # 00:00-04:00
)


def phase_label(min_of_day):
    for lo, hi, name in _PHASES:
        if lo <= min_of_day < hi:
            return name
    return "盤外"


def fresh_cutoff_epoch(now_epoch, gmtoff):
    """Epoch of the start of the session currently in progress (ET): overnight
    + premarket belong to the session that began the previous evening 21:00;
    regular + post to today's 09:30; the post-20:00 evening to tonight's
    21:00 overnight. Points older than this belong to a finished session."""
    et = time.gmtime(now_epoch + gmtoff)
    m = et.tm_hour * 60 + et.tm_min
    if m < 570:      # 00:00-09:30: overnight (21:00-) + premarket (04:00-)
        delta = (1440 - 1260) + m
    elif m < 1200:   # 09:30-20:00: regular + post
        delta = m - 570
    else:            # 20:00-24:00: maintenance, then tonight's overnight
        delta = m - 1260
    return now_epoch - delta * 60


def fetch_snapshot(sym, tries=2):
    """Latest extended-session trade vs regular close for one symbol."""
    last_err = None
    for attempt in range(1, tries + 1):
        try:
            url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s"
                   "?interval=5m&range=1d&includePrePost=true" % sym)
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                res = ((json.load(r))["chart"]["result"] or [{}])[0]
            m = res.get("meta") or {}
            reg = m.get("regularMarketPrice")
            ts = res.get("timestamp") or []
            closes = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
            last = t_last = None
            for t, c in reversed(list(zip(ts, closes))):
                if c is not None:
                    last, t_last = c, t
                    break
            if reg is None or last is None or t_last is None:
                raise RuntimeError("no extended points")
            gmtoff = m.get("gmtoffset", -5 * 3600)
            et = time.gmtime(t_last + gmtoff)
            minutes = et.tm_hour * 60 + et.tm_min
            pct = (last - reg) / reg * 100 if reg else None
            # Data sources may lag the new overnight sessions (Yahoo 5m charts
            # had no overnight points at launch, 2026-12-07) — a point from a
            # finished session is marked stale so downstream drops it instead
            # of presenting an old price as "live".
            fresh = t_last >= fresh_cutoff_epoch(time.time(), gmtoff)
            return {
                "name": SYMBOL_NAMES.get(sym, sym),
                "phase": phase_label(minutes),
                "last": round(last, 2),
                "reg_close": round(reg, 2),
                "pct_vs_close": round(pct, 2) if pct is not None else None,
                "time_et": time.strftime("%m-%d %H:%M", et),
                "stale": not fresh,
            }
        except Exception as e:  # noqa: BLE001
            last_err = e
            if attempt < tries:
                time.sleep(2.0)
    return {"name": SYMBOL_NAMES.get(sym, sym), "error": str(last_err)[:200]}


def fetch_snapshots(symbols, sleep=0.8):
    out = {}
    for i, sym in enumerate(symbols):
        out[sym] = fetch_snapshot(sym)
        if i < len(symbols) - 1:
            time.sleep(sleep)
    return out
