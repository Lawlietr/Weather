# WORKFLOW：更新與部署工作流（Runbook）

> **讀者**：接手本專案的 agent 或人工操作者。
> **定位**：「怎麼做」的逐步流程。專案規範（檔案格式、CWA API 結構、設計原則）在
> `AGENTS.md`，本文件不重複，只引用。
> 最後更新：2026-11-07（部署面重組：只推 Cloudflare Pages、**刪除 `.github/workflows/build.yml`（Actions 完全不使用）**、**GitHub Pages 鏡像已徹底移除（不再推、`gh-pages` 分支已從三邊刪除、Pages 站已關）**；§6／§7 同步修正。暫存檔與 `/tmp` 殘留規則 → `LOCAL_CRON.md` §5.1、本檔 §8 第 8 條。詳細變更史見 git history）
> 
> **環境現況（2026-11-07）**：公開網站**只由 Cloudflare Pages 提供**（三個自訂域名）。GitHub Pages 鏡像已移除（`gh-pages` 分支已從 origin/github 刪除、Pages 站已關，→ `LOCAL_CRON.md` §四）、**GitHub Actions 完全不使用**（`.github/workflows/build.yml` 已刪除；Actions 分頁不應再有新 run）。
> 金鑰（`CWA_API_KEY`、`CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID`）一律放**各機自己的** `~/.zshrc.secrets`（部署機的手動與 cron 共用同一來源；開發機另有自己那份）。
> 三個 git remote（Forgejo／GitHub／Codeberg）的代碼與 markdown 仍同步推 `main`（→ §0.1），但那只是版本控制，**不產生網站**。

---

## 0. 環境設定（接手時先跑一次）

1. 確認金鑰在環境變數中：
   ```bash
   python3 -c "import os; [print(k, 'OK' if os.getenv(k) else 'MISSING') for k in ('CWA_API_KEY','CLOUDFLARE_API_TOKEN','CLOUDFLARE_ACCOUNT_ID')]"
   ```
   若 MISSING：請使用者寫入 `~/.zshrc.secrets`（`export ...="..."`）或專案 `.env`（需在 `cwa.py` 加載入邏輯）。
   **金鑰一律放 `~/.zshrc.secrets`（600），手動與 cron 共用同一來源，絕不 commit。**
   已沒有 CI／Actions 路徑（2026-11-07 起 `.github/workflows/` 為空），不需要 GitHub Secrets。
2. Python 3.12 即可（2026-10-23 實測更正：舊寫「≥ 3.14」不正確，兩台機皆 3.12.3、每 2 小時 cron build 正常）；`build/build.sh` 會自動建 repo 內 `.venv` 並安裝唯一相依 `markdown`。
3. 試跑一次確認 pipeline 通：
   ```bash
   ./build/build.sh
   # 預期輸出：build 完成：N 個事件（active X / ended Y）｜CWA live｜…｜map.geo.json：N 筆生效告警
   ```

## 0.1 兩台機器分工（2026-10-23 定案）

| 角色 | IP | 用途 |
|---|---|---|
| **開發機** | `192.168.100.15` | 功能開發（`DEV` 分支）、部署測試站 `wea-testing`、Playwright 驗證 |
| **部署機** | `192.168.100.14`（hostname `hermes`、Ubuntu LXC；另有 `192.168.1.14`） | 本地 cron 每 2 小時 build＋部署生產三站；只做災情/颱風 markdown 與 ops，**不做功能開發** |

守則（理由詳 AGENTS.md「兩台機器分工」六條鐵則；兩台機器的**環境細節、工具缺口與探測指令** → `design/dev-machine.md`）：

```bash
# 開發機：開發前先把 main 的修正同步進 DEV（不是事後才同步）
git fetch --all --prune && git checkout DEV && git merge origin/main

# 開發機：功能完成、驗證過、經使用者同意後 merge 回 main 並推三邊
git checkout main && git merge DEV && git push origin main && git push github main && git push codeberg main

# 部署機（.14）：merge 後必須 pull，否則 cron 繼續部署舊 main
cd /root/opencode-stuffs/Weather && git checkout main && git pull --ff-only origin main
```

