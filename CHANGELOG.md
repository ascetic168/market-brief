# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.12] - 2026-12-07

### Added

- US 23×5 extended-hours support (regime live since 2026-12-06 ET): new shared
  module `scripts/us_ext.py` fetches the latest extended-session trade vs the
  regular-session close per symbol (Yahoo `includePrePost=true`), labels the
  session phase (隔夜盤／盤前／常規盤／盤後／維護休息 in Taipei terms), and
  marks points from a finished session `stale` — Yahoo's 5m charts did not
  serve the new overnight points on launch day, so the stale guard is what
  keeps an old price from masquerading as live.
- fetch_tw: `us_overnight` snapshot (QQQ/SPY/SOXX/TSM) for the 13:43 TW
  report — during Taipei daytime the official US overnight session
  (10:00–17:00 Taipei) gives near-live US pricing, incl. the TSM ADR premium
  context; the whole block is omitted when nothing fresh is available.
- fetch_us: `extended` snapshot (^GSPC/^IXIC/^SOX/NVDA/TSM) for the 05:33 US
  report (post-market at run time).
- gen_report_cloud: digests render the extended blocks with a mandatory
  薄流動性 caveat; WATCH_EXTRA instructs the LLM that "close" means the
  16:00 ET regular-session close (liquidity/pricing anchor) and extended-
  hours numbers must never be mixed with it.

### Changed

- SESSION_LABEL for US reports now reads 美東 16:00 常規時段收盤.
- CONTEXT.md gains the 23×5 regime background (Taipei-time session table,
  DST note) and an honesty-clause rule for extended-hours data; AUTOMATION.md
  schedule table and known-limits updated.

## [0.2.11] - 2026-12-07

### Added

- tw-chips now also fetches foreign net futures positions from the TAIFEX
  OpenAPI (`/v1/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate`,
  no key; the `/v1/` prefix is mandatory — bare calls 302 to the portal root)
  as routine topic `tw-futures`: foreign net OI on Taiex futures (TX) and
  mini-Taiex (MTX). This is the data behind the recurring "外資台指期空單"
  open threads that previously had no source and could never be verified.
- Evening verification loop closed: `state_store.auto_resolve_topics()` makes
  the 21:50 run auto-resolve open threads on `tw-t86` / `tw-margin` /
  `tw-futures` whose question predates the evidence (created <= session_date),
  appending a deterministic `resolved` record per thread (same id,
  latest-wins) with tonight's finals plus the previous day's. Before this,
  those threads relied on the next 13:43 LLM revisiting them — which happened
  only occasionally (3 LLM-side resolutions vs 17 chips threads still open,
  incl. 10× tw-t86 / 5× tw-futures / 2× tw-margin, as of the 2026-12-04 data).
- gen_report_cloud WATCH_EXTRA: chips-verifiable open_items must use the
  chips topics with machine-checkable wording; 護盤/官股 items are excluded
  (no automated branch-level source) and must keep the 「分點口徑代理」label.

### Changed

- Holiday handling in tw-chips: when every source reports no data for the
  date (TWSE "沒有符合條件的資料", TAIFEX serving another session), the run
  exits 0 with `reason=not_trading_day` instead of opening a false
  automation-failure issue on TW holidays.
- Partial source failures no longer lose the data that did arrive: records
  are appended and still committed (workflow commit step now `if: always()`)
  while the run exits 1 with `reason=partial:<topics>` so the alert issue
  names the missing source.
- AUTOMATION.md 籌碼補完 section rewritten for the three-source / auto-resolve
  design; CONTEXT.md honesty clause updated accordingly.

## [0.2.10] - 2026-11-20

### Added

- Published the 2026-11-20 intraday crash brief as a special report:
  `reports/special/2026-11-20-intraday-crash/index.html` (TAIEX −5.96%
  intraday, the 5th-largest intraday drop on record, 330+ limit-downs;
  manifest entry added under `market: "special"` so it shows in the 專題
  filter).

### Changed

- One-off, user-directed override of the 0.2.9 policy: intraday snapshots
  remain local-only by default, but this specific brief was manually
  promoted to the Pages site at the owner's explicit request. The
  intraday-brief skill itself stays read-only toward the repo — no pipeline
  files (`data/`, workflows, series memory) were touched.

## [0.2.9] - 2026-11-18

### Added

- Git-ignored `intraday/` directory for local intraday briefs. The
  intraday-brief skill (a ZCode session skill kept outside this repo) saves
  its market-snapshot reports here (e.g. `intraday/2026-11-18_0915.md`)
  instead of the `reports/` tree, so intraday snapshots never reach the
  Pages site, `manifest.json`, or the series memory. The repo stays
  read-only toward the skill: no commits, no pushes, no workflow dispatches
  from intraday runs. (0.2.8 skipped — that number is already referenced in
  AUTOMATION.md for the Pages build watch.)

## [0.2.7] - 2026-11-17

### Added

