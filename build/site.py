#!/usr/bin/env python3
"""災情與氣象彙整網站 build 腳本（事件為中心；CWA 氣象總覽 build 時本機抓取，見 cwa.py）。

用法：./build.sh（自動建 venv 並裝 python-markdown）
輸出：public/（純靜態 HTML，可部署於 GitHub Pages / Cloudflare Pages）

相容性原則（GitHub Pages + Cloudflare Pages 通用）：
- 所有連結一律「相對路徑」（不用 / 起頭），兩個平台子路徑/自訂網域都正確。
- 純靜態 HTML，僅一小段 inline JS（日夜主題 + 手機側欄），無外部資源、無 service worker。
- 日夜主題預設黑夜；偏好寫入 localStorage（key: wtf-theme）。
"""
import re
import sys
import json
import html as html_mod
import shutil
import posixpath
import datetime
from pathlib import Path

import cwa
import cbph
import dgpa
import tiles as tiles_mod
import map_page
from urllib.parse import quote, unquote

import i18n
from i18n import t, LANGS, DEFAULT_LANG

try:
    import markdown
except ImportError:
    sys.exit("缺少 python-markdown。請改用 ./build.sh 執行（自動建 venv）。")

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "public"
SRC_DIRS = [ROOT / "災情", ROOT / "颱風"]

COUNTIES = [
    "台北市", "新北市", "桃園市", "台中市", "台南市", "高雄市",
    "基隆市", "新竹市", "嘉義市", "新竹縣", "苗栗縣", "彰化縣",
    "南投縣", "雲林縣", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣",
    "台東縣", "澎湖縣", "金門縣", "連江縣",
    # 別名 → 正式縣名（地點欄常用簡稱）
]
COUNTY_ALIAS = {
    "台北": "台北市", "新北": "新北市", "淡水": "新北市", "八里": "新北市",
    "三重": "新北市", "中和": "新北市", "烏來": "新北市", "三峽": "新北市",
    "大台北": "台北市", "台中": "台中市", "台南": "台南市", "高雄": "高雄市",
    "桃園": "桃園市", "基隆": "基隆市", "新竹": "新竹市", "苗栗": "苗栗縣",
    "彰化": "彰化縣", "南投": "南投縣", "雲林": "雲林縣", "嘉義": "嘉義縣",
    "屏東": "屏東縣", "恆春": "屏東縣", "宜蘭": "宜蘭縣", "花蓮": "花蓮縣",
    "台東": "台東縣", "東東": "台東縣", "澎湖": "澎湖縣", "金門": "金門縣",
    "馬祖": "連江縣", "連江": "連江縣",
    "蘭嶼": "台東縣", "龜山島": "新北市", "東港": "屏東縣",
    "枋寮": "屏東縣", "萬丹": "屏東縣", "新園": "屏東縣", "舊泰武": "屏東縣",
}
SEV_KEY = {"red": ("sev_red", "sev-red"), "yellow": ("sev_yellow", "sev-yellow"), "green": ("sev_green", "sev-green")}

# GitHub 倉庫網址（顯示於首頁右上角 icon）
GITHUB_URL = "https://github.com/Lawlietr/Weather"

GITHUB_ICON_SVG = ('<svg viewBox="0 0 16 16" width="20" height="20" fill="currentColor" aria-hidden="true">'
                   '<path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z"/></svg>')