- ⚠ `build/deploy-cron.sh` 與 `build/deploy.sh` **不做 `git pull`/`fetch`/`checkout`** → 只部署**腳本所在機器**的工作區 HEAD；**「已 push 到 remote」≠「已上線」**，部署機的 HEAD 才是生產內容。
- ⚠ 判斷 `DEV` 狀態要看 `origin/DEV`（`git ls-remote`／`git fetch` 後），該機的分支指標可能過時。
- ⚠ 不要在部署機 `git checkout DEV`（會把落後 main 的內容自動推上生產）；需暫時停 cron：`bash build/cron-disable.sh`，測完 `bash build/cron-enable.sh`。
- ⚠ **開發機也不能有部署 cron**（鐵則 6）。2026-11-07 復查：開發機存在生效的 `0 */2 * * * … # weather-deploy-cron`（因其腳本找不到 node，當日十期 rc=127、從未真的部署），已 `bash build/cron-disable.sh` 關掉。接手時現查 `ssh 192.168.100.15 'crontab -l | grep weather-deploy-cron'`（應無輸出）——不得引用文件裡的舊快照。

## 1. 例行更新流程（每次都要做）

```
① 更新 markdown 內容（災情/颱風檔案，規則見 AGENTS.md「檔案撰寫規則」）
   ・災情新聞候選：build 會自動抓 RSS 產出 `build/rss_candidates.json`（關鍵詞 flag 在前、時間倒序）；
     審查候選 → 挑中者以 `- [標題](URL) — 媒體名` 寫入事件檔「XX災情新聞來源」章節（勿自動推入，人工把關）
② ./build/build.sh（順帶：自動抓 cbph 災防告警產出 `build/map.geo.json`＋抓/補離線瓦片→產出 `/map/` 頁；瓦片有 `build/_tile_cache/` 持久化快取，命中不重抓，見 design/map.md）
③ 驗證（見 §3 檢查清單）
④ git add / commit（訊息用繁體中文，簡述本次更新）
⑤ git push origin main（內部 Forgejo）
⑥ 將 public/ 產物推到公開託管：只推 Cloudflare Pages（正常情況交給 cron，手動則 `./build/deploy.sh`）；
   GitHub Pages 鏡像已停用（不再推 `gh-pages`）→ §6、`LOCAL_CRON.md` §四
```

- 更新時間戳：檔案內時間戳與 `最後修改：` 欄位一律用**系統當前時間**，先 `date` 確認。
- 新進展**附加在檔尾**，不覆寫既有內容（AGENTS.md 規則）。
- CWA 資料不需人工維護——build 時自動抓取；快取在 `build/cwa_cache.json`（已 gitignore）。

## 2. 新事件流程

### 2.1 新增事件檔案
- 檔名與目錄規則見 AGENTS.md「目錄與檔名」：
  - 颱風：`颱風/{YYYY}/{MM}/{MMDD}_{NN}_{中文名}_{國際命名}.md`
  - 非颱風：`災情/{YYYY}/{MM}/{MMDD}_{事件類型}_{事件名稱}.md`
- 開頭加 YAML front matter（build 直接讀取）：
  ```yaml
  ---
  status: active        # active | ended
  event: 2026 第 N 號颱風 中文名
  severity: 🔴重大      # 🔴重大 | 🟡警戒 | 🟢一般（歷史分級；事件結束後不降級）
  counties: [南投, 屏東, ...]
  summary: 一兩句摘要
  sources: [新聞來源與日期]
  ---
  ```

### 2.2 事件狀態生命周期
- 事件發生 → 建檔，`status: active`。
- 首頁 Hero 區自動取 active 中「最後修改」最新者（`build/site.py` 邏輯，勿手動改首頁 HTML）。Hero 為**中性入口卡**（無 severity 色系/徽章）——「現在危不危險」由頂部「目前風險狀態列」回答。
- **目前風險狀態列**（red/yellow/green/**neutral**/unknown）：由 `build/cwa.py: current_risk_level()` 自動推導（生效中熱帶氣旋、未解除海上颱風警報、未解除災害天氣特報；已解除/END 不計入風險，雨量觀測值不計）。不需人工維護、不受事件 `status`/`severity` 影響——事件 ended 後若 CWA 仍有警報/特報，風險列仍會顯示 red。無生效中項目時：**neutral**（淺色中性狀態列）＝有已解除且未超過 48h（`LIFTED_TTL_HOURS`）的警報/特報，顯示「目前無生效中警報/特報（最近：…已解除）；無異常天氣活動，常態監視中。」（i18n key `risk_neutral`）；連解除紀錄都無 → **green**（`risk_none`）。
- 事件結束後 → 把該檔 front matter 改為 `status: ended`，重 build；事件自動降級到 archive。`severity` 保留歷史分級不降級（徽章只顯示在事件詳情頁與封存清單）。
- **復活／reopen（ended → active，同一系統）**：若 CWA 仍追蹤同一氣旋（沿用同一 `CwaTdNo`／JTMA 編號，如 2026/9/1 沙德爾減弱後再增強），**不建新檔、不改編號**：同一檔案 front matter 改回 `status: active`、`period` 原地延長、`最後修改` 原地更新，並在檔尾**附加**「復活與返回動態（M/D）」章節記錄新動態；`severity` 不降級。是否復活以 CWA API（W-C0034-005 仍回傳該 `CwaTdNo` 的 analysis）為準，非新聞措辭。