- Pages build watch: after each report push, `scripts/watch_pages_build.py`
  polls the Pages builds API (up to 6 min) and POSTs a rebuild request if the
  build hangs or flips to `errored` — the exact failure seen on 2026-11-17,
  when a build stuck in "building" for ~2h45m kept the site on the previous
  day's report while the workflow run showed success. If the rebuild window
  also passes without a `built` status the step fails and the existing
  `automation-failure` alert fires (hung Pages builds were previously
  invisible to run-level alerting). Report workflows declare `pages: write`
  for the watch.

### Removed

- GitHub Actions `schedule` backups from all three workflows; cron-job.org's
  `workflow_dispatch` is now the sole trigger. Over 2026-11-11..17 GitHub's
  schedule runs arrived 3.6–14.8 h late: the 11/14 US backup landed on Sunday
  morning Taipei and was skipped by the time guard, leaving the US 11/14
  close without a report (the Sat-morning primary dispatch also never
  fired), and every delayed tw-chips run landed before its 21:45 guard and
  silently did nothing — the chip supplement has recorded nothing since
  0.2.6. cron-job.org fired at exact times daily, so the backup only added
  silent no-ops. The idempotency gates (Taipei time guard + report_exists)
  stay, so manual re-triggers remain harmless; cron-job.org's own failure
  notifications are now the watchdog for missed triggers.

## [0.2.6] - 2026-11-13

### Added

- TW chip supplement (`tw-chips.yml` + `scripts/fetch_chips.py`): a silent
  21:50 Taipei run that fetches TWSE institutional buy/sell totals (BFI82U)
  and margin balances (MI_MARGN) and appends them into the series memory as
  routine facts (`tw-t86` / `tw-margin`, deduped per session date) — no LLM,
  no report page. The next 13:43 TW report reads them via the 系列記憶 digest
  and finally gets a chips section (prior trading day only; the same-day T86
  honesty clause is unchanged). Endpoint quirks documented in-code: BFI82U is
  uppercase under rwd/zh/fund/, MI_MARGN lives under the old exchangeReport/
  path — every other variant 404s to page-not-found. Verified against the
  2026-11-12 finals (合計買超 53.4 億; 融資餘額 5,334.7 億 / -76.8 億; 融券
  210,522 張), duplicate re-runs skip cleanly, and the unpublished-day path
  fails gracefully with an alert issue.

## [0.2.5] - 2026-11-13

### Added

