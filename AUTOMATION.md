# 自動化架構（AUTOMATION）

> 本 repo 的報告由 **GitHub Actions 雲端管線**全自動產出，不依賴任何本地機器。
> 本文件描述架構、排程、秘鑰與維運要點。

## 排程與觸發

| Workflow | cron-job.org 觸發（台北時間） | 涵蓋 |
|---|---|---|
| [tw-report.yml](.github/workflows/tw-report.yml) | 週一至週五 13:43 | 台股 13:30 收盤＋13:33 定盤後＋美股夜盤近即時（23×5 隔夜盤，薄流動性） |
| [us-report.yml](.github/workflows/us-report.yml) | 週二至週六 05:33 | 美股常規時段收盤（冬令台北 05:00／夏令 04:00 之後）＋盤後快照 |
| [tw-chips.yml](.github/workflows/tw-chips.yml) | 週一至週五 21:50 | 台股籌碼（三大法人＋資券＋外資期貨部位）靜默寫入系列記憶並自動結案 |

- **唯一觸發**：外部 cron-job.org → `workflow_dispatch` API。GitHub Actions
  `schedule` 備用已於 0.2.7 全數移除——2026-11-11..17 實測延遲 3.6~14.8 小時、
  11/14 的美股備用甚至整次 drop（落到週日清晨才跑，被時間守衛擋下，當日美股
  報告漏產），延遲的 chips run 也全數落到隔日清晨被守衛攔掉；cron-job.org 則
  每日準點到秒。冪等閘門〔時間守衛＋report_exists〕保留，重複／手動觸發無害。
  （11/14 那次漏產其實是外部觸發也缺席＋備用延遲的雙重失守——改為單一觸發
  來源是接受取捨後的決定，靠 cron-job.org 自己的失敗通知兜底。）
- **cron-job.org 成為單點**：job 停用／帳號異常時無任何備用，其 dashboard 的
  失敗通知必須保持開啟。
- 兩支 workflow 皆支援 `workflow_dispatch` 手動觸發，附：

- **dry_run**：只抓資料＋新聞、不呼叫 LLM、不 push（驗證 runner 連線用）
- **force**：繞過台北時間守衛（除錯用；正式排程不需要）

## 每日流程（兩支 workflow 相同）

1. **台北時間守衛**：台股需 ≥13:35、美股需 ≥05:10（台北），否則跳過
2. **抓報價** `scripts/fetch_us.py`（Yahoo Finance，stdlib）／`fetch_tw.py`
   （官方優先：指數定案＝證交所 FMTQIK 日統計 → MIS 快照 → Yahoo；個股收盤＝
   MIS → Yahoo；走勢／日線＝Yahoo。13:43 的 Yahoo `^TWII` 快照曾出現過時值
   （2026-11-11：44,029.53 vs 官方 44,257.15），故台股一律以官方來源 overlay
   並重推漲跌幅、修行走勢端點；任一官方來源失敗自動落到下一層）
   ＋`scripts/us_ext.py` 美股延長時段快照（23×5）：`includePrePost=true` 的
   最後一筆延長時段成交 vs 常規收盤，附時段標籤與 `stale` 新鮮度判定——美股
   報告（05:33）取盤後、台股報告（13:43）取隔夜盤；資料源未供應當前時段點位
   時一律標 stale 並在生成端整區省略，絕不把上一時段價格當「近即時」呈现
   → 單行 JSON verdict：`ok=false`（來源異常）或 `report_exists=true`（假日／重跑，靜默結束）才繼續
3. **抓新聞** `scripts/fetch_news.py` — 免金鑰三層來源：
   Google News RSS（骨幹）→ Bing News RSS（異源備援）→ 媒體 RSS（LTN／CNBC／MarketWatch）
   去重、限 40 小時內、關鍵詞相關度排序，另依當日最大 movers 動態加一組查詢