### 2.3 零星災情（2026/9/15 定案：A/B 並用）

判斷標準＝對應事件 `status`：**active → A**（併入該事件檔含縣名章節的四欄表、原地更新「最後修改」行）；**ended 或無對應事件 → B**（建最小事件檔）。

**B 案範本**：

```markdown
---
event: 2026/9/12 零星災情｜台東樹倒
status: ended
severity: 🟢一般
---

## 災害概述

2026/9/12 台東市一筆樹倒（與 0904 低壓帶事件無直接關係，獨立記錄）。

## 台東縣災情

| 時間 | 地點 | 類型 | 說明 |
|------|------|------|------|
| 2026/9/12 18:00 | 台東市成功路 | 樹倒 | 大樹倒伏阻路，路政已清理（來源：XXX 新聞 2026/9/12） |

## 備註

與 2026/9/4 低壓帶事件（[連結]）無直接因果，故獨立建檔。
```

**必守限制**：

- 每個 md 檔**必須有 front matter**（`event`/`status`/`severity`），否則 build 忽略該檔——不能建「只有災情表」的純災情檔。
- `事件類型` 寫具體（如 `零星`、`颱風尾`）；`severity` 通常 `🟢一般`；**建檔即 `status: ended`**（不進「目前事件」區）；備註欄一句話說明，若與過去事件有因果就放該事件頁連結。
- 災情行時間**用完整年份**（如 `2026/9/12 18:00`）：不帶年份時 build 靠檔案路徑 `{YYYY}/{MM}/` 推定。
- 首頁「各縣市災情」每縣**最多顯示最新 8 筆**；完整歷史在各事件頁。
- build 程式**不需改動**（現行聚合機制已涵蓋）；「某縣市歷年全量災情」獨立頁是日後構想（design/site.md）。
- 範例實檔：`災情/2026/09/0912_零星_台東樹倒與土石流.md`。

## 3. 驗證檢查清單（每次 build 後）