# 雙主題：預設黑夜；[data-theme="light"] 為琥珀色淺色主題（非純白）
CSS = """
:root{--red:#ef5350;--yellow:#ffb300;--green:#66bb6a;
--red-bg:rgba(239,83,80,.12);--yellow-bg:rgba(255,179,0,.10);
--bg:#14181c;--card:#1d242c;--line:#2f3944;--ink:#e4e8ec;--muted:#98a3af;
--accent:#64b5f6;--chip-bg:#2a333e;--side-bg:#0f1317;--side-ink:#c9d1d9;
--head-bg:#0c0f12;--table-head:#252e38;--ph-bg:#241f12;--ph-line:#6e5a1e;--ph-ink:#d3bd7d;
color-scheme:dark;}
/* 浅色主題＝琥珀：暖橙奶油調（hue 26–33）；舊版背景 hue 42–45 為純黃，視覺呈「淡黃」而非琥珀 */
:root[data-theme="light"]{--red:#c62828;--yellow:#ef8f00;--green:#2e7d32;
--red-bg:rgba(198,40,40,.08);--yellow-bg:rgba(239,143,0,.10);
--bg:#f9f3eb;--card:#fcfaf7;--line:#d1b594;--ink:#3b2816;--muted:#76614c;
--accent:#a35200;--chip-bg:#f2e4d4;--side-bg:#f5eee5;--side-ink:#5d4732;
--head-bg:#342214;--table-head:#f1e7da;--ph-bg:#f7edde;--ph-line:#b8772e;--ph-ink:#5a3616;
color-scheme:light;}
/* light 模式：header/footer 原硬編碼冷灰字→暖灰；CTA 按鈕白字（深色字在琥珀底僅 2.7:1） */
[data-theme="light"] .updated{color:#d1ba9f}
[data-theme="light"] .lang-switch a{color:#d1ba9f}
[data-theme="light"] footer{color:#d8c9b6}
[data-theme="light"] .hero-cta{color:#fff}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Noto Sans TC","PingFang TC","Microsoft JhengHei","Hiragino Kaku Gothic ProN","Hiragino Sans","Noto Sans JP","Yu Gothic","Meiryo",sans-serif;color:var(--ink);background:var(--bg);line-height:1.7;font-size:16px}
/* 無 JS 純 CSS 小修飾：鍵盤焦點、選取色、數字等寬、減動效 */
a:focus-visible,button:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
::selection{background:var(--accent);color:#fff}
.updated,.t-time{font-variant-numeric:tabular-nums}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
/* 版面：左側欄 + 右側內容（內容置中） */
.layout{display:grid;grid-template-columns:250px minmax(0,1fr);min-height:100vh}
.sidebar{background:var(--side-bg);border-right:1px solid var(--line);position:sticky;top:0;height:100vh;overflow-y:auto;padding:16px 10px}
.nav-group{font-size:.72rem;letter-spacing:.1em;color:var(--muted);margin:18px 10px 6px}
.nav-item{display:flex;align-items:flex-start;gap:8px;padding:8px 10px;border-radius:8px;color:var(--side-ink);font-size:.88rem;line-height:1.45}
.nav-item:hover{background:var(--chip-bg);text-decoration:none}
.nav-item.nav-current{background:var(--chip-bg);color:var(--ink);font-weight:700}
/* 側欄二層收合清單（純 CSS details/summary） */
.nav-sub{margin:0}
.nav-sub summary{display:flex;align-items:center;gap:2px;list-style:none;cursor:pointer}
.nav-sub summary::-webkit-details-marker{display:none}
.nav-sub summary:hover .nav-item{background:var(--chip-bg)}
.nav-sub .caret{flex:none;font-size:.7rem;color:var(--muted);transition:transform .15s;margin:0 0 0 4px}
.nav-sub[open] .caret{transform:rotate(90deg)}
.nav-counties{margin:2px 0 6px 16px;border-left:1px solid var(--line);padding-left:4px}
.nav-counties .nav-subitem{font-size:.8rem;padding:5px 8px}
.dot{width:9px;height:9px;border-radius:50%;flex:none;margin-top:6px}
.dot-red{background:var(--red)}.dot-yellow{background:var(--yellow)}.dot-green{background:var(--green)}
.page{display:flex;flex-direction:column;min-width:0}
header.site{background:var(--head-bg);color:#fff;padding:10px 0;position:sticky;top:0;z-index:40}
.site-bar{max-width:900px;margin:0 auto;padding:2px 16px;display:flex;align-items:center;gap:8px}
.site-bar.updated-bar{justify-content:flex-end}
header.site h1{font-size:1.1rem;margin:0;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.updated{color:#b0bec5;font-size:.8rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.icon-btn{background:none;border:none;border-radius:8px;color:inherit;padding:6px;display:inline-flex;cursor:pointer;line-height:0;flex:none}
.icon-btn:hover{background:rgba(255,255,255,.15)}
.lang-switch{display:inline-flex;gap:2px;flex:none}
/* 2026/9/15：隱藏語言切換按鈕（ja 內容保留、/ja/ 直接 URL 仍可進；要恢復刪掉本行即可） */
.lang-switch{display:none}
.lang-switch a,.lang-switch .on{padding:2px 9px;border-radius:6px;font-size:.78rem;line-height:1.6}
.lang-switch a{color:#b0bec5}
.lang-switch a:hover{text-decoration:none;background:rgba(255,255,255,.15)}
.lang-switch .on{background:rgba(255,255,255,.18);color:#fff;font-weight:700}
#nav-toggle{display:none}
[data-theme="dark"] .icon-moon{display:none}
[data-theme="light"] .icon-sun{display:none}
main.wrap{flex:1;width:100%;max-width:900px;margin:0 auto;padding:16px}
section{margin:28px 0}
h2{font-size:1.15rem;border-bottom:2px solid var(--line);padding-bottom:6px}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px;margin:12px 0}
/* hero：正常卡片底色 + 實色邊框（不填色），依嚴重度著色 */
.hero{border:2px solid var(--line)}
.hero.sev-red{border-color:var(--red)}
.hero.sev-yellow{border-color:var(--yellow)}
.hero.sev-green{border-color:var(--green)}
.hero h2{font-size:1.45rem;font-weight:800;line-height:1.45;margin-top:0}
.hero h2 a{color:var(--ink)}
.hero h2 a:hover{color:var(--accent)}
.hero .meta{color:var(--muted);font-size:.9rem}
.hero-cta{display:inline-block;margin-top:16px;padding:8px 20px;border-radius:8px;background:var(--accent);color:var(--head-bg);font-size:.95rem;font-weight:700;text-decoration:none}
.hero-cta:hover{filter:brightness(1.15);text-decoration:underline}
/* 徽章：實心色塊小標籤（severity 背景色只限徽章，不污染卡片） */
.badge{display:inline-block;padding:3px 12px;border-radius:12px;font-size:.85rem;font-weight:700;vertical-align:middle}
.badge.sev-red{background:var(--red);color:#fff}
.badge.sev-yellow{background:var(--yellow);color:#3e2723}
.badge.sev-green{background:var(--green);color:#fff}
.badge.sev-grey{background:#9e9e9e;color:#1c1c1c}
/* 2026/9/16 徽章字色 AA 修正：深色主題白字 on 紅/綠僅 3.49/2.36:1 → 深墨字；灰徽章白字兩主題皆 2.68:1 → 深字（圓點與徽章共用底色變數，只改字色不影響圓點） */
[data-theme="dark"] .badge.sev-red,[data-theme="dark"] .badge.sev-green{color:#10141a}
.chips{margin:10px 0}
.chip{display:inline-block;background:var(--chip-bg);border-radius:14px;padding:2px 12px;margin:2px 4px 2px 0;font-size:.85rem}
.chip-link{color:var(--accent);text-decoration:none}
.chip-link:hover{text-decoration:underline}
.county-card{scroll-margin-top:88px}
.meta{color:var(--muted);font-size:.85rem}
table{border-collapse:collapse;width:100%;margin:10px 0;font-size:.9rem;background:var(--card)}
th,td{border:1px solid var(--line);padding:7px 10px;text-align:left;vertical-align:top}
th{background:var(--table-head)}
ul.timeline{list-style:none;padding:0;margin:8px 0}
ul.timeline li{padding:8px 0;border-bottom:1px dashed var(--line)}
ul.timeline li:last-child{border-bottom:none}
ul.news-list{list-style:none;margin:6px 0 0;padding-left:4px}
ul.news-list li{padding:2px 0;font-size:.85rem}
ul.news-list li a{word-break:break-all}
.t-time{font-weight:700}
.t-type{color:var(--accent);font-weight:600}
.muted{color:var(--muted)}
.placeholder{background:var(--ph-bg);border:1px dashed var(--ph-line);border-radius:10px;padding:14px;color:var(--ph-ink)}
/* CWA 氣象總覽 */
.cwa-warn{background:var(--chip-bg);border:1px solid var(--yellow);border-radius:8px;padding:10px 14px;margin:8px 0}
.cwa-fail{border-color:var(--yellow)}
.susp-card.collapsed{opacity:.85;padding:10px 16px}
ul.susp-list{list-style:none;padding:0;margin:6px 0}
ul.susp-list li{padding:8px 0;border-bottom:1px dashed var(--line)}
ul.susp-list li:last-child{border-bottom:none}
/* 目前風險狀態列：由 CWA 目前之警報/特報推導（與事件歷史 severity 無關） */
.risk-bar{border:2px solid var(--line);border-radius:10px;padding:12px 18px;margin:14px 0;background:var(--card)}
.risk-bar.risk-red{border-color:var(--red);background:var(--red-bg)}
.risk-bar.risk-yellow{border-color:var(--yellow);background:var(--yellow-bg)}
.risk-bar.risk-green{border-color:var(--green)}
.risk-bar.risk-neutral{border-color:var(--line);background:var(--bg)}
.risk-bar.risk-unknown{border-style:dashed}
.risk-bar .risk-label{font-weight:800;font-size:1rem}
.risk-bar ul{list-style:none;margin:6px 0 0;padding:0}
.risk-bar li{padding:2px 0;font-size:.95rem}
.typhoon-row{display:flex;gap:18px;align-items:flex-start;margin:10px 0}
.typhoon-row .map{flex:0 0 340px;max-width:46%}
.typhoon-row .map svg{width:100%;height:auto;display:block;border:1px solid var(--line);border-radius:8px;background:var(--bg)}
.typhoon-row .typhoon-info{flex:1;min-width:0}
.typhoon-row .typhoon-info table{font-size:.85rem}
.alert-item{padding:10px 0;border-bottom:1px dashed var(--line)}
.alert-item:last-child{border-bottom:none}
.report-text{white-space:pre-wrap;font-size:.85rem;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:10px;margin:8px 0 0}
@media(max-width:767px){.typhoon-row{flex-direction:column}.typhoon-row .map{max-width:100%;flex-basis:auto}}
.event-content{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px;overflow-x:auto}
.event-content h1{font-size:1.3rem}
.event-content h2{border-bottom:1px solid var(--line)}
.event-content blockquote{border-left:4px solid var(--accent);margin:12px 0;padding:4px 14px;background:var(--chip-bg)}
.event-content img{max-width:100%}
.archive-list{list-style:none;padding:0}
.archive-list li{padding:10px 0;border-bottom:1px solid var(--line)}
footer{background:var(--head-bg);color:#cfd8dc;padding:20px 0;font-size:.85rem;margin-top:40px}
footer .wrap{max-width:900px;margin:0 auto;padding:0 16px}
footer .footer-links{margin-top:8px;opacity:.85}
footer .footer-links a{color:inherit;text-decoration:none}
.agent-note{opacity:.8;font-size:.9rem}
.agent-md{display:inline-block;margin-top:6px;background:rgba(255,255,255,.07);padding:8px 12px;border-radius:6px;font-size:.78rem;line-height:1.6;white-space:pre-wrap;word-break:break-all}
.backlink{display:inline-block;margin-bottom:10px}
.scrim{display:none}
/* 平板與手機（<1024px）：側欄改為抽屜式 */
@media (max-width:1023px){
.layout{display:block}
.sidebar{position:fixed;left:0;top:0;bottom:0;width:280px;transform:translateX(-100%);transition:transform .25s ease;z-index:60;box-shadow:0 0 30px rgba(0,0,0,.45)}
.sidebar.open{transform:translateX(0)}
#nav-toggle{display:inline-flex}
.scrim{display:block;position:fixed;inset:0;background:rgba(0,0,0,.5);opacity:0;pointer-events:none;transition:opacity .25s;z-index:55}
.scrim.show{opacity:1;pointer-events:auto}
main.wrap{padding:12px}
section{margin:20px 0}
.card{padding:14px}
.t-time{white-space:normal}
}
@media print{
.sidebar,#scrim,.icon-btn{display:none}
.layout{display:block}
header.site,footer{background:none;color:#000}
.card,.event-content{border-color:#999;break-inside:avoid}
a::after{content:" (" attr(href) ")";font-size:.75em;color:#555}
}
"""

# inline JS：日夜主題切換（寫入 localStorage）+ 手機側欄開關
JS = """
(function(){
  var root = document.documentElement;
  var themeBtn = document.getElementById('theme-toggle');
  if (themeBtn) themeBtn.addEventListener('click', function(){
    var t = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    root.setAttribute('data-theme', t);
    try { localStorage.setItem('wtf-theme', t); } catch (e) {}
  });
  var sb = document.getElementById('sidebar'),
      sc = document.getElementById('scrim'),
      hb = document.getElementById('nav-toggle');
  function close(){ if(sb) sb.classList.remove('open'); if(sc) sc.classList.remove('show'); }
  if (hb) hb.addEventListener('click', function(){
    sb.classList.toggle('open'); sc.classList.toggle('show');
  });
  if (sc) sc.addEventListener('click', close);
  if (sb) sb.querySelectorAll('a').forEach(function(a){ a.addEventListener('click', close); });
})();
"""


def parse_front_matter(text: str):
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            fm = {}
            for line in text[3:end].strip().splitlines():
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                k, v = k.strip(), v.strip()
                if v.startswith("[") and v.endswith("]"):
                    fm[k] = [x.strip() for x in v[1:-1].split(",") if x.strip()]
                else:
                    fm[k] = v
            return fm, text[end + 4:].lstrip("\n")
    return {}, text


def dedupe_last_modified(body: str) -> str:
    """檔首只顯示最新一筆「最後修改：」。
    舊慣例是「每次修改新增一筆」，會使檔首堆疊多行並全數渲染到事件頁；
    此處只處理檔首連續的該類行（保留第一行＝最新），正文其餘位置不受影響。
    新慣例為原地更新單行（見 AGENTS.md），此函式僅為防線。"""
    lines = body.splitlines()
    block = 0
    while block < len(lines) and re.match(r"^\s*最後修改：", lines[block]):
        block += 1
    if block > 1:
        lines = [lines[0], *lines[block:]]
    return "\n".join(lines)