- Series memory: an append-only JSONL state file (`data/state.jsonl`, managed by
  the new `scripts/state_store.py`) that gives every generation run bounded
  multi-day context instead of only today's data+news. The latest record per id
  wins; statuses are `routine` (deterministic facts + each report's one-line
  conclusion as `<market>-brief`, 7-day TTL), `open` (pending investigation
  items, 21-day cap, on expiry marked `expired` and noted in the report's
  watchlist, 3-day grace), `resolved` (conclusion written back rather than
  deleted, 7-day TTL), `expired`. `gen_report_cloud.py` prunes dead threads,
  injects the filtered digest (≤30 entries) as a 【系列記憶】prompt block,
  extends the LLM schema with `open_items` / `resolutions` (resolution ids are
  validated against live open items; bad ids are skipped with a warning), and
  appends routine facts + report brief back after the report is written —
  a state failure never fails the already-written report. The `<market>-brief`
  records also fulfil CONTEXT.md §六's cross-market reference in the cloud
  pipeline (TW 13:43 can cite the previous US night's conclusion) without
  reading report files. Ops/future T86-evening-run CLI: `show|add|resolve|prune`;
  `gen_report_cloud.py --dump-prompt PATH` inspects the full prompt without an
  LLM call. Prune rewrites are hygiene only — prompt injection filters by
  `expires`, and git history is the permanent archive.

## [0.2.4] - 2026-11-12

### Changed

- Primary report triggering moved to an external cron-job.org job calling the
  `workflow_dispatch` API (observed working: the 2026-11-12 05:32 Taipei US
  run). GitHub schedules are demoted to one daily backup per workflow, and the
  +30-minute catch-up crons added in 0.2.1 are removed. The idempotent
  trading-day / report-exists gates keep duplicate triggers harmless.

## [0.2.3] - 2026-11-12

### Fixed

- TW close data is now sourced from TWSE official APIs with Yahoo demoted to
  last-resort fallback: the index close comes from the FMTQIK daily report
  (falling back to the MIS snapshot API), stock closes from MIS (falling back
  to Yahoo); chg/pct are re-derived from the official figures and the
  intraday-series / daily-close tails are patched to match. Motivation: the
  published TW 2026-11-11 report carried Yahoo's stale 13:43 snapshot
  (index 44,029.53 / +2,367.83 vs official 44,257.15 / +1,545.23, TSMC 2,380
  vs 2,395) — Yahoo's ^TWII previous-close also skipped the 11/10 session.
  Verified against the 11/11 finals: index/stocks now resolve to the exact
  official values (index=twse_fmtqik, stocks=twse_mis). TW table caption and
  the meta_line prompt updated to attribute TWSE as the data source.
- The existing TW 2026-11-11 report remains as published (historical files
  are never edited); this fix takes effect from the next run.

### Added

- Site archive pagination: only the latest 30 reports render by default
  (overridable via `?page=N` for ops checks) with a 載入更多 button; search
  and market filters always cover the full archive — the cap is display-only,
  and the result count discloses what is shown.

## [0.2.2] - 2026-11-12

### Added

- Site archive (歷史封存): client-side search box with normalized matching
  over title + summary + date + market label — `11/11`, `1111` and
  `2026-11-11` all match the same date, so users can search the way they
  actually remember. Live result count, helpful empty-state hints, and the
  query stacks on the existing market filter chips. Both `input` and
  `search` events are handled so Escape / the native clear button reset
  the query on all browsers.

### Changed

- Archive rows now show a 2-line summary preview, and both title and
  summary are clamped to 2 lines with ellipsis. The limit is display-only —
  manifest.json keeps the full editorial text and the report page keeps the
  full content — so row heights stay consistent as the archive grows.

## [0.2.1] - 2026-11-10

### Fixed

- Snapshot card layout is now deterministic: the `.cards` flex wrapper is
  inserted by Python, not left to the LLM — the cloud-generated TW 2026-11-10
  report had the three snapshot cards stacked full-width because the model
  omitted the wrapper. The published report was repaired in place (layout
  only; no content changed) and all future reports are guaranteed horizontal.
- Quote table: index rows (`^`-prefixed symbols) no longer show a stray `0`
  in the volume column (Yahoo reports 0 volume for indices); they now show —.

### Added

- Catch-up schedules (+30 min) on both report workflows as resilience against
  GitHub Actions scheduler drops; the idempotent trading-day gate makes
  double triggers harmless.

## [0.2.0] - 2026-11-10

### Added

- Fully cloud-hosted automation on GitHub Actions — no local machine required.
  Two scheduled workflows generate and publish reports: TW Mon–Fri 13:43,
  US Tue–Sat 05:33 Taipei time (deliberately off the hour to avoid the
  documented schedule-peak delays).
- Same-day news research without API keys (`fetch_news.py`): Google News RSS
  backbone, Bing News RSS redundancy, publisher feeds (LTN / CNBC /
  MarketWatch), dedupe + 40h window + keyword relevance ranking, plus one
  dynamic query derived from the day's top movers.
- `CONTEXT.md`: distilled series context (market regime, analyst frameworks,
  TW support-level table, writing discipline) consumed by any generator.
- `gen_report_cloud.py`: the LLM writes only the narrative JSON; Python
  deterministically assembles HTML from the shared template and report
  helpers, so quotes/tables/sparklines are always data-exact.
- Workflow safety rails: Taipei-time close guards, idempotent trading-day
  gating (holidays/weekends skip silently), dry-run and force inputs for
  debugging, and automatic `automation-failure` issues on any failure.
- `smoke.yml` one-shot diagnostic: endpoint probe, model discovery, full
  generation into /tmp without publishing.

### Changed

- LLM provider: GitHub Models was retired by GitHub on 2026-07-30; switched
  to the Zhipu bigmodel coding endpoint (`/api/coding/paas/v4`) with
  `glm-5.3-flash` (thinking disabled — reasoning was consuming the entire
  completion budget). SSE streaming with plain-JSON fallback parsing.
- Local ZCode schedules retired; repo documentation consolidated into
  `AUTOMATION.md`.

## [0.1.1] - 2026-11-10

### Fixed

- `report_helpers.quote_table_html`: emit the trailing volume cell only when
  `extra_col` is given — previously a stray empty `<td>` misaligned rows
  against the 6-column header in no-volume mode. Verified all three call
  modes (no extra column / inline note / volume column) produce matching
  header-row column counts.

## [0.1.0] - 2026-11-10

### Added

- GitHub Pages site: latest US/TW closing briefs with iframe embedding and a
  monthly-grouped archive browser driven by `manifest.json`.
- Archive backfill of four existing reports:
  US 2026-11-06, US 2026-11-09, TW 2026-11-09, and the National Stabilization
  Fund special report 2026-11-09.
- Data pipeline scripts: `fetch_us.py` (Yahoo Finance chart API), `fetch_tw.py`
  (Yahoo + TWSE FMTQIK), shared report helpers (cards / quote table / sparkline),
  and `update_manifest.py` to rebuild the site index.
- Shared report HTML template preserving the established zh-Hant visual style.
- Automation runbooks (`AUTOMATION-US.md`, `AUTOMATION-TW.md`) powering the
  scheduled ZCode runs: US Tue–Sat 05:30 Taipei, TW Mon–Fri 13:40 Taipei.
- Idempotent trading-day guard: a run exits quietly when the latest session
  already has a report (covers weekends and market holidays without a calendar).