```bash
# ① 輸出應含 CWA 模式
./build/build.sh | tee /tmp/build.log          # 預期「｜CWA live」
# ② 內部連結 0 斷鏈（已收編成工具；注意中文檔名要 URL decode）
build/.venv/bin/python build/check_links.py            # 預期「斷鏈 0 條」、exit 0；--show N 看清單
#   工具會區分：一般斷鏈（計入 exit code）／404.html 的相對連結（另計、不計入；
#   因 CF Pages 對任何深度都送同一份 top-level 404.html，絕對 URL 又會破 GitHub Pages mirror
#   的 /Weather/ 前綴 → 刻意保留相對寫法，細節見檔頭與 design/site.md「站內連結深度前綴」）
# ③ 金鑰零外洩（兩項都應為 0）
grep -rc "Authorization=" public/ | grep -v ":0" || echo "OK: 無 Authorization"
grep -rc "$CWA_API_KEY" public/ build/cwa_cache.json | grep -v ":0" || echo "OK: 無金鑰值"
# ④ 雙語言輸出確認（兩套根頁都存在、語言切換連結正確）
ls public/index.html public/ja/index.html
# ⑤ 地圖頁＋瓦片確認（/map/ 兩語言存在；瓦片應有兩類檔案：各層瓦片＋1 張 `_blank.png`
#    缺瓦片佔位底（§2-7a，`tiles.BLANK_TILE_NAME`；⚠️ 必須**全透明**——實色底會蓋住 §2-7c 兜底陸地層）。
#    瓦片數不是寫死的常數——per-zoom bbox 由
#    `tiles.zoom_bbox()` 從 `MAP_MAX_BOUNDS` 推導，改 bounds/VIEWPORT 會跟著變，所以先查現值再對數。
#    大小應有分佈而非單一值——單一值＝疑似整批被擋（2026/9/2 實測 OSM 官方 server 回假 200＋6987B 封鎖頁））
ls public/map/index.html public/ja/map/index.html
build/.venv/bin/python -c "import sys;sys.path.insert(0,'build');import tiles;print('瓦片計畫:',len(tiles.tile_list()),'+1 張 _blank.png')"
find public/assets/tiles -name '*.png' | wc -l   # 預期＝上行數＋1（2026/10/26 現值 2,201）
ls -l public/assets/tiles/_blank.png             # 應存在、約 334 bytes（全透明 RGBA）；舊 `_ocean.png` 不得殘留
grep -c 'errorTileUrl' public/map/index.html     # 應為 2（JS 一處＋上方註解一處；舊值 1 已過時）
grep -c 'createPane("land")' public/map/index.html   # §2-7c 兜底陸地層：應為 1（pane zIndex 1 < tilePane 200）
grep -o 'background:var(--sea)' public/map/index.html | head -1   # 應有（缺瓦片處＝海色，不是紙色；海色由 tiles.OCEAN_CSS 注入）
find public/assets/tiles -name '*.png' -exec stat -c '%s' {} \; | sort -u | wc -l   # 預期 >50
ls -l public/.nojekyll                     # 必須存在（空檔）——只在重新啟用 GitHub Pages 鏡像時相關：
#    gh-pages 是 branch 來源，GitHub 會跑 Jekyll，而 Jekyll 忽略檔名以 `_` 開頭的檔
#    （實測 2026-10-27：`assets/tiles/_blank.png` 在 lawlietr.github.io 404、CF 上 200）。
#    鏡像自 2026-11-07 停推，但 `site.py` 仍持續產出此檔，以便鏡像隨時可重建。
# ⑤ 風險狀態列（由 CWA 自動推導；應與 build 日誌「目前風險：xxx」一致）
grep -o 'risk-bar risk-[a-z]*' public/index.html | head -1
# ⑥ RSS 候選清單（build/rss_candidates.json 應為本次 build 新生成；feeds ok 應接近全數）
python3 -c "import json,datetime;d=json.load(open('build/rss_candidates.json'));print(d['generated_at'],d['total'],'則,feeds ok',sum(1 for f in d['feeds'] if f['status']=='ok'),'/',len(d['feeds']))"
# ⑦ 瀏覽器預覽（重點：風險狀態列、首頁 Hero、CWA 區塊、手機寬度、兩套主題、/ja/ 版）
cd public && python3 -m http.server 8080
# ⑧ SEO 信號抽查（只有部署後有意義：對測試站或正式站 curl；完整指令→ design/seo.md §5）。
#    快速版：robots 有 Sitemap 行；sitemap <url> 數＝事件數＋4＋3；build/indexnow.json 的 key
#    可在站根 /<key>.txt 拿到；事件頁 head 應含 title/description/og:site_name/twitter:card/dateModified。
```

## 4. 失敗處理

| 症狀 | 處置 |
|------|------|
| build 顯示「CWA none」 | 金鑰或網路問題。查 `CWA_API_KEY`、`curl` 直連測試。頁面會顯示 `cwa-fail` 警示卡，**不要**把警示卡 commit 進公開站（除非確實要公告資料中斷）。 |
| build 顯示「CWA partial」 | 單一來源失敗，其餘用快取舊值＋「舊資料」標註。重試一次；若持續，記錄是哪個 Data ID（錯誤訊息會寫出）。 |
| CWA 回傳結構變動（KeyError/欄位缺失） | **先 dump 真實回傳結構再改解析**，勿照舊文件猜。結構差異對照表在 `build/CWA_API.md`「實測差異」與本文件 §5。 |
| build 崩潰 `NoneType.__format__`（如 `:.1f`） | CWA forecast 欄位（`MaxWindSpeed`、`Pressure` 等）可能回傳 `null`。**格式化前必做 `None` 檢查**，參考 `build/cwa.py` L457-459 寫法。 |
| 需要爬 CWA 官網頁面（API 沒有該產品） | 用 Obscura（見 skill `/root/.pi/agent/skills/obscura/SKILL.md`，repo 相關頁面見 AGENTS.md「Obscura 無頭瀏覽器」）。 |
| SSL 錯誤 `CERTIFICATE_VERIFY_FAILED` | 已知問題（見 §5），build 已改走 curl；若你改動 `cwa.py` 的 `_get_json`，**不要改回 urllib**。 |