def extract_news_by_county(body: str):
    """解析「### XX災情新聞來源」章節的 markdown 連結，回傳 {縣名: [(標題, URL, 媒體), ...]}。
    標題與媒體相同時以連結文字為準；行格式：- [標題](URL) — 媒體名"""
    news = {}
    section = None
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("#"):
            title = s.lstrip("#").strip()
            section = title if title.endswith("新聞來源") else None
            if section:
                m = re.match(r"(.+?)災情?新聞來源", title)
                if m:
                    name = m.group(1)
                    c = next((x for x in COUNTIES if x in name), None)
                    section = c or ""
            continue
        if not section:
            continue
        m = re.match(r"\s*[-+]+\s*\[([^\]]+)\]\((https?://[^)\s]+)\)\s*(?:—|–|-)\s*([^\s\-–—][^—–-]*)$", s)
        if m:
            news.setdefault(section, []).append((m.group(1), m.group(2), m.group(3).strip()))
    return news


def extract_table_rows(body: str):
    """提取所有「日期時間|地點|類型|說明」表格的行，並記錄所在章節標題。"""
    rows = []
    section = ""
    county_section = ""  # 最近一個含縣名的標題（外層 ## 不會被 ### 蓋掉）
    lines = body.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if line.startswith("#"):
            section = line.lstrip("#").strip()
            if any(c in section for c in COUNTIES):
                county_section = section
            i += 1
            continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 4 and ("日期" in cells[0] or "時間" in cells[0]) and "地點" in cells[1]:
                i += 1
                while i < len(lines) and lines[i].strip().startswith("|"):
                    cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                    i += 1
                    if len(cells) < 4 or all(re.fullmatch(r":?-{2,}:?", c or "----") for c in cells):
                        continue
                    rows.append({"time": cells[0], "place": cells[1], "type": cells[2], "desc": cells[3],
                                "section": section, "county_section": county_section})
                continue
        i += 1
    return rows


def find_county(row):
    if "中國" in row["place"] or "中國" in row["section"]:
        return "中國大陸"
    for c in COUNTIES:
        if c in row.get("county_section", ""):
            return c
    for c in COUNTIES:
        if c in row["section"]:
            return c
    text = row["place"]
    for alias, county in COUNTY_ALIAS.items():
        if alias in text:
            return county
    for c in COUNTIES:
        if c in text:
            return c
    return None


def load_events():
    events = []
    for d in SRC_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.rglob("*.md")):
            text = p.read_text(encoding="utf-8")
            fm, body = parse_front_matter(text)
            if not fm:
                continue
            body = dedupe_last_modified(body)
            events.append({
                "path": p,
                "rel": ["events", *p.relative_to(ROOT).with_suffix(".html").parts],  # 磁碟路徑（原始中文）
                "url": ["events"] + [quote(s) for s in p.relative_to(ROOT).with_suffix(".html").parts],  # 網頁連結
                "name": fm.get("event", p.stem),
                "status": fm.get("status", "ended"),
                "severity": fm.get("severity", "green"),
                "counties": fm.get("counties", []),
                "period": fm.get("period", ""),
                "summary": fm.get("summary", ""),
                "sources": fm.get("sources", []),
                "mtime": p.stat().st_mtime,
                "rows": extract_table_rows(body),
                "news": extract_news_by_county(body),  # 先暫存，稍後掛到對應行
                "body": body,
            })
            for r in events[-1]["rows"]:
                c = find_county(r)
                if c in events[-1]["news"]:
                    r["news"] = events[-1]["news"][c]
    events.sort(key=lambda e: e["mtime"], reverse=True)
    return events


# 用 __X__ 佔位符 + replace，避免 CSS/JS 大括號與 format 衝突
PAGE_TMPL = """<!DOCTYPE html>
<html lang="__LANG__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="alternate icon" href="/assets/favicon.png">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<title>__TITLE_TAG__</title>
__SEO__
<style>__CSS__</style>
<script>/* 避免閃爍：先還原主題偏好再渲染 */(function(){var t=null;try{t=localStorage.getItem("wtf-theme")}catch(e){}if(t!=="light"&&t!=="dark")t="dark";document.documentElement.setAttribute("data-theme",t);})();</script>
</head>
<body id="top">
<div class="layout">
<aside class="sidebar" id="sidebar">
__NAV__
</aside>
<div class="scrim" id="scrim"></div>
<div class="page">
<header class="site">
<div class="site-bar">
<button id="nav-toggle" class="icon-btn" aria-label="開啟事件清單"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M3 6h18M3 12h18M3 18h18"/></svg></button>
<h1><a href="__HOME_LINK__" style="color:#fff;text-decoration:none">__TITLE__</a></h1>
<span class="lang-switch">__LANG_SWITCH__</span>
__GITHUB__
<button id="theme-toggle" class="icon-btn" aria-label="切換日夜主題">
<svg class="icon-sun" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="5"/><path d="M12 1v2m0 18v2M4.2 4.2l1.4 1.4m12.8 12.8 1.4 1.4M1 12h2m18 0h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4"/></svg>
<svg class="icon-moon" viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>
</button>
</div>
<div class="site-bar updated-bar"><span class="updated">__UPDATED__</span></div>
</header>
<main class="wrap">
__CONTENT__
</main>
<footer><div class="wrap">
__FOOTER__
</div></footer>
</div>
</div>
<script>__JS__</script>
</body>
</html>"""


def github_icon_html(lang):
    # 右上角 GitHub icon。GITHUB_URL 非空時為可點擊連結，並顯示。
    if GITHUB_URL:
        return (f'<a class="icon-btn" href="{GITHUB_URL}" target="_blank" rel="noopener" '
                f'title="GitHub" aria-label="GitHub">{GITHUB_ICON_SVG}</a>')
    return f'<span class="icon-btn" title="{t(lang, "github_pending")}" aria-label="GitHub">{GITHUB_ICON_SVG}</span>'


def lang_switch_html(lang, root_base):
    """語言切換：目前語言顯示實心標籤，其餘為連結（跳回該語言首頁）。

    ⚠️ 參數是 **root_base＝目前頁 → 網站根目錄**的前綴（不是 home_link）：舊版拿 home_link
    推「語言根」、再對非預設語言多上一層，在 ja 的非根頁（/ja/about/、/ja/events/…）會多上一層
    跳到網站根之外 → 斷鏈（§12 實測）。語言首頁位置固定是 `<root>/<lang>/index.html`
    （預設語言就在 `<root>/index.html`），所以用 root_base 組裝最直覺、對任何深度都正確。
    """
    items = []
    for l in LANGS:
        label = t(l, "lang_self")
        if l == lang:
            items.append(f'<span class="on">{label}</span>')
            continue
        href = root_base + ("index.html" if i18n.is_default(l) else f"{l}/index.html")
        items.append(f'<a href="{href}">{label}</a>')
    return "".join(items)


def build_nav(lang, events, home_link, base, current_url, groups):
    """左側事件導覽。base：從目前頁到根目錄的前綴（首頁為空字串）；
    groups：首頁「各縣市災情」的縣名集合（決定 side bar 二層清單的錨點是否有效）。"""
    parts = ['<nav>']
    cls = " nav-current" if current_url == "__home__" else ""
    parts.append(f'<a class="nav-item{cls}" href="{home_link}">{t(lang, "nav_home")}</a>')
    parts.append(f'<a class="nav-item" href="{base}map/index.html">{t(lang, "map_enter")}</a>')

    def item(e):
        cls = " nav-current" if current_url == "/".join(e["url"]) else ""
        return (f'<a class="nav-item{cls}" href="{base}{"/".join(e["url"])}">'
                f'<span class="dot dot-{e["severity"]}"></span><span>{e["name"]}</span></a>')

    def county_sublist(counties):
        """事件下二層縣市清單：有對應首頁區塊者為錨點連結，否則純文字。"""
        items = []
        for c in counties:
            if c in groups:
                href = f'{base}index.html#{quote(c, safe="")}'
                items.append(f'<a class="nav-item nav-subitem" href="{href}">{c}</a>')
            else:
                items.append(f'<span class="nav-item nav-subitem muted" title="{t(lang, "nav_no_county")}">{c}</span>')
        return f'<div class="nav-counties">{"".join(items)}</div>'

    active = [e for e in events if e["status"] == "active"]
    ended = [e for e in events if e["status"] != "active"]
    if active:
        parts.append(f'<div class="nav-group">{t(lang, "nav_active")}</div>')
        # 主 active 事件（與首頁 hero 一致）加二層收合的縣市清單
        if active[0].get("counties"):
            e = active[0]
            cls = " nav-current" if current_url == "/".join(e["url"]) else ""
            link = (f'<a class="nav-item{cls}" href="{base}{"/".join(e["url"])}">'
                    f'<span class="dot dot-{e["severity"]}"></span><span>{e["name"]}</span></a>')
            parts.append(f'<details class="nav-sub" open><summary><span class="caret" aria-hidden="true">▸</span>{link}</summary>'
                         f'{county_sublist(e["counties"])}</details>')
            parts += [item(x) for x in active[1:]]
        else:
            parts += [item(e) for e in active]
    if ended:
        parts.append(f'<div class="nav-group">{t(lang, "nav_ended")}</div>')
        parts += [item(e) for e in ended]
    parts.append('</nav>')
    return "".join(parts)


DESC_MAX = 155  # meta description 截斷上限（字元；SERP 約在 155–160 截斷，design/seo.md）