4. **生成** `scripts/gen_report_cloud.py` — LLM（GLM，OpenAI-compatible 端點）只寫敘事 JSON
   （含 `open_items` 新追蹤項與 `resolutions` 對既有待查項的結論），Python 用
   `templates/report_base.html` ＋ `report_helpers.py` 確定性組裝 HTML
   （卡片／表格／走勢圖完全由數據決定，LLM 不碰數字）。生成前對系列記憶
   `data/state.jsonl` 做過期掃描並注入【系列記憶】摘要；生成後 Python 追加當日
   常規事實與收盤快報結論（`<market>-brief`），LLM 的 open／resolved 亦入帳
   （state 失敗只記 warning，不影響已寫出的報告）
5. **更新索引** `scripts/update_manifest.py` → commit（`docs(tw|us): add ... report <date>`）→ push
6. **部署守衛（0.2.8）** `scripts/watch_pages_build.py`：輪詢 Pages build（最長 6 分鐘），
   未完成或出現 `errored` 時自動 POST 重建請求再等 5 分鐘；仍未完成則步驟失敗、交由
   下一項告警。11-17 事故（build 卡 `building` 近 3 小時、網站停在前日版本而 run 顯示
   success）的對症修復——卡住的 Pages build 不會被 run 內的失敗告警看到。
7. **失敗告警**：任何步驟失敗自動開／留言 `automation-failure` 標籤的 Issue（GitHub 寄信通知）

## 系列脈絡

`CONTEXT.md` 是所有生成者的知識基底：市場位階、名家框架、台股階段防線、
寫作紀律（誠實條款：13:43 的台股報告禁止填入當日三大法人數據等）。重大事件後應人工更新此檔。

`data/state.jsonl` 則是自動維護的「系列記憶」（0.2.5 起；append-only JSONL，同 id 以最新
記錄為準），讓每次生成讀得到前幾日的脈絡——不只前一天。狀態與壽命：`routine`（Python
寫入的常規事實＋收盤快報結論，7 天）、`open`（待查，上限 21 天，逾期標 `expired` 並在
觀察清單註記追蹤逾時結案）、`resolved`（結論寫回而非刪除，7 天）、`expired`（3 天 grace
後清除）。prompt 注入按 `expires` 過濾並封頂 30 筆，正確性不依賴 prune 是否執行；實體
清除後歷史仍在 git。維運與未來 T86 晚間 run 用 CLI：
`python scripts/state_store.py show|add|resolve|prune`（`--file` 指定他檔供測試）；
`gen_report_cloud.py --dump-prompt PATH` 可不呼 LLM 檢視完整 prompt。

## 籌碼補完（tw-chips）

21:50（台北）的靜默 run：`fetch_chips.py` 抓三個定案來源並寫入 `data/state.jsonl`
（`routine` 記錄，附 `session_date` 防重）——**不產報告頁、不呼 LLM**：

| topic | 來源 | 內容 |
|---|---|---|
| `tw-t86` | 證交所 BFI82U | 三大法人買賣超（外資／投信／自營商／合計） |
| `tw-margin` | 證交所 MI_MARGN | 融資融券餘額與增減 |
| `tw-futures` | 台期所 OpenAPI | 外資台指期（TX）與小台（MTX）淨部位口數 |

0.2.11 起，21:50 run 會**自動結案**迴路：13:43 報告寫下的檢驗型 [待查]（topic
`tw-t86`／`tw-margin`／`tw-futures`）由 `state_store.auto_resolve_topics()` 以當晚定案
數據直接 append `resolved`（同 id latest-wins，結案文含當日值＋前一日值）——過去這類
執行緒仰賴隔日 LLM「自願回頭」結案，實證從未發生、全數 21 天逾期。生成端 prompt（
WATCH_EXTRA）已要求檢驗型 open_items 使用上述 topic 並寫成可機驗條件。