## 5. 已知陷阱（2026/8/26–8/27 實測確認）

1. **Python 3.14 的 urllib 對 CWA 憑證鏈 SSL 驗證失敗**（Missing Subject Key Identifier）→
   `build/cwa.py` 的 `_get_json` 用 `curl` subprocess，維持現狀。
2. **CWA 回傳結構與官方文件不同**（實測差異）：
   - `W-C0034-005`：`records.TropicalCyclones.TropicalCyclone[]`（多一層）；
     移動欄位是 `MovingSpeed/MovingDirection`；風圈 `Circle15ms/Circle25ms = {Radius: str}`。
   - `W-C0034-001`：CAP `parameter = [{valueName, value}]`；「解除」狀態看
     `typhoon-info` sections 的「警報類別」`END`（`alert_title` 含「解除」亦可）。
     ⚠️ 警報**全文不在 `typhoon-info`**（那裡只有「警報報數／警報類別／颱風編號」
     等元數據），實際內文在 `description.section[]`（命名與位置、強度與半徑、
     移速與預測、颱風動態、警戒區域及事項…等 8 個 section）。
   - `W-C0033-002`：`validTime = {startTime, endTime}`（無時區，視同 +08:00）；
     影響區域在 `hazard[].info.affectedAreas.location[].locationName`。
   - `O-A0002-001`：`Now.Precipitation` = **本日 0 時至目前累計**（不是 1 小時雨量）；
     1 小時用 `Past1hr`。值全為字串。
3. **`cwa_cache.json` 會把最後一次成功資料寫入本地**——gitignored，不要把它加進 commit；
   快取值為 `null`/缺失時 `cwa.py` 會跳過該來源，屬預期行為。
4. 公開 GitHub repo 只應收到 `public/` 靜態產物，**不收 markdown 原文與 build 腳本**
   （金鑰不進輸出已驗證，但流程上仍分開）。
5. **GitHub Actions 已完全不使用（2026-11-07 刪除 `.github/workflows/build.yml`）**：直接原因是 **GitHub scheduler 不可靠**——2026-10-23 實測近 2 天 24 期排程只觸發 10 期、實際間隔 185–424 分（應為 120 分），每次 run 2.5–3.4 分鐘；同期本地 cron 10/10 準時、歷時 33–58 秒。另有一層誤判風險：Actions 分頁每 2 小時的 `pages build and deployment` 是 GitHub 為 branch 來源 Pages 內建的發布器（由推 `gh-pages` 觸發），不是我們的部署——不推 `gh-pages` 就不會再出現。⚙️ 技術備註（日後若要重新引入 Actions 會再踩）：Actions `schedule` 只讀 default branch（`main`）。GitHub 側亦有延遲 5–7 小時／整期漏跑的公開回報（orgs/community discussion #201472）。
   `build/build.sh` 的 CWA 前置檢查（3 次重試、失敗 `exit 1`）仍保留——不管從哪裡觸發都不推舊資料。
   唯一自動更新通道＝本地 cron（每 2 小時，見 §7）。舊版曾因 `MaxWindSpeed=None` 讓 build 崩潰（`TypeError`），已修復（`cwa.py` 加 `if ws is not None`）。
6. **Cloudflare token 限區域或失效**：code 9109。去 CF 後台重開 token 並更新 GitHub Secret 即可；
   或改用本地 cron 備用（`build/cron-enable.sh`）。⚠️ 2026-10-31 更新：兩機的 `build/deploy.env` **已刪除**（開發機那份是失效 token、CF API 403／9109；部署機那份是 source 時用 `${VAR:?}` 中止腳本的模板）。金鑰一律取自 `~/.zshrc.secrets`，要兜底檔請 `cp build/deploy.env.example build/deploy.env && chmod 600`；兩機實戰可用的 CF/CWA 鍵都在 `~/.zshrc.secrets`（開發機那份對 CF `/accounts` 與 `wea-testing` 實測 HTTP 200）。別再拿 `deploy.env` 去部署（見 §6 測試站）。
7. **「產生時間」時區陷阱**：`build/site.py` 必須保持
   `datetime.now(timezone(timedelta(hours=8)))`（固定 UTC+8）。若改回不帶時區的 `datetime.now()`，
   部署機（`Asia/Taipei`）build 時間正確，但任何非 UTC+8 的執行環境（例如 CI runner）會差好幾小時（2026/8/27 曾發生）。
   現行只有部署機 cron 與部署機手動部署，兩者都是 `Asia/Taipei`，但仍不得拿掉固定 UTC+8 的寫法。