def render_page(lang, title, ts, home_link, nav_html, content,
                page_url=None, jsonld=None, og_type="website", root_base=None,
                desc=None):
    """page_url：本頁的絕對 URL（SITE_BASE 前綴）；有值時才產出 meta description /
    Open Graph / twitter card / canonical / robots directives / is-agentic site-type /
    JSON-LD（404 頁傳 None 不出）。

    ⚠️ **ja 頁的 page_url 一律傳 zh 對應頁的 URL（各語言共用同一個）→ canonical 集中到 zh**：
    本站內容不翻譯（事件正文與 CWA 資料全語言保留中文原文），ja 頁與 zh 頁是 near-duplicate，
    canonical 讓搜尋引擎只收 zh、不被自己搶排名。因此**不加 hreflang**（hreflang 指向非
    indexable 頁會與 canonical 矛盾而被忽略）。ja 要進 SERP 的先決條件是正文真翻譯，屆時才改
    自 canonical＋互標 hreflang（design/seo.md 有步驟）。

    ⚠️ `home_link`/`base` 指向**目前語言**的根（zh＝網站根、ja＝/ja/）；站層產物
    （llms.txt、sitemap.xml、robots.txt）只存在於網站根，ja 樹需多上一層 → 由 `root_base`
    傳入（§12：ja 首頁與 ja 事件頁的 llms.txt/sitemap.xml 各 404）。未傳時退回 base（zh 正確）。

    desc：自訂 meta description（事件頁傳事件 summary，由本函數截到 DESC_MAX）；未傳退回全站 meta_desc。
    """
    seo = []
    # 屬性值要轉義：事件 name／summary 來自 front matter，可能含 " 或 &
    title_att = html_mod.escape(title, quote=True)
    if page_url:
        d = (desc or t(lang, "meta_desc")).strip().replace("\n", " ")
        if len(d) > DESC_MAX:
            d = d[:DESC_MAX - 1].rstrip("，。；、,;：: 　") + "…"
        d = html_mod.escape(d, quote=True)
        seo += [f'<meta name="description" content="{d}">',
                f'<meta property="og:title" content="{title_att}">',
                f'<meta property="og:description" content="{d}">',
                f'<meta property="og:type" content="{og_type}">',
                f'<meta property="og:url" content="{page_url}">',
                f'<meta property="og:site_name" content="{html_mod.escape(t(lang, "site_name"), quote=True)}">',
                f'<meta property="og:locale" content="{t(lang, "og_locale")}">',
                f'<meta property="og:image" content="{SITE_BASE}/assets/og.png">',
                '<meta name="twitter:card" content="summary_large_image">',
                f'<meta name="twitter:title" content="{title_att}">',
                f'<meta name="twitter:description" content="{d}">',
                # Google 建議的 robots 預設值（允許大圖卡與最長摘要）
                '<meta name="robots" content="max-snippet:-1, max-image-preview:large, max-video-preview:-1">',
                f'<link rel="canonical" href="{page_url}">',
                '<meta name="is-agentic-site-type" content="content">']
        if jsonld is not None:
            seo.append('<script type="application/ld+json">'
                       + json.dumps(jsonld, ensure_ascii=False) + '</script>')
    base = home_link[:-len("index.html")] if home_link.endswith("index.html") else home_link
    rb = base if root_base is None else root_base   # rb = 到網站根（llms.txt／sitemap.xml 所在）
    footer = (f'<p>{t(lang, "footer")}</p>'
              f'<p class="footer-links">'
              f'<a href="{base}about/index.html">{t(lang, "footer_about")}</a>・'
              f'<a href="{base}contact/index.html">{t(lang, "footer_contact")}</a>・'
              f'<a href="{base}privacy/index.html">{t(lang, "footer_privacy")}</a>'
              f'｜<a href="{rb}llms.txt">llms.txt</a>・<a href="{rb}sitemap.xml">sitemap.xml</a>'
              f'</p>')
    page = PAGE_TMPL
    # ⚠️ 先換 __TITLE_TAG__（<title>，附站名後綴）再換 __TITLE__（h1／側欄用）。
    # 兩者不互吃（"__TITLE_TAG__" 不含 "__TITLE__" 子串），但順序寫死避免日後改錯。
    title_tag = title if page_url == SITE_BASE + "/" else f"{title}｜{t(lang, 'site_name')}"
    for k, v in (("__LANG__", lang), ("__TITLE_TAG__", title_tag), ("__TITLE__", title),
                 ("__HOME_LINK__", home_link),
                 ("__UPDATED__", t(lang, "updated", ts=ts)),
                 ("__LANG_SWITCH__", lang_switch_html(lang, rb)),
                 ("__GITHUB__", github_icon_html(lang)), ("__NAV__", nav_html),
                 ("__FOOTER__", footer), ("__SEO__", "\n".join(seo)),
                 ("__CSS__", CSS), ("__JS__", JS), ("__CONTENT__", content)):
        page = page.replace(k, v)
    return page


def badge(lang, sev):
    key, cls = SEV_KEY.get(sev, SEV_KEY["green"])
    return f'<span class="badge {cls}">{t(lang, key)}</span>'


def inline_html(text):
    """渲染表格單格內的行內 markdown（粗體、連結等）。"""
    h = markdown.markdown(text, extensions=["tables"])
    h = re.sub(r"^<p>", "", h)
    h = re.sub(r"</p>$", "", h)
    return h


def row_html(row):
    return (f'<li><span class="t-time">{inline_html(row["time"])}</span>｜{inline_html(row["place"])}｜'
            f'<span class="t-type">{inline_html(row["type"])}</span>｜{inline_html(row["desc"])}</li>')


def news_list_html(rows):
    """縣市卡內的新聞清單：由該縣所有災情行附帶的新聞合併去重（依 URL）。"""
    seen, items = set(), []
    for r in rows:
        for t, u, m in r.get("news", []):
            if u in seen:
                continue
            seen.add(u)
            items.append(f'<li><a href="{u}" target="_blank" rel="noopener">{inline_html(t)}</a> <span class="muted">— {m}</span></li>')
    return f'<ul class="news-list">{"".join(items)}</ul>' if items else ""


PINNED_BOTTOM = {"中國大陸": 1, "其他": 2}  # 這兩組固定在「各縣市災情」最底部
_CN_HOURS = (("凌晨", 4), ("清晨", 6), ("上午", 8), ("中午", 12), ("下午", 14),
             ("傍晚", 17), ("晚間", 20), ("夜間", 22))