失敗語意（0.2.11）：全來源對該日回「無資料」＝非交易日 → `ok=false
reason=not_trading_day` **exit 0**（假日靜默，不再誤開 Issue）；部分來源失敗 → 已到手的
記錄照常 append 並 commit（yml 的 commit 步驟 `if: always()`）、`reason=partial:…`
exit 1 開 Issue（issue 文會指名缺的來源）；全部失敗 → 同樣 exit 1。同日重跑自動跳過
（`duplicate: true`）；補抓舊日用 `--date YYYYMMDD`。

端點陷阱（改動前先讀 fetch_chips.py 頂部註記）：BFI82U 大寫走 rwd/、MI_MARGN 走舊式
exchangeReport/，其餘變體皆 404；台期所 OpenAPI **必須帶 `/v1/` 前綴**（無前綴一律 302
回首頁），`queryDate` 為 `YYYY-MM-DD`，查無該日時回傳最新一日資料（腳本以此判假日）。
歷史註記：外部 21:50 觸發於 2026-11-17 才補上（先前誤設 13:43 被時間守衛攔下、GitHub
備用又全數延遲被擋——0.2.6 上線後籌碼記憶實際上從未成功寫入過，`tw-t86` 皆為 open 佔位
項）；證交所「個股券商分點」免驗證碼 JSON 端點（BFTSI）已於 2026 下線，官股分點指紋暫無
官方自動來源。

## 秘鑰與設定

| 項目 | 說明 |
|---|---|
| Secret `LLM_API_TOKEN` | 智譜 bigmodel.cn **coding plan** API key（`/api/coding/paas/v4` 端點專用） |
| Repo variable `LLM_MODEL`（可選） | 覆寫模型，預設 `glm-5.3-flash`（`thinking: disabled`，否則思考吃光輸出預算） |
| `GITHUB_TOKEN` | workflow 內建，contents:write ＋ issues:write，負責 commit/push/開 Issue |

**PAT 續期**：coding plan 的 API key 若到期／輪換，更新 secret 即可：
`gh secret set LLM_API_TOKEN -R ascetic168/market-brief`
（建議先用 `Get-Clipboard | gh secret set ... --stdin` 避免互動貼上截斷。）

## 除錯工具

- [smoke.yml](.github/workflows/smoke.yml)（手動觸發）：端點探測＋模型發現＋完整生成到 /tmp（不 push）
- workflow 失敗時先看該 run 的 log；生成步驟的錯誤訊息含 API 回應前 300 字預覽
- 本地重現生成：`LLM_API_TOKEN=... python scripts/gen_report_cloud.py us data/us_YYYYMMDD.json data/news_us_YYYYMMDD.json --out-dir /tmp/x`

## 已知限制

- cron-job.org 為唯一觸發（0.2.7）：它缺席時無備用，僅能靠其 dashboard 失敗通知；
  報告時間以 commit 為準
- GitHub Pages build 偶發卡死在 `building`（2026-11-17 實例）：push 後的 watch 步驟
  會輪詢並自動請求重建，重建窗口內仍未完成才開 Issue 告警
- Yahoo 對資料中心 IP 偶發限流：fetch 腳本已內建重試；連續失敗會開 Issue 告警
- Google News RSS 偶發對 runner IP 拒答：有 Bing＋媒體 RSS 兩層備援，全失敗時報告以純數據模式產出
- 美股 23×5 隔夜盤（台北日間 10:00–17:00）的 5m 點位在 Yahoo chart 的供應狀況尚未長期驗證
  （2026-12-07 上線首日觀察：週日晚間的隔夜點位未出現在 1d/5d 圖）；`us_ext.py` 以 `stale`
  標記防呆，未供應時「夜盤」區塊自動省略、報告退回僅引用前夜常規收盤，不會誤標舊價
- 證交所「個股券商分點」免驗證碼 JSON 端點（BFTSI）已下線（個股法人明細 T44 亦同）：官股行庫
  護盤指紋暫無官方自動來源，相關敘事僅能引用媒體並標明「分點口徑代理」。FinMind 的分點
  資料集為付費 Sponsor 級——2026-12-07 評估後**決定擱置**，不引入付費依賴；未來官方重開
  免費端點或改變主意再接