## 6. 部署

> ⚡ 手動更新請直接看 `MANUAL_UPDATE.md`，部署用 `build/deploy.sh`（一支指令：build ＋ 推 Cloudflare Pages）。

- **內部**：`git push origin main` → Forgejo（`ssh://fg/lawliet/Weather.git`）。
- **GitHub Pages 鏡像：已停用（2026-11-07）**，不再是部署目標。
  - `build/deploy.sh` 預設不推 orphan `gh-pages` 分支（要手動重建才加 `--gh`）； cron 也不推。
  - 停用理由與後果、以及重建／徹底清掉的指令 → `LOCAL_CRON.md` §四。重點：推 `gh-pages` 就會觸發 GitHub 內建的 Pages 發布器（Actions 分頁每期一條，易誤判為「Actions 又在自動部署」），而鏡像不是正式管道。
  - 現狀（**已執行**，2026-11-07）：`gh-pages` 分支已從 origin 與 github **刪除**（codeberg 無此分支），GitHub Pages 站已隨分支刪除而**關闭**（`gh api repos/Lawlietr/Weather/pages` → 404）；舊內容由 GitHub CDN 再發了數十分鐘後全部轉 404。⚠️ 順序教訓：先跑 `gh api -X DELETE …/pages` 會被 422 拒（`Deactivating GitHub pages … not allowed`），**刪分支才是有效路徑** → `LOCAL_CRON.md` §四。

- **Cloudflare Pages**（公開，2026/8/26 已上線，**唯一上線通道**）：
  - 專案：`weather`（子域名 `weather-9kb.pages.dev`），自訂域名 ×3（皆已掛上，proxied on、自動 HTTPS）：
    - `weather.avpclub.eu.org`
    - `weather.avpclub.uk`
    - `weather.larch.dpdns.org`
  - **更新只需一條指令**（不需再碰 DNS，CNAME 已固定指向專案）：
    ```bash
    npx -y wrangler@latest pages deploy public --project-name weather --branch main
    ```
    需環境變數 `CLOUDFLARE_API_TOKEN`＋`CLOUDFLARE_ACCOUNT_ID`（已設在 `~/.zshrc.secrets`，金鑰不進 repo）。
    ⚠️ 自動部署（cron）與手動部署用的是同一支 `deploy.sh`：別繞過它直接跑 wrangler（會跳過 CWA 前置檢查與日誌）。
  - 自訂域名 DNS 紀錄（如重建需重設）：三個 zone 各一筆 CNAME `weather.* → weather-9kb.pages.dev`（proxied on）。
  - 公開 repo `Lawlietr/Weather` 的 `gh-pages` 分支（只裝 `public/`）**已於 2026-11-07 刪除**（三邊現只剩 `main` 與 `DEV`）；repo 的代碼與 markdown 仍照 §0.1 推 `main`。
- **測試站（2026/9/13 上線，DEV 預覽專用）**：
  - 專案：`wea-testing`，自訂域名 <https://weatesting.avpclub.eu.org/>（DNS CNAME `weatesting.avpclub.eu.org → wea-testing.pages.dev`、proxied on 已建；**CF API 不接受 `.eu.org` 多層 TLD（8000015），自訂域名只能在 dashboard 加**——Workers & Pages → wea-testing → Custom domains）。
  - **純手動部署，不在任何自動部署範圍**（cron／`deploy.sh` 只推 `weather` 專案）：
    ```bash
    ./build/build.sh
    npx -y wrangler@latest pages deploy public --project-name wea-testing --branch main
    ```
    ⚠️ 務必帶 `--branch main`（自訂域名指向 production branch；wrangler 預取目前 git 分支名，DEV 上會部署成 `dev` 預覽而不生效）。
  - **落點＝開發機（.15）即可，不用到部署機**（2026-10-26 實測推翻舊記錄「開發機無 node 跑不起來」）：先載入有效 CF 鍵再部署——
    ```bash
    eval "$(grep -E '^export (CLOUDFLARE_API_TOKEN|CLOUDFLARE_ACCOUNT_ID)=' ~/.zshrc.secrets)"
    ./build/build.sh
    npx -y wrangler@latest pages deploy public --project-name wea-testing --branch main
    ```
    ⚠️ **別用 `build/deploy.env` 的 CF 鍵**（開發機那份 8/27、實測 HTTP 403／code 9109）。node 來自 pi 自带 runtime（zsh／agent shell 可用）。細節 → `design/dev-machine.md` §三.1。
  - 用途：DEV 功能預覽（首個：§7 颱風動態淘汰機制）。正式上線流程仍是 DEV→main 合併後由自動部署／`deploy.sh` 更新 `weather`。

