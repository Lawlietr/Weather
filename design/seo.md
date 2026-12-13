# SEO／搜尋引擎收錄（design/seo.md）

定案日：2026-12-13（`DEV` 分支）。目的：讓 Google／Bing 等搜尋引擎能收錄本站頁面，
並把「哪些是既定政策、哪些是引擎自己決定」分清楚。我們能控制的是：讓爬蟲抓得到、
讀得懂、拿到正確的信號；收錄與排名由引擎決定，沒有任何配置能保證第一名。

使用者已在 Cloudflare 側允許爬蟲（Bot Fight Mode／安全設置已放行），本檔只管站內信號。

## 1. build 已產出的 SEO 機制（單一事實來源＝本檔＋碼內註解）

| 機制 | 實作位置 | 說明 |
|---|---|---|
| robots.txt（Allow + Sitemap 行） | `build/site.py` `build_misc_files()` | Google 會自動從 robots.txt 的 `Sitemap:` 行發現 sitemap，**不必登入任何站長後台也能被收錄**；站長後台只是看報表與加速。 |
| sitemap.xml（zh 首页/map/信任頁/事件頁＋ja 信任頁；lastmod＝事件檔 mtime） | 同上 | ⚠️ **ja 的非信任頁刻意不進 sitemap**：ja 頁 canonical 指向 zh（見 §2），收錄它沒有意義。 |
| canonical／OG（title/description/type/url/site_name/locale/image）／twitter card | `render_page()`（事件頁 og_type=article）、`map_page.build()`（/map/ 頁自帶一套，邏輯相同） | ja 頁的 OG 也指向 zh URL（與 canonical 一致）。 |
| meta description 逐頁化 | `render_page(desc=…)`；事件頁傳 front matter `summary`，截到 `DESC_MAX`（155 字元）並轉義 | SERP 約在 155–160 字元截斷；過長只是被引擎改寫，截斷保證我們寫的內容上 SERP。 |
| `<title>` 附站名後綴（首頁不加） | `render_page()` 的 `title_tag`（`｜{site_name}`）；`map_title` 字串本身已帶站名 | h1 不帶後綴（`__TITLE__` 與 `__TITLE_TAG__` 兩個佔位，改模板別互換）。 |
| robots 指令 max-snippet/max-image-preview | 各頁 `<meta name="robots">` | 允許引擎取最長摘要與大圖卡。 |
| JSON-LD：首頁 WebSite＋Organization；事件頁 Article（headline/datePublished/dateModified/image/publisher）；/map/ WebPage | `home_jsonld()`／`event_jsonld()`／`map_page.build()` | datePublished 由 front matter `period` 首個完整日期推導，無 period 退回檔案 mtime；dateModified＝檔案 mtime（時效信號）。 |
| llms.txt／llms-full.txt／站根 AGENTS.md／404 頁 agent 指引 | `build_llms_files()`／`agents_md_text()`／`build_misc_files()` | AI 爬蟲（GPTBot、ClaudeBot 等）取用層；2026/9 起既有。 |
| Favicon（SVG＋512 PNG＋180 apple-touch-icon） | `build/make_favicon.py` → `build/static/favicon.*`；模板 `<link rel="icon">` 根絕對路徑 | SERP 站名旁的圖示。**SVG 與 PNG 是手寫兩份同一圖，改設計必改兩處。** |
| IndexNow：金鑰檔進站根＋部署後 ping | key 在 `build/indexnow.json`（commit、公開協定、兩機共用同一把，**不得在 build 中生成**）；金鑰檔由 `build_misc_files()` 複製到 `public/<key>.txt`；ping 由 `build/indexnow.py`（deploy.sh 於 CF 部署成功後呼叫，恒 exit 0） | Bing／Yandex／Seznam／Necn 即時收到 URL 清單；Google 宣告把 IndexNow 當「發現訊號」（不保證收錄）。Yandex 只对已驗證站生效。 |
| 搜尋引擎驗證檔機制 | 把驗證檔放 `build/seo_root/`；`build_misc_files()` 只複製檔名前綴為 `google`／`yandex`／`BingSiteAuth` 的檔到站根 | 站長後台選「HTML 檔案驗證」→ 下載→丟進 `build/seo_root/`→commit。白名單是為了防誤傳金鑰/備份。 |

## 1a. 定案：SEO URL 用「乾淨 URL」（去 `.html`），內部連結維持 `.html`

- Cloudflare Pages 對所有 `*.html` URL 一律回 **308→去擴展名 URL**（2026-12-13 測試站與正式站
  實測：`/events/…CHAMPI.html` → 308 → `/events/…CHAMPI` 才 200）。Google 實際收錄的是去擴展名
  後的 200 URL。
- 所以 canonical／og:url／sitemap／JSON-LD url 一律用去 `.html` 的 URL（`event_seo_url()`），
  與最終 200 URL 完全一致； sitemap 列轉址 URL 會被引擎視為不穩定信號。
- 站內**內部連結**（側欄/卡片/md 互連）維持 `.html` 真實檔名：本機 `python -m http.server` 預覽
  與 `check_links.py` 都靠真實檔；CF 上點擊多吃一次 308（瀏覽器透明，只多一跳）。
  ⚠️ 兩套不得混用；改任何一邊前先讀 `site.py` 的 `event_seo_url()` 檔註。
- 驗證：`curl -sI <canonical URL>` 必須直接 200（不是 308）。