def parse_row_time(s, fallback_mtime, year_hint=None, month_hint=None):
    """解析災情行的「日期時間」欄位 → datetime（只用於排序，不顯示）。
    常見格式：2026/7/10 05:30、2026/7/11、2026/7/11 下午、2026/7/12 凌晨4時、2026/7/24～25（取首日）。
    不帶年份的「M/D」依檔案路徑的 {YYYY}/{MM}/ 目錄推定年份（repo 慣例），
    跨年情境用月份差距修正：檔案在 12 月而日期在 1 月 → 下年度；反之 → 上年度。
    解析失敗時回退到事件檔 mtime（回傳值為 mtime 時由呼叫端計入 warning）。"""
    fallback = datetime.datetime.fromtimestamp(fallback_mtime)
    m = re.search(r"(20\d{2})/(\d{1,2})/(\d{1,2})", s or "")
    if not m:
        m = re.search(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", s or "")  # 不帶年份：M/D（取首日）
        if not m or not year_hint:
            return fallback
        year, month, day = year_hint, int(m.group(1)), int(m.group(2))
        if month_hint:
            if month - month_hint > 2:
                year -= 1      # 檔案在 02 月、日期為 12/30 → 上年度
            elif month_hint - month > 2:
                year += 1      # 檔案在 12 月、日期為 1/3 → 下年度
    else:
        year, month, day = (int(g) for g in m.groups())
    try:
        base = datetime.datetime(year, month, day)
    except ValueError:
        return fallback
    tm = re.search(r"(\d{1,2}):(\d{2})", s)
    if tm:
        try:
            return base + datetime.timedelta(hours=int(tm.group(1)), minutes=int(tm.group(2)))
        except ValueError:
            pass
    h = re.search(r"(\d{1,2})\s*時", s)  # 例：凌晨4時、下午3時
    if h:
        try:
            return base + datetime.timedelta(hours=int(h.group(1)))
        except ValueError:
            pass
    for word, hour in _CN_HOURS:
        if word in (s or ""):
            return base + datetime.timedelta(hours=hour)
    return base


def compute_groups(events):
    """跨事件依縣分組（最新 8 筆/縣）。回傳 {縣名: [(idx, ev, row), ...]}。

    排序規則：
    - 縣內：依該筆災情行的日期時間（parse_row_time；不帶年份者依檔案 {YYYY}/{MM}/ 路徑推定）倒序，最新在上；
    - 縣間：依該縣「最新一筆災情」的時間倒序——哪縣剛有新災情，哪縣就浮到最上；
    - 「中國大陸」「其他」固定在最底部（本站以台灣縣市與周圍島嶼為優先）。
    """
    by_county = {}
    no_year = []  # 不帶年份靠路徑推定的行（供 warning，確認推定無誤）
    for e in events:
        year_hint = month_hint = None
        for part in e["path"].parts:  # 目錄慣例：…/{YYYY}/{MM}/…
            if re.fullmatch(r"20\d{2}", part):
                year_hint = int(part)
            elif re.fullmatch(r"\d{1,2}", part) and 1 <= int(part) <= 12:
                month_hint = int(part)
        for idx, r in enumerate(e["rows"]):
            c = find_county(r) or "其他"
            rt = parse_row_time(r["time"], e["mtime"], year_hint, month_hint)
            if rt == datetime.datetime.fromtimestamp(e["mtime"]) and not re.search(r"20\d{2}", r["time"]):
                no_year.append((e["name"], r["time"]))
            r["rowtime"] = rt
            by_county.setdefault(c, []).append((idx, e, r))
    if no_year:
        print(f"warning: {len(no_year)} 筆災情行無法解析日期，排序回退到檔案修改時間（建議補上完整年份，如 2026/7/10 05:30）：")
        for name, tm in no_year[:10]:
            print(f"  - {name}｜{tm!r}")
    items = {c: sorted(lst, key=lambda x: (x[2]["rowtime"], x[1]["mtime"], x[0]), reverse=True)[:8]
             for c, lst in by_county.items()}

    def order_key(kv):
        c, lst = kv
        latest = max(r["rowtime"] for _, _, r in by_county[c])
        return (PINNED_BOTTOM.get(c, 0), -latest.timestamp(), c)

    return dict(sorted(items.items(), key=order_key))


def chip_html(lang, county, groups):
    """hero 縣市 chip：有對應區塊 → 錨點連結；無 → 純文字。"""
    if county in groups:
        return f'<a class="chip chip-link" href="#{quote(county, safe="")}" title="{t(lang, "chip_jump", county=county)}">{county}</a>'
    return f'<span class="chip" title="{t(lang, "nav_no_county")}">{county}</span>'


def risk_bar_html(lang, level, items, ts, stale):
    """首頁頂部「目前風險狀態列」：level/items 由 cwa.current_risk_level() 推導。"""
    cls = {"red": "risk-red", "yellow": "risk-yellow", "green": "risk-green",
           "neutral": "risk-neutral", "unknown": "risk-unknown"}[level]
    if level in ("red", "yellow", "neutral"):
        body = "<ul>" + "".join(f"<li>{t(lang, key, **params)}</li>" for _, key, params in items) + "</ul>"
    elif level == "green":
        body = f'<p style="margin:4px 0 0">{t(lang, "risk_none")}</p>'
    else:
        body = ""
    stale_note = f"　{t(lang, 'stale_tag', ts='、'.join(stale.values()))}" if stale else ""
    return f"""
<section class="risk-bar {cls}">
<div class="risk-label">{t(lang, f"risk_label_{level}")}</div>
{body}
<p class="meta">{t(lang, "risk_asof", ts=ts)}{stale_note}　<a href="map/index.html">{t(lang, "map_enter")}</a></p>
</section>"""


def build_home(lang, events, ts, groups, cwa_ctx, susp=None):
    active = [e for e in events if e["status"] == "active"]
    ended = [e for e in events if e["status"] != "active"]
    parts = []
    data, errors, stale, mode = cwa_ctx

    # 1. 目前風險狀態列：由 CWA 現況警報/特報推導（與事件歷史 severity 獨立，
    #    危險結束後不再顯示事件歷史紅）
    level, items = cwa.current_risk_level(lang, data, stale, mode)
    parts.append(risk_bar_html(lang, level, items, ts, stale))

    # 2. CWA 氣象總覽（現況資料來源，移至事件 hero 上方；build 時本機抓取，金鑰不出現在輸出）
    parts.append(cwa.cwa_section_html(lang, *cwa_ctx, has_active_event=bool(active), susp=susp))

    # 3. Hero：active 事件入口卡（中性卡；severity 徽章只在事件頁與封存清單顯示）
    if active:
        main_ev = active[0]
        latest = main_ev["rows"][-6:][::-1]
        chips = "".join(chip_html(lang, c, groups) for c in main_ev["counties"])
        src = "、".join(main_ev["sources"])
        parts.append(f"""
<section class="card hero">
<h2 style="border:none"><span class="chip">{t(lang, "status_active")}</span>　<a href="{'/'.join(main_ev['url'])}">{main_ev["name"]}</a></h2>
<p class="meta">{(t(lang, "hero_period", p=main_ev["period"]) + "　") if main_ev["period"] else ""}{t(lang, "hero_source", src=src)}</p>
<p>{main_ev["summary"]}</p>
<div class="chips">{chips}</div>
<h3 style="font-size:1rem;margin:14px 0 4px">{t(lang, "hero_latest")}</h3>
<ul class="timeline">{''.join(row_html(r) for r in latest) or f'<li class="muted">{t(lang, "hero_no_rows")}</li>'}</ul>
<a class="hero-cta" href="{'/'.join(main_ev['url'])}">{t(lang, "hero_cta")}</a>
</section>""")
        # 其他 active 事件
        for e in active[1:]:
            parts.append(f"""
<section class="card hero">
<h2 style="border:none"><span class="chip">{t(lang, "status_active")}</span>　<a href="{'/'.join(e['url'])}">{e["name"]}</a></h2>
<p>{e["summary"]}</p>
</section>""")
    else:
        parts.append(f'<section class="card hero"><h2 style="border:none;margin-top:0">{t(lang, "no_event_title")}</h2><p>{t(lang, "no_event_body")}</p></section>')

    # 4. 各縣市災情（跨事件，依縣分組，最新在最上；卡片帶 id 供錨點跳轉）
    if groups:
        blocks = []
        for county, lst in groups.items():
            rows_html = "".join(row_html(r) for _, _, r in lst)
            news_html = news_list_html([r for _, _, r in lst])
            blocks.append(f"""
<div class="card county-card" id="{quote(county, safe='')}" style="padding:12px 16px">
<h3 style="margin:4px 0;font-size:1rem">{county}　<span class="muted">（{t(lang, "county_latest", n=len(lst))}）</span>　<a href="#top" class="muted" style="float:right">{t(lang, "back_to_top")}</a></h3>
{news_html}
<ul class="timeline">{rows_html}</ul>
</div>""")
        parts.append(f'<section><h2>{t(lang, "county_section")}</h2>' + "".join(blocks) + "</section>")

    # 5. 過去事件封存（active / ended 均可瀏覽；保留 severity 徽章：歷史事件索引）
    if ended:
        lis = []
        for e in ended:
            lis.append(f"""<li>{badge(lang, e['severity'])}　<a href="{'/'.join(e['url'])}">{e["name"]}</a>
<span class="meta">{("（" + e["period"] + "）") if e["period"] else ""}</span><br><span class="meta">{e["summary"]}</span></li>""")
        parts.append(f'<section><h2>{t(lang, "archive_title")}</h2><ul class="archive-list">' + "".join(lis) + "</ul></section>")

    return "".join(parts)


def build_md_link_index(events):
    """§12 斷鏈修法 a：事件正文內的「來源 md 相對 .md 連結」→ 站內事件頁 URL。

    事件 md 互相引用用的是**倉儲內**的相對路徑（例：`../08/0828_西南風_南台灣後續淹水.md`、
    `../../颱風/2026/08/0818_18_沙德爾_SAUDEL.md`），build 後 public/ 只有 `events/…​.html`
    → 那些 .md 路徑不存在（實測 6 頁、各 1 條 404）。這裡建立「正規化來源路徑 → 事件頁 url」
    對照表，另有 basename 索引（撞名者標記不可用，不猜）。
    """
    by_path, by_name = {}, {}
    for e in events:
        src = "/".join(e["rel"][1:])                 # 不含 'events' 前綴，副檔名 .html
        for key in (src, src[: -len(".html")] + ".md"):
            by_path[key] = e["url"]
        name = src.rsplit("/", 1)[-1]
        for alt in (name, name[: -len(".html")] + ".md"):
            by_name[alt] = None if alt in by_name else e["url"]
    return by_path, by_name


MD_LINK_RE = re.compile(r'<a href="([^"]+?\.md)(?:#[^"]*)?">(.*?)</a>', re.S)


def fix_md_links(html, ev, base, index):
    """把 body 裡的 .md 連結改寫成站內事件頁；解析不到→拆成純文字（不留斷鏈）。

    候選解析順序：(1) 以來源 md 所在目錄為基準 (2) 以倉儲根為基準（兩慣例都接）。
    回傳 (html, 修正數, 無法解析數)。"""
    by_path, by_name = index
    cur_dir = "/".join(ev["rel"][1:-1])            # 目前事件的來源 md 目錄（不含 'events'）
    fixed = broken = 0

    def repl(m):
        nonlocal fixed, broken
        link = unquote(m.group(1))
        cands = {posixpath.normpath(posixpath.join(cur_dir, link)),
                 posixpath.normpath(link.lstrip("/"))}
        target = next((by_path[c] for c in cands if c in by_path), None)
        if target is None:
            name_hit = True
            target = by_name.get(link.rsplit("/", 1)[-1])
        else:
            name_hit = False
        if target is None:
            broken += 1
            print(f"[warning] 事件 {ev['name']} 正文內的 .md 連結無法對應事件頁，改純文字：{link}")
            return m.group(2)
        fixed += 1
        if name_hit:
            # 路徑候選都沒中、靠檔名才對應到 → 來源 md 的相對層級寫錯了（例：少寫一層 ../），
            # 仍能上線但印出來提醒（不改事件正文，AGENTS.md：僅結構錯誤可改既有內容）。
            print(f"[note] 事件 {ev['name']} 的 .md 連結層級不對（靠檔名兜底）：{link}")
        return f'<a href="{base}{"/".join(target)}">{m.group(2)}</a>'

    return MD_LINK_RE.sub(repl, html), fixed, broken


def build_event_page(lang, ev, ts, depth, md_index=None):
    home_link = "../" * depth + "index.html"
    body_html = markdown.markdown(ev["body"], extensions=["tables", "sane_lists"])
    if md_index is not None:
        body_html, _, _ = fix_md_links(body_html, ev, "../" * depth, md_index)
    chips = "".join(f'<span class="chip">{c}</span>' for c in ev["counties"])
    status = t(lang, "status_active" if ev["status"] == "active" else "status_ended")
    note = f'<p class="meta">{t(lang, "content_note")}</p>' if not i18n.is_default(lang) else ""
    content = f"""
<a class="backlink" href="{home_link}">{t(lang, "back_home")}</a>
<section class="card hero sev-{ev['severity']}" style="padding:12px 18px">
{badge(lang, ev['severity'])}　<span class="meta">{status}</span>
{note}
{"<div class='chips'>" + chips + '</div>' if chips else ''}
</section>
<div class="event-content">
{body_html}
</div>"""
    return content


SITE_BASE = "https://weather.avpclub.eu.org"


def event_seo_url(e):
    """事件頁的 SEO 絕對 URL（canonical／og:url／sitemap／JSON-LD 用）。⚠️ **去掉 `.html`**：
    Cloudflare Pages 會把 `*.html` 一律 308 到去擴展名的「乾淨 URL」（2026-12-13 測試站＋正式站
    實測），Google 收錄的是去擴展名後的 200 URL；sitemap/canonical 寫 `.html` 等於列舉轉址 URL，
    信號不穩、引擎會自己改寫。站內**內部連結**仍維持 `.html`（本機 `python -m http.server` 預覽與
    check_links.py 都靠真實 `.html` 檔；CF 上點擊會先吃一次 308，瀏覽器透明處理）——兩套不得混用
    （design/seo.md §1a）。ja 頁同规则：集中到 zh 的乾淨 URL。"""
    parts = e["url"]
    return SITE_BASE + "/" + "/".join(parts[:-1] + [re.sub(r"\.html$", "", parts[-1])])

TRUST_PAGES = [
    ("about", "about", "AboutPage"),
    ("contact", "contact", "ContactPage"),
    ("privacy", "privacy", "WebPage"),
]


def _paras(text):
    """多段文字 → <p>（段內單換行轉 <br>，供信任頁的條列式段落）。"""
    return "".join("<p>" + p.strip().replace("\n", "<br>") + "</p>"
                   for p in text.split("\n\n") if p.strip())


def home_jsonld():
    """首頁 JSON-LD：WebSite＋Organization（is-agentic 的 JSON-LD / Organization
    schema / Brand name 三項 check 一次解決）。"""
    return {"@context": "https://schema.org",
            "@graph": [
                {"@type": "WebSite", "name": t(DEFAULT_LANG, "site_name"),
                 "url": SITE_BASE + "/", "inLanguage": ["zh-Hant", "ja"],
                 "description": t(DEFAULT_LANG, "meta_desc")},
                {"@type": "Organization", "name": t(DEFAULT_LANG, "site_name"),
                 "url": SITE_BASE + "/", "sameAs": [GITHUB_URL],
                 "description": t(DEFAULT_LANG, "meta_desc"),
                 "contactPoint": {"@type": "ContactPoint", "contactType": "customer support",
                                  "url": GITHUB_URL + "/issues"},
                 "address": {"@type": "PostalAddress", "addressCountry": "TW"}},
            ]}


def event_jsonld(e):
    """事件頁 Article schema。datePublished 由 front matter period 的首個完整日期推導
    （事件起始日；無 period 或未帶年份時退回檔案 mtime），dateModified 用檔案 mtime
    （天氣事件屬強時效內容，Google 的 Article 日期信號看 dateModified）。"""
    tz8 = datetime.timezone(datetime.timedelta(hours=8))
    mod = datetime.datetime.fromtimestamp(e["mtime"], tz8).isoformat(timespec="seconds")
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", e.get("period") or "")
    pub = (f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else mod[:10])
    return {"@context": "https://schema.org", "@type": "Article",
            "headline": e["name"], "name": e["name"],
            "url": event_seo_url(e),
            "description": (e["summary"] or "")[:200],
            "image": [SITE_BASE + "/assets/og.png"],
            "datePublished": pub, "dateModified": mod,
            "inLanguage": "zh-Hant",
            "publisher": {"@type": "Organization", "name": t(DEFAULT_LANG, "site_name"),
                          "url": SITE_BASE + "/"},
            "isPartOf": {"@type": "WebSite", "url": SITE_BASE + "/"}}


def build_trust_pages(events, ts, groups):
    """信任錨點頁 /about/ /contact/ /privacy/（zh＋ja，各 ≥500 字；
    is-agentic 的 Trust anchor pages check 要求）。"""
    for lang in LANGS:
        outdir = OUT if i18n.is_default(lang) else OUT / lang
        prefix = "" if i18n.is_default(lang) else lang + "/"
        # ⚠️ 信任頁在 <prefix>/<slug>/index.html（深度 1／ja 深度 2）→ 側欄與 footer 需同深度的
        # 前綴。舊版傳 base="" 使其變成根目錄深度 → /about/ 頁上的 map、事件、llms.txt 連結全 404
        # （§12 實測：zh＋ja 共 ~98 條）。深度從 outdir/prefix 推，不寫死。
        base = "../" * (len(Path(prefix).parts) + 1)
        for slug, key, schema_type in TRUST_PAGES:
            nav = build_nav(lang, events, base + "index.html", base, f"__{slug}__", groups)
            content = (f'<article>'
                       f'<h1>{t(lang, key + "_title")}</h1>'
                       + _paras(t(lang, key + "_body"))
                       + f'<a class="backlink" href="{base}index.html">{t(lang, "back_home")}</a>'
                       '</article>')
            page_url = SITE_BASE + "/" + prefix + slug + "/"
            page = render_page(
                lang, t(lang, key + "_title"), ts, base + "index.html", nav, content,
                page_url=page_url,
                jsonld={"@context": "https://schema.org", "@type": schema_type,
                        "name": t(lang, key + "_title"), "url": page_url},
                root_base=base)
            p = outdir / slug / "index.html"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(page, encoding="utf-8")


def agents_md_text():
    """站對外的 AGENTS.md（供 AI agent 的 when-to-use/引用指引；is-agentic 的
    agent-instruction check 要求。與 repo 內的 AGENTS.md——給維護者的——不同）。"""
    return f"""# AGENTS.md — 供 AI agent 與自動化工具

網站：{t(DEFAULT_LANG, "site_title")}（{SITE_BASE}）
記錄台灣目前與歷史上發生的天氣事件（颱風、豪雨、低壓帶等）與各縣市災情的純靜態網站。

## 何時使用
- 查詢「台灣目前或近期正在發生的天氣事件」（颱風、豪雨、大雨特報、低壓帶、西南風水氣等）
- 各縣市災情（淹水、樹倒、落石、停電）、停班停課、交通影響
- 颱風警報／海上警報時程與 CWA 災害天氣特報

## 資料來源與即時性
- 本站為{i18n.interval_phrase()}自動 build 的快照，**非即時**。氣象資料（颱風軌跡、警報特報、雨量、風力）build 時取自 CWA Open Data API；颱風警報期間約每 3～6 小時更新一次。
- 引用時請註明頁首「產生時間」與該筆紀錄的時戳。緊急資訊（警報發布、停班停課、避難）請直接以 CWA 與各縣市政府最新公告為準。
- 內容為繁體中文；日文介面在 /ja/（事件正文仍為繁中原文）。

## 取用內容
- /llms.txt — 本站內容索引（事件清單、概述、結構與資料說明）
- /llms-full.txt — 全部事件全文
- 事件頁（/events/*.html）— 警報時程、災情紀錄、交通影響、防災作為
- /map/ — 災防告警地圖（CWA PWS 災防告警系統）
- /about/ /contact/ /privacy/ — 網站說明、聯絡方式、隱私說明

## 引用格式
- 引用災情請保留該筆的新聞來源連結（含媒體名稱與日期）
- 氣象數值請註明資料來源為 CWA Open Data API 及資料產生時間
- 授權：本站內容 CC BY-NC-SA 4.0（姓名標示、非商業性、相同方式分享）；CWA 資料以 CWA 官方條款為準
"""


def build_misc_files(events, ts, groups):
    """404 頁（各語言）＋ robots.txt ＋ sitemap.xml ＋ 站對外 AGENTS.md。

    404.html 是 Cloudflare Pages 的關鍵開關：專案沒有 top-level 404.html 時，
    Pages 視為 SPA，所有未匹配路徑回 index.html＋HTTP 200（soft-404，爬蟲無法
    偵測不存在頁面）；存在時自動以真正的 404 status 回傳它（見 CF 官方文件
    「Serving Pages / SPA rendering」）。ja/404.html 供 Pages 的「就近 404」查找。
    """
    tz8 = datetime.timezone(datetime.timedelta(hours=8))
    now = datetime.datetime.now(tz8)

    # --- 404 頁（各語言，沿用全站模板＋側欄導覽）---
    for lang in LANGS:
        if i18n.is_default(lang):
            base, outdir = "", OUT
        else:
            base, outdir = "../", OUT / lang
        outdir.mkdir(parents=True, exist_ok=True)
        nav = build_nav(lang, events, base + "index.html", base, "__notfound__", groups)
        # agent 指引：HTML 錨點（給人看）＋字面 markdown 語法（is-agentic 的
        # agent-friendly 404 滿分要求「short markdown body」）
        agent_md = (f"- [{t(lang, 'notfound_llms')}]({SITE_BASE}/llms.txt)\n"
                    f"- [{t(lang, 'notfound_sitemap')}]({SITE_BASE}/sitemap.xml)")
        content = (f'<h1>{t(lang, "notfound_title")}</h1>'
                   f'<p>{t(lang, "notfound_body")}</p>'
                   f'<p class="agent-note">{t(lang, "notfound_agent")}</p>'
                   f'<pre class="agent-md">{agent_md}</pre>'
                   f'<a class="backlink" href="{base}index.html">{t(lang, "back_home")}</a>')
        page = render_page(lang, t(lang, "notfound_title"), ts, base + "index.html", nav, content,
                           root_base=base)
        (outdir / "404.html").write_text(page, encoding="utf-8")

    # --- robots.txt（沒有 404.html 時它會被 SPA fallback 吃掉，故與 404 一同產出）---
    (OUT / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\nSitemap: " + SITE_BASE + "/sitemap.xml\n", encoding="utf-8")

    # --- .nojekyll（只在 GitHub Pages 鏡像上必需；鏡像 2026-11-07 起停推，但繼續產出此檔）---
    # gh-pages 是 orphan 分支直接 push（＝ Pages 的 branch 來源），GitHub 對 branch 來源會跑 Jekyll，
    # 而 Jekyll **忽略檔名以 `_` 開頭的檔/資料夾**。後果：`assets/tiles/_blank.png`（缺瓦片佔位底）
    # 在 lawlietr.github.io 上 404（CF 上 200）——舊的 `_ocean.png` 同樣一直 404，只在鏡像上沒發現。
    # 放一個空 .nojekyll 就關掉 Jekyll 處理，`public/` 原樣發佈。
    # ⚠️ 只有決定徹底不再重啟鏡像時才可拿掉（否則 `./build/deploy.sh --gh` 會重現 `_` 開頭資產 404）。
    (OUT / ".nojekyll").write_text("", encoding="utf-8")

    # --- 站對外 AGENTS.md（agent instruction：when-to-use/引用格式）---
    (OUT / "AGENTS.md").write_text(agents_md_text(), encoding="utf-8")

    # --- sitemap.xml（繁中頁：首頁＋地圖＋事件頁；ja 頁由站内連結發現）---
    def d(x: datetime.datetime) -> str:
        return x.strftime("%Y-%m-%d")
    urls = [(SITE_BASE + "/", d(now)), (SITE_BASE + "/map/", d(now))]
    for slug, _, _ in TRUST_PAGES:
        urls.append((SITE_BASE + "/" + slug + "/", d(now)))
        urls.append((SITE_BASE + "/ja/" + slug + "/", d(now)))
    for e in events:
        urls.append((event_seo_url(e),
                     d(datetime.datetime.fromtimestamp(e["mtime"], tz8))))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod in urls:
        xml.append(f"  <url><loc>{loc}</loc><lastmod>{lastmod}</lastmod></url>")
    xml.append("</urlset>")
    (OUT / "sitemap.xml").write_text("\n".join(xml) + "\n", encoding="utf-8")

    # --- og.png（OG 卡片圖；build/static/og.png 由 make_og_image.py 產生並 commit）---
    static_og = Path(__file__).resolve().parent / "static" / "og.png"
    if static_og.exists():
        (OUT / "assets").mkdir(parents=True, exist_ok=True)
        shutil.copy2(static_og, OUT / "assets" / "og.png")
    else:
        print("[warning] build/static/og.png 缺失——先跑 build/make_og_image.py（og:image 將 404）")

    # --- IndexNow 金鑰檔（design/seo.md）---
    # 金鑰不是秘密：IndexNow 協定就是把 key 公開在 https://<host>/<key>.txt，供服務驗證 ping 者
    # 對該域的擁有權；URL 本身全是公開頁。key 存 build/indexnow.json（commit、兩機共用同一把，
    # 不得在 build 中自行生成——兩機金鑰漂移會讓驗證檔與 ping 對不上）。
    key_file = Path(__file__).resolve().parent / "indexnow.json"
    if key_file.exists():
        try:
            ikey = json.loads(key_file.read_text(encoding="utf-8"))["key"]
            (OUT / f"{ikey}.txt").write_text(ikey + "\n", encoding="utf-8")
        except Exception as exc:
            print(f"[warning] indexnow.json 讀取失敗（{exc}）——跳過金鑰檔與部署後 ping")
    else:
        print("[warning] build/indexnow.json 不存在——IndexNow 金鑰檔與 ping 都會跳過")

    # --- 搜尋引擎站長驗證檔（design/seo.md）---
    # 放進 build/seo_root/ 的驗證檔（Google/Bing/Yandex 發的 HTML 檔）會被原樣複製到網站根。
    # 只收白名單前綴，避免誤放任意檔案上公開站（金鑰、備份等）。不支援 HTML <meta> 驗證：
    # 本站多頁多語，用檔案驗證（一次、站根、不碰模板）最穩。
    seo_root = Path(__file__).resolve().parent / "seo_root"
    if seo_root.is_dir():
        for p in seo_root.iterdir():
            if p.is_file() and p.name.startswith(("google", "yandex", "BingSiteAuth")):
                shutil.copy2(p, OUT / p.name)
                print(f"驗證檔已進站根：{p.name}")


def build_llms_files(events, ts, cwa_ctx):
    """產生 llms.txt（簡明索引＋目前風險狀態）與 llms-full.txt（事件全文），供 LLM 讀取本站內容。

    固定用繁中（default 語言路徑，即 public/ 根），因為事件正文皆為繁中原文。
    """
    base = SITE_BASE
    active = [e for e in events if e["status"] == "active"]
    ended = [e for e in events if e["status"] != "active"]
    sev = {"red": "🔴 重大", "yellow": "🟡 警戒", "green": "🟢 一般"}
    data, errors, stale, mode = cwa_ctx
    level, items = cwa.current_risk_level("zh-Hant", data, stale, mode)
    risk_label = t("zh-Hant", f"risk_label_{level}")
    risk_detail = "；".join(t("zh-Hant", k, **p) for _, k, p in items) or t("zh-Hant", "risk_none").rstrip("。")
    risk_line = (f"> 目前風險狀態（依 CWA 目前之警報與特報判斷，產生於 {ts}）："
                 f"{risk_label}——{risk_detail}。")

    def link(e):
        return f"{base}/{'/'.join(e['url'])}"

    def heading(e):
        status = "進行中" if e["status"] == "active" else "已結束"
        return f"### {e['name']}（{status}・{sev.get(e['severity'], e['severity'])}）\n"

    # --- llms.txt：索引 ---
    lines = ["# 台灣天氣與災情總覽",
             "",
             f"> 記錄台灣目前與歷史上發生的颱風、低壓帶、豪雨等天氣事件與各縣市災情的純靜態網站。"
             f"氣象資料來源為中央氣象署（CWA）Open Data API，災情來源為各縣市政府公告與新聞媒體。"
             f"產生時間：{ts}。繁中為預設語言；`/ja/` 為日文介面（事件正文仍為繁中原文）。",
             "",
             risk_line,
             "",
             "## 網站結構",
             "",
             f"- [首頁（氣象彙整＋各縣市災情總覽）]({base}/index.html)",
             f"- [災防告警地圖（目前生效 CWA 災防告警區域；離線 Leaflet 地圖，{i18n.interval_phrase()}更新）]({base}/map/index.html)",
             f"- [日文介面（UI 為日文，事件正文為繁中原文）]({base}/ja/index.html)",
             "",
             "- 所有事件列表（含已結束）見首頁側邊欄，本檔下方亦分列進行中／已結束。",
             "",
             "## 進行中的事件", ""]
    if active:
        for e in active:
            lines += [f"- [{e['name']}]({link(e)})（{sev.get(e['severity'], e['severity'])}）"]
    else:
        lines.append("- （目前無進行中的事件）")
    lines += ["", "## 已結束的事件", ""]
    if ended:
        for e in ended:
            lines.append(f"- [{e['name']}]({link(e)})（{sev.get(e['severity'], e['severity'])}）")
    else:
        lines.append("- （尚無）")
    lines += ["",
              "## 資料說明",
              "",
              "- 每筆災情均附新聞來源與連結，並標注時間戳（格式：`YYYY/M/D HH:MM`）。",
              "- 災害分級：🔴 重大／🟡 警戒／🟢 一般。",
              "- 首頁的颱風軌跡、警報特報、雨量 TOP-10 等氣象資料由 build 時自 CWA API 抓取，非即時。",
              "- 完整事件全文另見 `llms-full.txt`（同一網址下）；完整頁面清單見 `/sitemap.xml`；agent 使用指引見 `/AGENTS.md`。",
              "",
              "## 使用指引（供 AI agent／自動化工具）",
              "",
              "- 何時使用：查詢「台灣目前或近期正在發生的天氣事件」（颱風、豪雨、低壓帶等）與各縣市災情、停班停課、交通影響時，以本站為彙整入口。",
              f"- 即時性：本站為{i18n.interval_phrase()}自動 build 的快照，**非即時**；引用時請註明頁首「產生時間」與該筆紀錄的時戳。",
              "- 引用方式：引用災情請保留該筆的新聞來源連結；氣象數值請註明資料來源為 CWA Open Data API 及資料產生時間。",
              "- 內容範圍：本檔為索引；全部事件全文見 `llms-full.txt`；事件頁含警報時程、災情紀錄、交通影響、防災作為等完整章節。",
              "- 官方資訊：停班停課、警報發布、避難等官方決定，以 CWA 與各縣市政府公告為準，本站僅為彙整。",
              "",
              "## 授權",
              "",
              "- 本內容（災情紀錄與彙整，含本檔）：CC BY-NC-SA 4.0（創用 CC 姓名標示-非商業性-相同方式分享 4.0 國際）——"
              "可自由分享與調修，但須註明出處、不得商用、衍生作品須以相同授權釋出。",
              "- 程式碼：GNU AGPLv3。",
              "- 源自中央氣象署（CWA）Open Data API 的氣象資料以 CWA 官方條款為準。",
              ""]
    (OUT / "llms.txt").write_text("\n".join(lines), encoding="utf-8")

    # --- llms-full.txt：全文 ---
    full = ["# 台灣天氣與災情總覽（llms-full.txt）",
            "",
            f"產生時間：{ts}。本檔含全部事件的完整內容（繁中原文）。",
            "",
            "---", ""]
    for e in events:
        full += [heading(e),
                 f"- 網頁：{link(e)}", "- 範圍：" + ("、".join(e["counties"]) or "未指定"),
                 f"- 期間：{e['period']}", "- 摘要：" + e["summary"], ""]
        full += ["### 內容", "", e["body"].rstrip(), "", "---", ""]
    (OUT / "llms-full.txt").write_text("\n".join(full), encoding="utf-8")


def main():
    if OUT.exists():
        for p in OUT.rglob("*"):
            if p.is_file():
                p.unlink()
    OUT.mkdir(parents=True, exist_ok=True)
    # 固定使用台灣時間（UTC+8），不依賴執行 build 機器的本地時區
    # （任何非 UTC+8 的執行環境都會差好幾小時；現行只有本機 cron 與手動部署，皆為 Asia/Taipei）。
    ts = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y/%-m/%-d %H:%M")
    events = load_events()
    if not events:
        sys.exit("找不到任何含 front matter 的事件檔案")
    groups = compute_groups(events)
    md_index = build_md_link_index(events)   # §12：事件正文互連的 .md → 事件頁
    cwa_ctx = cwa.load_snapshot()
    # 停班停課（DGPA CAP feed）：best-effort——feed 抓不到 → susp=None（卡不顯示）
    # 不中斷 build（同 cbph/RSS 慣例；單筆 CAP 失敗在 dgpa.fetch 內部已跳過）。
    try:
        susp = dgpa.fetch()
        print(f"DGPA 停班停課 feed：{len(susp[0])} 筆（目前相關：{sum(1 for e in susp[0] if dgpa.is_current(e))}）")
    except Exception as exc:
        print(f"warning: DGPA 停班停課 feed 抓取失敗，卡不顯示：{exc}")
        susp = None

    for lang in LANGS:
        outdir = OUT if i18n.is_default(lang) else OUT / lang
        outdir.mkdir(parents=True, exist_ok=True)
        home = render_page(lang, t(lang, "site_title"), ts, "index.html",
                           build_nav(lang, events, "index.html", "", "__home__", groups),
                           build_home(lang, events, ts, groups, cwa_ctx, susp),
                           page_url=SITE_BASE + "/", jsonld=home_jsonld(),
                           root_base="" if i18n.is_default(lang) else "../")
        (outdir / "index.html").write_text(home, encoding="utf-8")

        for e in events:
            depth = len(e["rel"]) - 1  # 檔案所在目錄層數（對**本語言根**）
            base = "../" * depth
            # 到網站根：ja 樹多一層（llms.txt／sitemap.xml 只在網站根）
            root_base = "../" * (depth + (0 if i18n.is_default(lang) else 1))
            page = render_page(lang, e["name"], ts, base + "index.html",
                               build_nav(lang, events, base + "index.html", base, "/".join(e["url"]), groups),
                               build_event_page(lang, e, ts, depth, md_index),
                               page_url=event_seo_url(e),
                               jsonld=event_jsonld(e), og_type="article",
                               desc=e["summary"],
                               root_base=root_base)
            out_path = outdir.joinpath(*e["rel"])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(page, encoding="utf-8")

    build_llms_files(events, ts, cwa_ctx)
    build_trust_pages(events, ts, groups)
    build_misc_files(events, ts, groups)

    # 地圖紅警（design/map.md）：cbph 災防告警 → build/map.geo.json（build 中間檔，gitignore）。
    # 容錯：單類抓取失敗記 warning（cbph 內部已印）＋寫入 map.geo.json 的 warnings 欄、
    # 不中斷 build（沿用 RSS 守則）。
    build_dir = Path(__file__).resolve().parent
    n_alerts, _cbph_warnings = cbph.build_map_geojson(build_dir / "map.geo.json")

    # 觀測層（design/map.md 執行順序 4a）：雨量站（超閾值上色點 ＋ 未超閾值淡色底點）
    # → 併入 map.geo.json。
    # 容錯獨立於 cbph：失敗只跳該層、不中斷 build（沿用 RSS 守則）。
    try:
        geo = json.loads((build_dir / "map.geo.json").read_text(encoding="utf-8"))
        rain_pts = cwa.fetch_rain_points()
        geo["features"] = geo.get("features", []) + rain_pts
        (build_dir / "map.geo.json").write_text(
            json.dumps(geo, ensure_ascii=False, indent=1), encoding="utf-8")
        _below = sum(1 for f in rain_pts if f["properties"].get("below"))
        print(f"map 雨量站層：超閾值 {len(rain_pts) - _below} 站／未超閾值淡點 {_below} 站"
              f"（共 {len(rain_pts)}，全 CWA 網絡）")
    except Exception as e:
        print(f"[warning] map 雨量站層：{e} — 跳過該層")

    # 觀測層（design/map.md 執行順序 4b）：活動氣旋的觀測／預報軌跡＋風圈 → 併入 map.geo.json。
    # 資料直接取 cwa_ctx（load_snapshot 已抓 W-C0034-005）→ **不额外打 API**；失敗只跳該層。
    try:
        geo = json.loads((build_dir / "map.geo.json").read_text(encoding="utf-8"))
        ty_feats = cwa.typhoon_map_features((cwa_ctx[0] or {}).get("typhoons") or [])
        geo["features"] = geo.get("features", []) + ty_feats
        (build_dir / "map.geo.json").write_text(
            json.dumps(geo, ensure_ascii=False, indent=1), encoding="utf-8")
        _names = sorted({f["properties"]["name"] for f in ty_feats if f["properties"].get("name")})
        print(f"map 颱風軌跡層：{len(_names)} 個氣旋／{len(ty_feats)} 個圖元"
              + (f"（{'、'.join(_names)}）" if _names else "（目前無活動氣旋）"))
    except Exception as e:
        print(f"[warning] map 颱風軌跡層：{e} — 跳過該層")

    # 地圖紅警（design/map.md 執行順序 3）：/map/ 獨立頁＋離線瓦片＋自託 Leaflet。
    # 全部容錯不中斷：瓦片缺 → 空白底；Leaflet/靜態檔缺失 → 地圖頁退化（noscript 清單仍在）。
    geo_path = build_dir / "map.geo.json"
    if geo_path.exists():
        fc = json.loads(geo_path.read_text(encoding="utf-8"))
        try:
            n_tiles, n_fetched, n_cached, n_failed = tiles_mod.fetch_tiles(
                build_dir / "_tile_cache", OUT / "assets", warnings=fc["warnings"])
            print(f"map tiles：{n_tiles} 張（本次抓 {n_fetched}、快取 {n_cached}、失敗 {n_failed}）")
        except Exception as e:
            print(f"[warning] map tiles: 抓取失敗（{e}）— 地圖缺處顯示空白底")
        try:
            static = build_dir / "static"
            for p in static.rglob("*"):
                if p.is_file():
                    dest = OUT / "assets" / p.relative_to(static)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dest)
            map_page.build(OUT, fc, events, site_base=SITE_BASE)
        except Exception as e:
            print(f"[warning] /map/ 頁產出失敗（{e}）— 不中斷 build")
    else:
        print("[warning] map.geo.json 不存在，跳過 /map/ 頁")

    mode = cwa_ctx[3]
    src_note = {"live": "CWA live", "partial": "CWA partial（含舊資料）", "cache": "CWA 快取", "none": "CWA 無法取得"}[mode]
    risk, _ = cwa.current_risk_level("zh-Hant", cwa_ctx[0], cwa_ctx[2], mode)
    print(f"build 完成：{len(events)} 個事件（active {sum(1 for e in events if e['status']=='active')} / ended {sum(1 for e in events if e['status']!='active')}）｜{src_note}｜目前風險：{risk}｜llms.txt + llms-full.txt + 404/robots/sitemap 已產生｜map.geo.json：{n_alerts} 筆生效告警｜/map/ 已產出")
    print(f"輸出：{OUT}")
    print(f"預覽：cd {OUT} && python3 -m http.server 8080")


if __name__ == "__main__":
    main()