## 7. 排程與自動更新

- **兩台機器**：開發＝`192.168.100.15`（`DEV`），部署＝`192.168.100.14`（hostname `hermes`，cron 每 2 小時）。開發機的 `DEV` 不會進生產；但 merge 回 `main` 後要到部署機 `git pull --ff-only origin main` 才會上線 → 見 §0.1。
- **手動**：`MANUAL_UPDATE.md`（改 markdown → `./build/deploy.sh` → 上線）。⚠️ 在部署機的 **ssh 非互動式 shell** 裡改用 `bash build/deploy-cron.sh`（`deploy.sh` 在該環境拿不到 node 與金鑰，實測 rc=127）→ `MANUAL_UPDATE.md`「用 `deploy.sh` 的進階選項」下方的注意列。
- **本地 cron（唯一自動通道，每 2 小時整點）**：部署機（現行＝Ubuntu LXC）排 `build/deploy-cron.sh`（CWA 前置檢查 3 次重試、失敗中止、不推舊資料）。安裝/停用/自檢、金鑰（`build/deploy.env`）、日誌等細節見 `LOCAL_CRON.md`。2026-10-23 由每 2 小時提高為每小時（颱風期間加頻；`build/cron.txt` 行 `0 * * * *`），2026-10-24 薔琵遠離後**降回每 2 小時**（`0 */2 * * *`）。
- **GitHub Actions：完全不使用**（2026-11-07 刪除 `.github/workflows/build.yml`，repo 內已沒有任何 workflow 檔案）。先前的教訓：`schedule:` 於 2026-10-23 因排程不可靠停用（24 期只跑 10 期、間隔 185–424 分），同日改僅留手動 dispatch；同日進一步發現在 Actions 分頁每 2 小時出現的 `pages build and deployment` 其實是 **GitHub 為 branch 來源 Pages 內建的發布器**，由本地 cron 推 `gh-pages` 觸發（不讀我們的 workflow、不抓 CWA、不碰 Cloudflare），容易誤判成「Actions 上又有自動部署」。**現行做法：不再推 `gh-pages`（→ §6、`LOCAL_CRON.md` §四），所以 Actions 分頁不會再出現新 run。**日後若要重新引入自動觸發，首選是 CF Worker Cron 打一個手動觸發（**僅評估、未實作**，含變體 A/B/C 與待驗證項 → `design/cf-cron.md`）。自證目前狀態：

  ```bash
  ls .github/workflows/                 # 應為空（沒有任何自訂 workflow）
  gh api repos/Lawlietr/Weather/actions/runs?per_page=3 \
    --jq '.workflow_runs[]|"\(.name) \(.created_at) \(.event)"'   # 不應出現新的 run
  ```
- **更新 agent**：負責「查 CWA API/新聞 → 更新 markdown → build → push」。
  輸入就是本文件 §1～§3；agent 不需懂解析細節，照 check 清單驗收即可。
- **地圖紅警層（CWA，2026/8/28 定案、2026/9/1 補 cbph API 實測；gazetteer（9/1）＋cbph→`build/map.geo.json`（9/2）＋`/map/` 骨架（9/2，DEV）均已完成；步驟 4 觀測層拆 3 小批（9/16 定案：4a 雨量站點層實作中、4b 颱風軌跡/風圈、4c 特報陸地紅區用**自託縣界 GeoJSON**——gazetteer 只有中心點座標、無邊界多邊形））**：全自動——build 時抓 CWA（**cbph 災防告警 polygon**（`cbph.cwa.gov.tw/api/`，免 key、官方座標、免 gazetteer；`build/cbph.py` 已掛 `site.py` 流水線，任何類型失敗只 warning、不中斷 build）＋特報/雨量站/氣旋）合成 `map.geo.json`（build 中間檔、gitignore）與 `/map/` 頁（`build/map_page.py`＋自託 Leaflet 1.9.4＋離線瓦片 `build/tiles.py`；瓦片來源 `tile.openstreetmap.de`——OSM 官方 server 對跑 build 那臺的 IP 假 200 封鎖，見 `tiles.py` 頭註），掛在**現有每 2 小時排程**上，不新增排程/agent/金鑰；陸地特報紅區仍靠 gazetteer（`build/gazetteer.json`，存 repo）轉換文字。細節見 `design/map.md`；災情新聞點層（§2b）維持人工把關。