## 2. 定案：ja 頁不做 hreflang，canonical 集中到 zh

- 本站**內容不翻譯**（AGENTS「i18n」條）：事件正文與 CWA 資料在 ja 樹也是中文原文，
  ja 頁與 zh 頁只差介面文字 → 對搜尋引擎是 near-duplicate。
- 做法：ja 頁的 `page_url` 一律傳 zh 對應頁（`render_page()` 的 ja 註解、`map_page` 同步）。
  canonical 集中到 zh，避免 ja URL 與 zh URL 互相搶排名、稀釋連結權重。
- **不加 hreflang**：hreflang 必須指向可索引頁；ja 頁非可索引（canonical 已集中），
  標了會被引擎忽略，還可能發出矛盾信號。
- ja 頁不進 sitemap（ja 信任頁例外：ja about/contact/privacy 是真 ja 內容、自 canonical，
  所以進 sitemap）。
- **未來若正文真翻譯成日文**（未排入 TODO）：改法＝ja 頁改自 canonical，
  zh/ja 互標 `hreflang="zh-Hant"`／`hreflang="ja"`＋`x-default`→zh，ja 頁一併進 sitemap。
  三處都要改：`render_page()`、`map_page.build()`、sitemap 迴圈。

## 3. 三網域重複內容的處理

同一份站挂在 `weather.avpclub.eu.org`（canonical）、`weather.avpclub.uk`、
`weather.larch.dpdns.org`。現行靠 canonical 集中到 eu.org，**已足以避免重複內容懲罰**。
可選升級（使用者在 CF dashboard 操作，API token 無 DNS 編輯權）：
Rules → Redirect Rules，對另外兩個 host 做 301 → `https://weather.avpclub.eu.org{path}`。
不做也沒有正確性問題，只是另外兩站不會累積权重（本就不該累積）。

## 4. 站長後台（收錄加速與報表；非必要）

優先序：Google Search Console → Bing Webmaster Tools。Yandex 可有可無。
1. GSC：新增「網域名稱」資源 `avpclub.eu.org` 或「URL 前綴」`https://weather.avpclub.eu.org/`。
   - 網域名稱資源要 DNS TXT（zone 在 CF，需在 CF dashboard 加一筆）；URL 前綴可用「HTML 檔案」驗證：
     把 GSC 給的 `google….html` 放進 `build/seo_root/`、commit、等下一期 cron 帶上，再回後台按驗證。
2. Bing：可用 GSC 一鍵匯入（最省事），驗證檔同樣丟 `build/seo_root/`（檔名前綴 `BingSiteAuth`）。
3. 驗證後：GSC 提交 sitemap.xml；發生新事件後可用「要求索引」；檢索統計看收錄率。
- 沒登後台也会被收錄：robots.txt 的 Sitemap 行＋IndexNow＋站內連結已構成發現路徑；
  後台提供的是**報表與優先爬取**，建議設（零成本）。

## 5. 驗證清單（部署後跑，對測試站或正式站皆可）

```bash
BASE=https://weather.avpclub.eu.org        # 測試站換 weatesting.avpclub.eu.org
curl -s $BASE/robots.txt | head -3                  # 應有 Sitemap: 行
curl -s $BASE/sitemap.xml | grep -c '<url>'         # 應等於事件數＋4＋3（ja 信任頁）
KEY=$(python3 -c "import json;print(json.load(open('build/indexnow.json'))['key'])")
curl -s $BASE/$KEY.txt                              # 应回 key 原文
curl -s -o /dev/null -w '%{http_code}' $BASE/assets/favicon.svg $BASE/assets/favicon.png  # 200
curl -s $BASE/ | grep -o '<title>[^<]*</title>'     # 首頁＝站名原文（無後綴）
curl -s "$BASE/$(python3 - <<'EOF'
import re;print(re.search(r'<loc>(events/[^<]+)</loc>',open('public/sitemap.xml').read()).group(1))
EOF
)" | grep -oE '<title>|name="description"|og:site_name|twitter:card|dateModified' | sort -u
# ^ 任一事件頁應五項全出現
```

## 6. 刻意不做的事（與理由）

- **`Event` schema**：事件頁是灾情彙整文件，不是「一場有時間地點的活動」，
  Google 的 Event 富結果要求（售票/日期/地点）對不上；用 `Article`。
- **breadcrumbs schema**：站結構只有 首頁→事件頁 一層，收益趨零。
- **sitemap 的 changefreq/priority**：Google 明言忽略。
- **`_headers` 快頭部**：對 CWV 有微小幫助，但本站零外部請求＋內聯 CSS，
  已是最快形態；不加檔少一個漂移面。
- **NewsMediaOrganization 標記**：本站不是新聞媒體（引用新聞才有出處），不冒充。
- **hreflang**：見 §2。

## 7. 已知邊界

- GitHub Pages 鏡像（2026-11-07 起停推）若重建：favicon 用根絕對路徑 `/assets/…`，
  在 `lawlietr.github.io/Weather/` 子路徑下會 404（只有圖標損，其餘不受影響）。
- Cloudflare 的爬蟲放行由使用者在 dashboard 維護；Bot Fight Mode 設定變更要重驗
  `curl -A Googlebot`（或 GSC 的 URL 檢查）能否拿到 200。
- IndexNow 的 2xx 只代表收到，不代表收錄；收錄與否看 GSC／Bing 報表。