---

## 8. Agent 效率規範（2026/8/28 血淚教訓：一次災情更新花了 1 小時）

**核心原則：先查既有資料，再決定要不要重新抓。重複查詢是浪費金錢（token/API 額度）。**

1. **開工前必查三處（按順序，找到就停）**：
   1. **repo 現有檔案**：`颱風/` `災情/` 裡的既有事件檔已含軌跡、警報時程、雨量——更新時**只補差異**，不重寫既有內容。
   2. **context-mode 知識庫**：`ctx_search`（前幾天的 API 結構、抓取結果都自動存了）；`ctx_stats` 可看存了什麼。
   3. **`cwa_cache.json`**（gitignored、各機自己的快取）：上一次 build 的 CWA 資料。
2. **只查會變的**：颱風位置/強度（每 3~6 小時才變）、當前警報狀態（`Warning_Content.js` 或 W-C0034-001 最後一報）、當日雨量。**不重查**：生成時間、歷史軌跡（已入檔）、API 結構（已入檔＋§5）、RSS 來源清單（`build/rss_sources.json`）。
3. **同一資料一個 session 只查一次**：查到的 JSON 存 `/tmp/weather-scratch/`（見第 8 條），後續用存下的檔案處理（python），不重複 curl/RSS 全量掃描。
4. **災情新聞用 `build/rss_candidates.json`**：build 已自動抓 RSS（候選清單：關鍵詞 flag 在前、48h 窗口、跨來源去重）；**不要**再手動 curl feed 或 web 搜尋逐家掃（除非候選清單過舊、不足，或無 active 事件需要補充）。手動 web 搜尋仍限一次，命中 0~2 條即停。
5. **寫檔一次成型**：長內容分段寫或先存 `/tmp/weather-scratch/` 再 `cp`，避免 write 工具 output token 截斷重來（8/28 實測發生）。
6. **完成定義**：git status 乾淨（或 diff 已確認）＋ build ＋ deploy ＋ 推 `origin` 與 `github`。deploy 之後不要再做「驗證」式查詢。
7. **事件檔不得整檔覆寫（10/25 事故）**：改 `颱風/**`、`災情/**` 前先 `read` 現檔＋`git log --oneline -5 -- <該檔>`；只用 `edit` 附加／原地改，`write` 僅用於新建。commit 前自查上一版與現行的行數・不重複連結數（應只增不減），並用 `git show HEAD:"$f" | while IFS= read -r l; do grep -qF -- "$l" "$f" || echo "LOST: ${l:0:60}"; done` 確認零遺失。**發現行數/連結變少 → 不得 commit**，先用 `git show HEAD~1:"$f"` 還原舊內容再重新附加（参 `AGENTS.md`「事件檔防呆」）。
8. **暫存檔只准寫 `/tmp/weather-scratch/`（2026-11-07 定案）**：舊版第 3、5 條只說「存 `/tmp`」，結果部署機 `/tmp` 長期堆了 70+ 個來源不明的 `cwa_*.json`／`*.html`／`*.py`（8 MB），與部署殘留混在一起、無人能判斷能不能刪。現行規則：開工先 `mkdir -p /tmp/weather-scratch`，所有除錯用的 JSON／HTML／草稿一律寫在該目錄（檔名帶日期），**session 收尾前自行刪除**；沒清也由 `deploy-cron.sh` 的 `cleanup_tmp()` 掃超過 2 天未動的（→ `LOCAL_CRON.md` §5.1）。⚠️ 不要在 `/tmp` 頂層直接建檔（那層混了系統與工具檔案，清掃無法安全辨識）。

## 附：快速指令參考

```bash
./build/build.sh                          # 完整 build（RSS 候選 + 抓 CWA + 產出 public/）
build/.venv/bin/python build/rss.py       # 只重新抓 RSS 候選清單（build/rss_candidates.json）
cd public && python3 -m http.server 8080  # 本機預覽
git log --oneline -5                      # 近期更新紀錄
```
