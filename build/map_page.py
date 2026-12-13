"""災防告警地圖 /map/ 獨立頁（design/map.md 執行順序 3）。

設計（2026/9/1 定案）：
- Leaflet 只在此頁載入（自託 build/static/leaflet/、無 CDN）；首頁維持零 JS
  ＋現有靜態 SVG 軌跡圖，只加「查看地圖」入口。
- 離線自駕（硬需求）：瓦片為 build 時抓取之本地檔（見 tiles.py），
  Leaflet 指向 public/assets/tiles/ → 前端零外部請求。
- 佈局：全幅地圖（預設全台視角 z8）＋右側欄（行動版 bottom sheet）：
  點擊詳情卡＋圖例＋圖層開關＋「產生時間」（快照標示必顯示）。
- 資料：build/map.geo.json（cbph 災防告警 polygon 快照＋雨量站觀測點 Point，
  build 時由 cbph.py＋cwa.fetch_rain_points() 先寫）；此模組只渲染、不新增抓取。
  顏色/等級閾值邏輯在 build 端，前端只負責渲染。
- 無 JS fallback：靜態告警清單＋回總覽連結（靜態 SVG 總覽在首頁）。
- 瓦片署名義務：頁尾必顯示「© OpenStreetMap contributors」（瓦片來源 OSM 德國社群 server tile.openstreetmap.de，2026/9/2 起；官方 server 對本機 IP 假 200 封鎖，見 tiles.py 註）。
"""
import json
from pathlib import Path

from i18n import t, LANGS, is_default
from cbph import TYPES  # slug → (中文名, 配色)，與 cbph UI 一致
from cwa import TYPHOON_COLORS  # 颱風圖元色（寫進 map.geo.json 的 properties.color）
# ⚠️ 地圖視野常數的單一事實來源在 `build/tiles.py`（離線瓦片的 per-zoom bbox 由 maxBounds
# 推導，兩邊必須同步）——不在本檔重建座標，否則又會出現「maxBounds 比瓦片寬」的漂移
# （§2-7 的成因：舊 maxBounds 東界 123.6°E 超出舊瓦片東界 122°E → 右側 2.9° 無底圖）。
from tiles import (MAP_CENTER, MAP_ZOOM, MAP_MAX_BOUNDS, BLANK_TILE_NAME, OCEAN_CSS)
from taiwan_geo import FALLBACK_LAND  # §2-7c 陸地兜底層（範圍由 tiles 視野推導）

# ⚠️ 雨量點樣式的「怎麼畫」單一來源（§2-4a-follow）。“畫多大、什幀顏色”在
# `cwa.RAIN_LEVELS`（進 map.geo.json 的 properties.color/radius），本 dict 只管
# 形狀/描邊/填充等「怎麼畫」，外加圖例要跟著形狀走。兩邊都不得在 JS 或圖例裡再寫死 hex
# （舊版圖例硬編碼 #dc2626/#ea580c/#f59e0b 三份、跟 cwa.RAIN_LEVELS 完会漂移）。
# shape: circle（現行外觀）| ring（空心粗環）| pin（水滴 divIcon，形狀編碼不靠色相）
RAIN_STYLE = {
    "shape": "circle",
    "weight": 3,          # 描邊（halo）粗細 px——§2-4a-follow B3 定案：3px 白環，淺陸地/淡海都跳
    "stroke": "#fff",     # 描邊色
    "fill": 0.95,         # fillOpacity
    "hit_min": 14,        # 手機可點度： invisible 命中圈最小半徑 px（§2-4a-follow：先留，影響體驗再調）
    # 未超閾值測站的淡色底點（顏色/半徑在 cwa.RAIN_BELOW，這裡只管怎麼畫）：
    # 小、淡、白環 1px；命中圈也縮小——淡點有 400+ 個，命中圈太大會吃掉告警 polygon 的點擊
    "below_weight": 1,
    "below_fill": 0.45,
    "below_hit": 11,
    # 半徑隨縮放（2026-10-26 使用者改口：固定 px 在 z11 點還是一樣小、命中圈也一樣小、
    # 點不中）。兩個係數分開：**可見點溫和放大**（1.2/級）、**命中圈快速放大**（1.6/級）。
    # 理由：完全地理固定是 2.0/級 → z11 點變 4 倍大、1314 個淡點會變成一片灰碟蓋住底圖
    #（實測過、已改）；但命中圈要大才點得中。上限 max_radius/max_hit 收斂 z11。
    # base ＝ RAIN_LEVELS/RAIN_BELOW 的半徑（即 z8 的值）。
    "dot_zoom_factor": 1.2,
    "hit_zoom_factor": 1.6,
    "zoom_ref": MAP_ZOOM,     # z8 ＝ 設計基準
    "max_radius": 22,         # 可見點上限 px（半徑）
    "max_hit": 30,            # 命中圈上限 px（半徑）→ z11 直徑 60px，手機拇指夠用
}

# ⚠️ 兜底陸地層樣式的單一來源（§2-7c）。用**字面 hex** 而非 var(--land)：本檔已有的教訓
#   （RAIN_STYLE 註解）＝ Leaflet 把 color/fillColor 寫進 SVG 顯示屬性，`var()` 在部分
#   瀏覽器不生效。顏色取 OSM standard 陸地色系（#f2efe9）——瓦片本身不隨主題變色，
#   所以兜底陸地兩主題同色（與 §2-7a 海色同一理由）。
LAND_STYLE = {
    "fill": "#f2efe9",   # 陸地填色（OSM standard land 同色系）
    "edge": "#d6ccbc",   # 海岸線描邊（比填色暗一點，低縮放才讀得出輪廓）
    "weight": 1,         # 描邊粗細 px
}

# ⚠️ 颱風軌跡／風圈的「怎麼畫」單一來源（§2-4b，design/map.md）。**顏色不在這裡**——
#   在 `cwa.TYPHOON_COLORS`，build 時寫進每個 feature 的 properties.color（與雨量層同一分工：
#   顏色在 build 端、形狀在本檔），兩邊都不写第二份 hex。
# 白描邊（casing）是必要的：軌跡線會畫在 cbph 告警 polygon（fillOpacity .35）與瓦片上，
# 3px 細線沒有底襯時會被 polygon 的填色吃掉（2026-10-27 真瀏覽器比對過）。白襯設
# interactive:false，不搶 polygon／測站點的點擊。
TYPHOON_STYLE = {
    "weight": 3,             # 軌跡線 px
    "casing": 7,             # 白襯總寬 px（比線寬 4，兩側各露 2px）
    "casing_opacity": 0.75,
    "fc_dash": "9 7",        # 預報＝虛線（與事件頁 SVG 同一語意：實線已走、虛線預測）
    "ring_weight": 2,
    "ring_dash": "6 6",      # 風圈一律虛線（與實心填色的告警 polygon 區隔）
    "ring_fill": 0.06,       # 圈內極淡填色：只提示範圍，不搶告警 polygon 的視覺
    "dot_obs": 4,            # 過往觀測點
    "dot_obs_latest": 8,     # 最新觀測點（風圈中心）
    "dot_fc": 5,             # 預報點（空心＝「未來」）
    "halo": 2,               # 點白環 px
    "hit_pad": 6,            # 中心點的透明命中圈額外半徑 px（手機拇指）
}


def _rain_legend_item(color):
    """圖例小色塊的樣式：形狀要跟實際渲染一致（ring→空心、pin→三角）。"""
    sh = RAIN_STYLE["shape"]
    if sh == "ring":
        return (f'background:#fff;border:{max(2, RAIN_STYLE["weight"] + 1)}px solid {color};'
                f'border-radius:50%')
    if sh == "pin":
        return (f'background:{color};border-radius:50% 50% 50% 0%;'
                f'transform:rotate(-45deg);border:1px solid {RAIN_STYLE["stroke"]}')
    return f'background:{color};border-radius:50%'

# 地圖視野：MAP_CENTER [23.7,121.3]、MAP_ZOOM 8、MAP_MAX_BOUNDS [[20.7,118.3],[26.7,124.3]]
# ——皆由 tiles.py import（不在此定義；§2-7）。不變項：MAP_MAX_BOUNDS 中心恆等於 MAP_CENTER
#（Leaflet 1.9.4 setView 對 maxBounds clamp：視口寬於 bounds 經度跨度時會把整個視口對齊
#  bounds 中心；2026/9/16 實測舊 bounds 中心 120.05 曾導致開圖偏西 0.9°）。

THEME_VARS = """
:root{--red:#ef5350;--yellow:#ffb300;--green:#66bb6a;
--bg:#14181c;--card:#1d242c;--line:#2f3944;--ink:#e4e8ec;--muted:#98a3af;
--accent:#64b5f6;--chip-bg:#2a333e;--side-bg:#0f1317;--head-bg:#0c0f12;
--sea:@SEA@;  /* §2-7：缺瓦片處的容器底色＝OSM standard 海洋色（OSM 瓦片不隨主題變色→dark 同色）；
             值由 tiles.OCEAN_CSS 注入（下方 replace），不得在此寫死 hex——會與 tiles.OCEAN_RGB 漂移 */
color-scheme:dark;}
/* 與 site.py 主題變數同步（子集：本頁未用 risk-bg/table-head/ph-*）；
   site.py 改主題色時須一併更新此處（2026/9/16 曾遺漏淡黃舊版）。 */
:root[data-theme="light"]{--red:#c62828;--yellow:#ef8f00;--green:#2e7d32;
--bg:#f9f3eb;--card:#fcfaf7;--line:#d1b594;--ink:#3b2816;--muted:#76614c;
--accent:#a35200;--chip-bg:#f2e4d4;--side-bg:#f5eee5;--head-bg:#342214;
--sea:@SEA@;
color-scheme:light;}
"""
# 海色只定義一次（單一事實來源＝tiles.OCEAN_RGB → OCEAN_CSS）：上面兩個 @SEA@ 在此一次代換
THEME_VARS = THEME_VARS.replace("@SEA@", OCEAN_CSS)

MAP_CSS = THEME_VARS + """
*{box-sizing:border-box}
body.map-page{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Noto Sans TC","PingFang TC","Microsoft JhengHei","Hiragino Sans","Noto Sans JP","Yu Gothic","Meiryo",sans-serif;color:var(--ink);background:var(--bg);line-height:1.7;font-size:16px}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
.muted{color:var(--muted)}
header.site{background:var(--head-bg);color:#fff;padding:8px 0;position:sticky;top:0;z-index:40}
.site-bar{max-width:none;margin:0;padding:2px 14px;display:flex;align-items:center;gap:10px}
.site-bar h1{font-size:1.05rem;margin:0;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.backlink{color:#b0bec5;white-space:nowrap;flex:none}
.updated{color:#b0bec5;font-size:.78rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:none}
.map-wrap{display:grid;grid-template-columns:minmax(0,1fr) 340px;flex:1 1 auto;min-height:0}
/* isolation:isolate（2026/9/17）：把 Leaflet 內部 pane（z-index 100–1000）封進 #map 自己的
   堆疊上下文。否則 .leaflet-container 不形成堆疊上下文、pane 直接與 root 競爭，
   sticky header（z-40）與行動版 bottom sheet（z-50）會被地圖蓋住。 */
#map{isolation:isolate;min-height:320px;background:var(--sea)}  /* §2-7：海色底，缺瓦片處不再是紙色 */
/* 桌面鎖死視口：header＋地圖（彈性）＋footer 填滿一屏、頁面不捲動
   （取代舊的 height:calc(100vh - 49px) magic number） */
@media(min-width:768px){
html,body.map-page{height:100%;overflow:hidden}
body.map-page{display:flex;flex-direction:column}
}
.leaflet-container{background:var(--sea);font:inherit}
.map-panel{background:var(--card);border-left:1px solid var(--line);overflow-y:auto}
.panel-tab{display:none}
.panel-body{padding:14px 16px}
.map-updated{font-size:.85rem;color:var(--muted);margin:0 0 10px}
.map-warn{background:var(--chip-bg);border:1px solid var(--yellow);border-radius:8px;padding:8px 12px;margin:8px 0;font-size:.85rem}
.map-panel h3{font-size:.95rem;border-bottom:1px solid var(--line);padding-bottom:4px;margin:18px 0 8px}
.layer{display:flex;align-items:center;gap:8px;padding:5px 2px;font-size:.9rem;cursor:pointer}
.layer input{accent-color:var(--accent);width:16px;height:16px;margin:0}
.swatch{width:14px;height:14px;border-radius:3px;flex:none}
.swatch.round{border-radius:50%}
.rain-legend{margin:2px 0 6px 24px;font-size:.8rem;color:var(--muted);line-height:1.9}
.rain-legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}
/* §2-4b：氣旋在底圖視野外時的提示列（否則圖層看起來是「空的」，使用者分不清
   「沒有颱風」與「有颱風但在視野外」——與雨量層的淡點同一目的） */
.map-ty-outside{background:var(--chip-bg);border-left:3px solid var(--accent);border-radius:6px;
padding:8px 10px;margin:8px 0;font-size:.85rem;line-height:1.6}
.map-ty-outside .muted{font-size:.8rem}
.rain-pin{background:transparent;border:none}   /* pin 形狀的 divIcon：去掉 Leaflet 預設白框 */
.layer .cnt{margin-left:auto;color:var(--muted);font-size:.85rem}
.layer .offhint{color:var(--muted);font-size:.78rem;font-weight:400}
/* §2-4a-followup2（2026-11-14）：0 站時的資訊列（沒有 checkbox，因為無東西可切換） */
.layer.noinput{cursor:default}
.swatch.round.empty{background:transparent;border:2px solid currentColor}
.rain-note{margin:0 0 6px 24px;font-size:.78rem;color:var(--muted);line-height:1.5}
.map-detail{font-size:.9rem}
.map-detail .dl{margin:8px 0}
.map-detail .dt{color:var(--muted);font-size:.8rem;margin-bottom:1px}
.map-detail .dd{white-space:pre-wrap;word-break:break-word}
.map-detail .dd-src{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px 10px;font-size:.85rem}
.map-detail ul{list-style:none;padding:0;margin:4px 0}
.map-detail li{padding:3px 0}
.map-detail .type-head{display:flex;align-items:center;gap:8px;font-weight:700;font-size:1rem}
.map-noscript{padding:20px;font-size:.95rem}
.map-noscript ul{padding-left:18px}
footer.map-foot{background:var(--head-bg);color:#90a4ae;padding:8px 14px;font-size:.78rem}
/* 行動版（<768px）：右側欄改為 bottom sheet */
@media(max-width:767px){
.map-wrap{display:block;height:auto;flex:none}
#map{height:62vh;min-height:320px}
.map-panel{position:fixed;left:0;right:0;bottom:0;z-index:50;border-left:none;border-top:2px solid var(--line);
border-radius:14px 14px 0 0;max-height:70vh;transform:translateY(calc(100% - 46px));transition:transform .25s ease;box-shadow:0 -6px 24px rgba(0,0,0,.35)}
.map-panel.open{transform:translateY(0)}
.panel-tab{display:flex;align-items:center;gap:8px;width:100%;padding:11px 14px;background:none;border:none;
color:var(--ink);font:inherit;font-weight:700;cursor:pointer}
.panel-tab .updated{margin-left:auto;flex:0 1 auto;min-width:0;max-width:62%}
/* 2026/9/17：左側告警數 span 不可折行（舊版被右側「產生時間」長串壓到 min-content、
   一 CJK 字一行）；右側縮得動＋ellipsis */
.panel-tab>span:first-child{white-space:nowrap;flex:none}
#panel-close{display:inline-flex;background:none;border:none;color:var(--muted);font-size:1rem;cursor:pointer;padding:4px}
.panel-body{padding-bottom:24px}
}
"""


def _json_embed(obj):
    """JSON 嵌入 <script type="application/json">：轉義 </ 防止提前閉合。"""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def _events_for_counties(events, counties):
    """本 repo 與該告警影響縣市相關的事件（front matter counties 交集），最新 5 筆。"""
    hits = [e for e in events if any(c in counties for c in e.get("counties", []))]
    hits.sort(key=lambda e: e["mtime"], reverse=True)
    return [{"name": e["name"], "url": "/".join(e["url"]), "status": e["status"]} for e in hits[:5]]


def _noscript_html(lang, fc, root_prefix):
    """無 JS fallback：靜態告警清單＋回總覽（靜態 SVG 總覽在首頁）。"""
    parts = [f'<p>{t(lang, "map_noscript")}</p>']
    feats = fc.get("features", [])
    # §2-4b：氣旋圖元不算「告警」（也不能混進告警清單）——另列一節
    alerts = [f for f in feats if f["properties"].get("type") not in ("rain", "typhoon")]
    if alerts:
        lis = []
        for f in alerts:
            p = f["properties"]
            eff = f'{p["effective"]} → {p["expires"]}' if p.get("expires") else (p.get("effective") or "")
            counties = "、".join(p.get("counties", [])) or "—"
            lis.append(f'<li><b>{p["type_name"]}</b>（{eff}）：{counties} — {p.get("description", "")}</li>')
        parts.append(f'<ul>{"".join(lis)}</ul>')
    else:
        parts.append(f'<p>{t(lang, "map_none")}</p>')
    rain = [f for f in feats if f["properties"].get("type") == "rain"]
    rain_top = [f for f in rain if not f["properties"].get("below")]
    rain_below = [f for f in rain if f["properties"].get("below")]
    if rain_top:
        parts.append(f'<p><b>{t(lang, "map_noscript_rain")} {len(rain_top)} 站</b></p>')
        parts.append(
            "<ul>" + "".join(
                f'<li>{f["properties"]["name"]}（{f["properties"].get("county", "")}'
                f'{f["properties"].get("township", "")}）：'
                f'{t(lang, "map_rain_p1hr")} {f["properties"]["p1hr"]}mm ／ '
                f'{t(lang, "map_rain_p24hr")} {f["properties"]["p24hr"]}mm</li>'
                for f in rain_top[:10]) + "</ul>")
    if rain_below:
        # 淡色底點：JS 關了也不影響這段（noscript fallback 本来就沒有圖層開關）
        parts.append(f'<p>{t(lang, "map_layer_rain_below")} {len(rain_below)} 站</p>')
    tys = [f for f in feats if f["properties"].get("type") == "typhoon"]
    if tys:
        # 每個氣旋一行：取最新分析點（無分析點時退回任一帶 wind 的圖元）
        parts.append(f'<p><b>{t(lang, "map_noscript_typhoon")}</b></p><ul>')
        seen = set()
        gv = lambda v: ("%g" % v) if isinstance(v, (int, float)) else (v or "—")
        for f in tys:
            p = f["properties"]
            key = p.get("name") or p.get("type_name")
            if key in seen:
                continue
            seen.add(key)
            pos = f["geometry"].get("coordinates") if f["geometry"]["type"] == "Point" else None
            loc = f"{pos[1]:.1f}°N {pos[0]:.1f}°E" if pos else "—"
            parts.append(
                f'<li><b>{p.get("type_name", "")}</b>：{loc}・{gv(p.get("wind"))} m/s'
                f'・{p.get("move_dir", "")} {gv(p.get("move_speed"))} km/h・{p.get("time", "—")}</li>')
        parts.append("</ul>")
    parts.append(f'<p><a href="{root_prefix}index.html">← {t(lang, "back_home")}</a></p>')
    return '<div class="map-noscript">' + "".join(parts) + "</div>"


def build(OUT, fc, events, warnings=None, site_base=""):
    """產出 public/map/index.html（繁中）與 public/ja/map/index.html。

    fc：map.geo.json 內容（FeatureCollection）；events：load_events() 結果
    （提供「本 repo 該區域相關災情紀錄」連結）。
    site_base：正式站絕對基底（site.py 傳 SITE_BASE）。空字串時跳過 SEO 區塊
    （canonical 需要絕對 URL；網址單一真相源在 site.py，不在本檔寫死第二個）。
    """
    OUT = Path(OUT)
    for lang in LANGS:
        assets = "../assets/" if is_default(lang) else "../../assets/"
        base = "../"  # /map/ → 本語言根

        # 每筆 feature 附上 repo 相關事件連結（build 端計算，前端只渲染）；
        # 雨量站點用單值 county 欄。
        for f in fc.get("features", []):
            p = f["properties"]
            if p.get("type") == "typhoon":
                # §2-4b：氣旋圖元沒有縣市欄（影響範圍不是「哪些縣市」而是動態風圈），
                # 改用氣旋名／國際命名對齐事件檔標題（例：「颱風薔琵（CHAMPI）— 2026年第33號」）
                # → 點了軌跡就能跳到本 repo 的事件檔（有建檔時）。
                nm = (p.get("name") or "").strip()
                intl = (p.get("intl") or "").strip().upper()
                hits = [e for e in events
                        if (nm and nm in e["name"]) or (intl and intl in e["name"].upper())]
                hits.sort(key=lambda e: e["mtime"], reverse=True)
                p["repo_links"] = [{"name": e["name"], "url": "/".join(e["url"]),
                                    "status": e["status"]} for e in hits[:5]]
                continue
            counties = p.get("counties") or ([p["county"]] if p.get("county") else [])
            p["repo_links"] = _events_for_counties(events, counties)

        counts = {slug: 0 for slug in TYPES}
        for f in fc.get("features", []):
            slug = f["properties"]["type"]
            counts[slug] = counts.get(slug, 0) + 1
        layers_html = "".join(
            f'<label class="layer"><input type="checkbox" data-type="{slug}" checked>'
            f'<span class="swatch" style="background:{color}"></span>{t(lang, f"map_layer_{slug}")}'
            f'<span class="cnt">{counts[slug]}</span></label>'
            for slug, (_zh_name, color) in TYPES.items())
            # 層名走 i18n（cbph.TYPES 只有中文名，/ja/ 地圖頁因此曾外洩中文層名，2026-10-26 修）
        # §2-4b 颱風軌跡／風圈：一個開關控整個氣旋層（線＋圈＋點一起開關，因為它們本來就是
        # 同一氣旋的不同圖元）。無活動氣旋時不寫開關→ 維持「圖層空＝查過」（與 cbph 503
        # 視為空清單同一原則）；抓取失敗由 site.py 記 warning，不會被當成「沒有颱風」。
        ty_feats = [f for f in fc.get("features", []) if f["properties"].get("type") == "typhoon"]
        ty_names = {f["properties"].get("name") or f["properties"].get("type_name", "?")
                    for f in ty_feats}
        if ty_feats:
            layers_html += (
                f'<label class="layer"><input type="checkbox" data-type="typhoon" checked>'
                f'<span class="swatch" style="background:linear-gradient(135deg,'
                f'{TYPHOON_COLORS["track_obs"]} 50%,{TYPHOON_COLORS["track_fc"]} 50%)"></span>'
                f'{t(lang, "map_layer_typhoon")}'
                f'<span class="cnt">{t(lang, "map_ty_count", n=len(ty_names))}</span></label>')
            lg = [
                f'<span><i style="background:{TYPHOON_COLORS["track_obs"]};width:16px;height:3px;'
                f'border-radius:2px"></i>{t(lang, "map_ty_legend_track_obs")}</span>',
                f'<span><i style="background:repeating-linear-gradient(90deg,'
                f'{TYPHOON_COLORS["track_fc"]} 0 5px,transparent 5px 9px);width:16px;height:3px;'
                f'border-radius:2px"></i>{t(lang, "map_ty_legend_track_fc")}</span>',
                f'<span><i style="border:2px dashed {TYPHOON_COLORS["wind15"]};background:transparent;'
                f'width:12px;height:12px"></i>{t(lang, "map_ty_legend_wind15")}</span>',
                f'<span><i style="border:2px dashed {TYPHOON_COLORS["r70"]};background:transparent;'
                f'width:12px;height:12px"></i>{t(lang, "map_ty_legend_r70")}</span>',
            ]
            layers_html += '<div class="rain-legend">' + "<br>".join(lg) + "</div>"

        # 氣旋全在底圖視野外（例：2026-10-27 的煙花在 162°E，而 maxBounds 東界 124.3°E）
        # → 圖層有資料但地圖上看不到。不提示就成了「看起來像沒颱風」，與「淡點證明查過」
        # 同一目的（§2-4a-follow）。（待辦：要真的看到中心需向東擴 maxBounds → design/map.md）
        ty_note_html = ""
        if ty_feats:
            (lat_lo, lon_lo), (lat_hi, lon_hi) = MAP_MAX_BOUNDS
            by_cyc = {}
            for f in ty_feats:
                p = f["properties"]
                by_cyc.setdefault(p.get("name") or p.get("type_name", "?"), []).append(f)

            def _pts(geom):
                if geom["type"] == "Point":
                    return [geom["coordinates"]]
                if geom["type"] == "LineString":
                    return geom["coordinates"]
                return geom["coordinates"][0] if geom["coordinates"] else []

            outside = []
            for feats in by_cyc.values():
                if not any(lon_lo <= c[0] <= lon_hi and lat_lo <= c[1] <= lat_hi
                           for f in feats for c in _pts(f["geometry"])):
                    outside.append(feats)
            if outside:
                det = []
                gv = lambda v: ("%g" % v) if isinstance(v, (int, float)) else (v or "—")
                for feats in outside:
                    cf = next((f for f in feats if f["properties"].get("kind") == "center_obs"),
                              next((f for f in feats if f["geometry"]["type"] == "Point"), None))
                    if cf is None:
                        continue
                    p = cf["properties"]
                    lon, lat = cf["geometry"]["coordinates"]
                    det.append(f'{p["type_name"]} {lat:.1f}°N {lon:.1f}°E・{gv(p.get("wind"))} m/s'
                               f'・{p.get("move_dir", "")} {gv(p.get("move_speed"))} km/h'
                               f'・{p.get("time", "—")}')
                if det:
                    ty_note_html = (
                        '<div class="map-ty-outside">'
                        + t(lang, "map_ty_outside", n=len(det), detail="；".join(det))
                        + f'<br><span class="muted">{t(lang, "map_ty_outside_note", lon=lon_hi, lat=lat_hi)}'
                        + "</span></div>")
        rain_feats = [f for f in fc.get("features", []) if f["properties"].get("type") == "rain"]
        rain_top = [f for f in rain_feats if not f["properties"].get("below")]
        rain_below = [f for f in rain_feats if f["properties"].get("below")]
        # 圖例顏色＝cwa.RAIN_LEVELS（與點本身同一來源；RAIN_LEVELS 由上而下＝l3→l1）
        from cwa import RAIN_BELOW as _RB, RAIN_LEVELS as _RL
        lv_colors = [c for _m1, _m24, c, _r in _RL][:3]
        top_color = lv_colors[0] if lv_colors else "#e11d48"
        # 最低一級閾值（RAIN_LEVELS 最後一筆）寫進「未超標」的證據文字，不寫死在文案裡，
        # 以免日後調閾值時證據文字還寫著舊值。
        min_m1, min_m24 = (_RL[-1][0], _RL[-1][1]) if _RL else (10.0, 50.0)
        if rain_top:
            layers_html += (
                f'<label class="layer"><input type="checkbox" data-type="rain" checked>'
                f'<span class="swatch round" style="background:{top_color}"></span>'
                f'{t(lang, "map_layer_rain")}<span class="cnt">{len(rain_top)}</span></label>')
        else:
            # 這一列恒顯示（§2-4a-followup2，2026-11-14）。0 站時**不加 checkbox**：沒有圖層可
            # 切換，不可動的 checkbox 只會讓人以為壞了 → 改用空心圈圖示＋計數 0＋證據文字。
            # 證據分兩種情形，正是要分辨的兩件事：有資料但都沒超標 vs 本次拿不到資料。
            if rain_feats:
                p1max = max(f["properties"].get("p1hr") or 0.0 for f in rain_feats)
                p24max = max(f["properties"].get("p24hr") or 0.0 for f in rain_feats)
                note = t(lang, "map_rain_top_zero", p1="%g" % p1max, p24="%g" % p24max,
                         m1="%g" % min_m1, m24="%g" % min_m24)
            else:
                note = t(lang, "map_rain_no_data")
            layers_html += (
                f'<div class="layer noinput">'
                f'<span class="swatch round empty" style="color:{top_color}"></span>'
                f'{t(lang, "map_layer_rain")}<span class="cnt">0</span></div>'
                f'<div class="rain-note">{note}</div>')
        # 圖例：這一區在就顯示（0 站時正好讓使用者看到「未超標」是相對於哪些閾值）
        items = []
        for lv_key, color in zip(("map_rain_l3", "map_rain_l2", "map_rain_l1"), lv_colors):
            items.append(f'<span><i style="{_rain_legend_item(color)}"></i>{t(lang, lv_key)}</span>')
        layers_html += ('<div class="rain-legend">' + "<br>".join(items) + '</div>')
        if rain_below:
            # 第二個開關：未超閾值的淡色底點。**預設不勾選**（2026-10-28 使用者定案：平時
            # 1,300+ 個淡點把底圖弄亂，要看全站網絡時自己勾開）。超閾值點仍預設開；
            # 「看不到淡點」不等於「查過但沒資料」——行尾的站數與圖境外提示列就是那個證據。
            layers_html += (
                f'<label class="layer"><input type="checkbox" data-type="rain_below">'
                f'<span class="swatch round" style="background:{_RB["color"]};'
                f'opacity:{RAIN_STYLE["below_fill"]:.2f};border:1px solid {RAIN_STYLE["stroke"]}">'
                f'</span>{t(lang, "map_layer_rain_below")}'
                f'<span class="offhint">{t(lang, "map_rain_below_off")}</span>'
                f'<span class="cnt">{len(rain_below)}</span></label>')
        elif rain_feats:
            # 對稱處理：淡點 0 站（全部測站都超標時才會出現，罕見）也給一行資訊而不是消失。
            layers_html += (
                f'<div class="layer noinput">'
                f'<span class="swatch round empty" style="color:{_RB["color"]}"></span>'
                f'{t(lang, "map_layer_rain_below")}<span class="cnt">0</span></div>'
                f'<div class="rain-note">{t(lang, "map_rain_below_zero")}</div>')

        warn_html = ""
        if fc.get("warnings"):
            warn_html = ('<div class="map-warn">'
                         + "<br>".join(f'⚠️ {w}' for w in fc["warnings"])
                         + "</div>")

        labels = json.dumps({
            "official": t(lang, "map_official"),
            "effective": t(lang, "map_effective"),
            "county": t(lang, "map_county"),
            "town": t(lang, "map_town"),
            "desc": t(lang, "map_desc"),
            "cmam": t(lang, "map_cmam"),
            "cb_on": t(lang, "map_cb_on"),
            "cb_off": t(lang, "map_cb_off"),
            "repo": t(lang, "map_repo"),
            "repo_none": t(lang, "map_no_repo"),
            "src": t(lang, "map_src"),
            "rain_loc": t(lang, "map_rain_loc"),
            "rain_p1hr": t(lang, "map_rain_p1hr"),
            "rain_p24hr": t(lang, "map_rain_p24hr"),
            "rain_pday": t(lang, "map_rain_pday"),
            "rain_obs": t(lang, "map_rain_obs"),
            "rain_note": t(lang, "map_rain_note"),
            # §2-4b 氣旋詳情卡
            "ty_name": t(lang, "map_layer_typhoon"),
            "ty_no": t(lang, "map_ty_no"),
            "ty_intl": t(lang, "map_ty_intl"),
            "ty_cat": t(lang, "map_ty_cat"),
            "ty_time": t(lang, "map_ty_time"),
            "ty_fc_hour": t(lang, "map_ty_fc_hour"),
            "ty_fc_tag": t(lang, "map_ty_fc_tag"),
            "ty_pos": t(lang, "map_rain_loc"),
            "ty_wind": t(lang, "map_ty_wind"),
            "ty_gust": t(lang, "map_ty_gust"),
            "ty_pressure": t(lang, "map_ty_pressure"),
            "ty_move": t(lang, "map_ty_move"),
            "ty_r15": t(lang, "map_ty_r15"),
            "ty_r15q": t(lang, "map_ty_r15q"),
            "ty_r25": t(lang, "map_ty_r25"),
            "ty_r70": t(lang, "map_ty_r70"),
            "ty_track_range": t(lang, "map_ty_track_range"),
            "ty_fc_span": t(lang, "map_ty_fc_span"),
            "ty_latest": t(lang, "map_ty_latest"),
            "ty_from": t(lang, "map_ty_from"),
            "ty_to": t(lang, "map_ty_to"),
            "ty_n_pts": t(lang, "map_ty_n_pts"),
            "ty_note": t(lang, "map_ty_note"),
            # 強度分級名：features 是三語言共用的一份 JSON，所以分級 key 在 JS 查本表翻譯
            # （同 §2-4a 的顏色在 build 端、但分級名必須随語言走）
            "cats": {k: t(lang, k) for k in
                     ("ty_cat_super", "ty_cat_strong", "ty_cat_vstrong",
                      "ty_cat_mod", "ty_cat_weak", "ty_cat_td")},
        }, ensure_ascii=False)

        n = len([f for f in fc.get("features", [])
                 if f["properties"].get("type") not in ("rain", "typhoon")])
        none_p = json.dumps('<p class="muted">' + t(lang, "map_none") + "</p>", ensure_ascii=False)
        rain_style = json.dumps(RAIN_STYLE, ensure_ascii=False)
        land_style = json.dumps(LAND_STYLE, ensure_ascii=False)
        typhoon_style = json.dumps(TYPHOON_STYLE, ensure_ascii=False)
        # §2-7c：兜底陸地的 ring 從 `taiwan_geo.FALLBACK_LAND`（lon,lat）轉成 Leaflet 習慣的
        # [lat,lng]——座標順序只在此處定一次，不得在 JS 再維護一套。
        land_rings = json.dumps([[[lat, lon] for lon, lat in ring] for ring in FALLBACK_LAND])
        # --- /map/ 頁 SEO（design/seo.md）---
        # ⚠️ ja 地圖頁的 canonical 也指 zh /map/：內容不翻譯（告警文字與資料全為中文），
        # ja 版只差介面 → near-duplicate，集中到 zh 免得自己搶自己；不加 hreflang（與
        # site.py render_page 的 ja 慣例同一套，兩處不得漂移）。i18n 字串不含 " 或 &，不需轉義。
        map_seo = ""
        if site_base:
            _desc = t(lang, "map_meta_desc")
            _canon = site_base + "/map/"
            map_seo = "\n".join([
                f'<meta name="description" content="{_desc}">',
                f'<meta property="og:title" content="{t(lang, "map_title")}">',
                f'<meta property="og:description" content="{_desc}">',
                '<meta property="og:type" content="website">',
                f'<meta property="og:url" content="{_canon}">',
                f'<meta property="og:site_name" content="{t(lang, "site_name")}">',
                f'<meta property="og:locale" content="{t(lang, "og_locale")}">',
                f'<meta property="og:image" content="{site_base}/assets/og.png">',
                '<meta name="twitter:card" content="summary_large_image">',
                '<meta name="robots" content="max-snippet:-1, max-image-preview:large, max-video-preview:-1">',
                f'<link rel="canonical" href="{_canon}">',
                '<script type="application/ld+json">' + json.dumps(
                    {"@context": "https://schema.org", "@type": "WebPage",
                     "name": t(lang, "map_title"), "url": _canon, "description": _desc,
                     "inLanguage": lang,
                     "isPartOf": {"@type": "WebSite", "url": site_base + "/"}},
                    ensure_ascii=False) + "</script>",
            ])
        page = f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="alternate icon" href="/assets/favicon.png">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<title>{t(lang, "map_title")}</title>
{map_seo}
<script>/* 避免閃爍：先還原主題偏好再渲染 */(function(){{var t=null;try{{t=localStorage.getItem("wtf-theme")}}catch(e){{}}if(t!=="light"&&t!=="dark")t="dark";document.documentElement.setAttribute("data-theme",t);}})();</script>
<style>{MAP_CSS}</style>
<link rel="stylesheet" href="{assets}leaflet/leaflet.css">
</head>
<body class="map-page">
<header class="site">
<div class="site-bar">
<a class="backlink" href="{base}index.html">{t(lang, "back_home")}</a>
<h1>{t(lang, "map_title_short")}</h1>
<span class="updated">{t(lang, "map_updated", ts=fc.get("generated_at", "?"))}</span>
</div>
</header>
<div class="map-wrap">
<div id="map">
<noscript>{_noscript_html(lang, fc, base)}</noscript>
</div>
<aside class="map-panel" id="panel">
<button class="panel-tab" id="panel-tab" aria-expanded="false">
<span>⚠️ {t(lang, "map_alert_count", n=n)}</span>
<span class="updated">{t(lang, "map_updated", ts=fc.get("generated_at", "?"))}</span>
<span id="panel-close" role="button" aria-label="{t(lang, "map_close")}">✕</span>
</button>
<div class="panel-body">
<p class="map-updated">{t(lang, "map_updated", ts=fc.get("generated_at", "?"))}</p>
{warn_html}
<h3>{t(lang, "map_layers")}</h3>
{layers_html}
{ty_note_html}
<h3>{t(lang, "map_detail_title")}</h3>
<div class="map-detail" id="detail"><p class="muted">{t(lang, "map_detail_hint")}</p></div>
</div>
</aside>
</div>
<footer class="map-foot">{t(lang, "map_source")}　·　{t(lang, "map_osm")}</footer>
<script id="map-data" type="application/json">{_json_embed(fc)}</script>
<script src="{assets}leaflet/leaflet.js"></script>
<script>
(function(){{
  var raw = document.getElementById("map-data");
  var detail = document.getElementById("detail");
  var panel = document.getElementById("panel");
  var mapEl = document.getElementById("map");
  if (!raw || typeof L === "undefined") return;
  var DATA = JSON.parse(raw.textContent);
  var LABELS = {labels};

  var map = L.map(mapEl, {{minZoom:{MAP_ZOOM}, maxZoom:11}});
  map.setView({json.dumps(MAP_CENTER)}, {MAP_ZOOM});
  map.setMaxBounds({json.dumps(MAP_MAX_BOUNDS)});

  // §2-7c 兜底陸地層：**獨立 pane、zIndex 低於 tilePane（CSS 為 200）**——瓦片在的處永遠蓋住它，
  // 只在瓦片缺口處露出。需要它的理由：errorTileUrl 那張佔位底是**全透明**的（§2-7a），
  // 海色靠容器背景；若沒這層，缺瓦片處會連陸地一併消失（包括台灣自己）。
  // 陆地範圍由 build 端從 tiles.zoom_bbox() 推導（taiwan_geo.FALLBACK_LAND）。
  var LAND_STYLE = {land_style};
  var LAND = {land_rings};
  var landPane = map.createPane("land");
  landPane.style.zIndex = 1;
  for (var li = 0; li < LAND.length; li++) {{
    L.polygon(LAND[li], {{pane: "land", interactive: false, stroke: true,
      weight: LAND_STYLE.weight, color: LAND_STYLE.edge,
      fillColor: LAND_STYLE.fill, fillOpacity: 1}}).addTo(map);
  }}

  // 叠放順序改用「獨立 pane 的 zIndex」固定，而不是 addLayer 的先後順序（2026-10-28 修）。
  // 理由：開關圖層就是 removeLayer/addTo，後加回來的會被排到同一個 overlayPane 的最後面。
  // 未超閾值淡點現在**預設關閉** → 使用者勾開時必定在其他層之後加入，會被排到告警 polygon／
  // 超閾值點／氣旋層之上，1,300 個透明命中圈就此抢走 polygon 的點擊（§2-4a 那條鐵則會被
  // 「開關」這個動作破壞；舊版把淡點關掉再打開也有同一問題，只是沒人碰过）。
  // 固定後：淡點 390 < 告警 polygon（overlayPane 400）< 超閾值點 410 < 氣旋層 420；
  // 瓦片 200、兜底陆地 1（上方 landPane）不受影響。
  var BELOW_PANE = "rainbelow", RAIN_PANE = "raintop", TYP_PANE = "typhoon";
  map.createPane(BELOW_PANE).style.zIndex = 390;
  map.createPane(RAIN_PANE).style.zIndex = 410;
  map.createPane(TYP_PANE).style.zIndex = 420;

  L.tileLayer("{assets}tiles/{{z}}/{{x}}_{{y}}.png",
    {{minZoom:{MAP_ZOOM}, maxZoom:11, errorTileUrl:"{assets}tiles/{BLANK_TILE_NAME}",
      attribution:"© OpenStreetMap contributors"}}).addTo(map);

  var RAIN_STYLE = {rain_style};
  var TYPHOON_STYLE = {typhoon_style};

  // 半徑/命中圈隨縮放（見 RAIN_STYLE 註解）：circleMarker 的 radius 是螢幕 px，
  // 不處理的話拉進两级點還是同樣大 → 命中圈也同樣小、點不中。
  var ZOOM_ITEMS = [];   // {{m: layer, base: 基準半徑, hit: 是否命中圈}}
  function dotRadius(base) {{
    var k = map.getZoom() - RAIN_STYLE.zoom_ref;
    return Math.min(Math.max(3, base) * Math.pow(RAIN_STYLE.dot_zoom_factor, k), RAIN_STYLE.max_radius);
  }}
  function hitRadius(base) {{
    var k = map.getZoom() - RAIN_STYLE.zoom_ref;
    return Math.min(Math.max(base, 6) * Math.pow(RAIN_STYLE.hit_zoom_factor, k), RAIN_STYLE.max_hit);
  }}

  function rainMarker(ll, p, paneName) {{
    // 顔色/半徑來自 build 端（超閾值＝cwa.RAIN_LEVELS、未超閾值＝cwa.RAIN_BELOW，
    // 皆寫進 properties.color/radius）；形狀/描邊來自 RAIN_STYLE（同一來源）
    var r = dotRadius(p.radius || 6);
    if (p.below) {{   // 淡色底點：小、低透明度、細白環（不與超閾值點搶視線）
      return L.circleMarker(ll, {{pane: paneName, radius: r, color: RAIN_STYLE.stroke,
        weight: RAIN_STYLE.below_weight, fillColor: p.color, fillOpacity: RAIN_STYLE.below_fill}});
    }}
    if (RAIN_STYLE.shape === "pin") {{
      var s = Math.round(r * 2.6);
      var html = '<svg width="' + s + '" height="' + s + '" viewBox="0 0 24 24">'
        + '<path d="M12 1.6C7.4 1.6 3.6 5.4 3.6 10c0 6.2 8.4 12.4 8.4 12.4s8.4-6.2 8.4-12.4'
        + 'C20.4 5.4 16.6 1.6 12 1.6z" fill="' + p.color + '" stroke="' + RAIN_STYLE.stroke
        + '" stroke-width="' + RAIN_STYLE.weight + '"/>'
        + '<circle cx="12" cy="9.8" r="2.6" fill="#fff"/></svg>';
      return L.marker(ll, {{pane: paneName, icon: L.divIcon({{className: "rain-pin", html: html,
        iconSize: [s, s], iconAnchor: [Math.round(s / 2), Math.round(s * 0.78)]}})}});
    }}
    if (RAIN_STYLE.shape === "ring") {{
      return L.circleMarker(ll, {{pane: paneName, radius: r, color: p.color,
        weight: Math.max(2, Math.round(r * 0.55)), fillColor: RAIN_STYLE.stroke,
        fillOpacity: 1, opacity: 1}});
    }}
    return L.circleMarker(ll, {{pane: paneName, radius: r, color: RAIN_STYLE.stroke,
      weight: RAIN_STYLE.weight, fillColor: p.color, fillOpacity: RAIN_STYLE.fill}});
  }}

  var byType = {{}};
  DATA.features.forEach(function(f){{
    (byType[f.properties.type] = byType[f.properties.type] || []).push(f);
  }});
  var layerByType = {{}};

  function pointPolys(list, paneName) {{
    var out = [];
    list.forEach(function(f){{
      var p = f.properties;
      var ll = [f.geometry.coordinates[1], f.geometry.coordinates[0]];
      var mk = rainMarker(ll, p, paneName);
      ZOOM_ITEMS.push({{ m: mk, base: p.radius || 6, hit: false }});
      var tip = p.name + " " + (p.township || "") + "　" + LABELS.rain_p1hr + " " + p.p1hr + "mm";
      mk.bindTooltip(tip, {{sticky: true}});
      mk.on("click", function(){{ showRainDetail(p); }});
      out.push(mk);
      // 手機可點度：小點的命中區就是那個半徑 → 加一個透明大命中圈（同 layer、一起開關）
      var hitBase = Math.max(p.below ? RAIN_STYLE.below_hit : RAIN_STYLE.hit_min, (p.radius || 6) + 4);
      var hit = L.circleMarker(ll, {{pane: paneName, radius: hitRadius(hitBase),
        stroke: false, fillColor: "#000", fillOpacity: 0.01, interactive: true}});
      ZOOM_ITEMS.push({{ m: hit, base: hitBase, hit: true }});
      hit.bindTooltip(tip, {{sticky: true}});
      hit.on("click", function(){{ showRainDetail(p); }});
      out.push(hit);
    }});
    return out;
  }}

  function polyPolys(list) {{
    var out = [];
    list.forEach(function(f){{
      var p = f.properties;
      var tip = p.type_name + (p.effective ? " " + p.effective + " → " + (p.expires || "") : "");
      var counties = (p.counties || []).join("、");
      if (counties) tip += "（" + counties + "）";
      (f.geometry.coordinates || []).forEach(function(ring){{
        var pg = L.polygon(ring.map(function(c){{ return [c[1], c[0]]; }}),
          {{color: p.color, weight: 2, fillColor: p.color, fillOpacity: 0.35}});
        pg.bindTooltip(tip, {{sticky: true}});
        pg.on("click", function(){{ showDetail(p); }});
        out.push(pg);
      }});
    }});
    return out;
  }}

  // §2-4b 氣旋層：一個開關控全部圖元（byType["typhoon"]），kind 决定怎麼畫。
  // 風圈 polygon 與線白襯 interactive:false —— 否則一個半徑 400 km 的圈會吃掉整片海洋上的
  // 點與告警 polygon 的點擊（§2-4a 淡點命中圈的同一教訓）。可點的是線與中心點。
  function typhoonLayer(list, paneName) {{
    var out = [];
    // 同一層內也要定叠放順序：線（含白襯）→ 風圈 → 點。後進 DOM 者在上層、點擊優先贏，
    // 否則預報線在交會處會搶走最新中心點的點擊（2026-10-28 真 Chromium 實測踩到：
    // 點中心點出現只有一行的預報線詳情卡）。
    var ordered = list.slice().sort(function(a, b) {{
      var rank = {{ LineString: 0, Polygon: 1, Point: 2 }};
      return (rank[a.geometry.type] || 0) - (rank[b.geometry.type] || 0);
    }});
    ordered.forEach(function(f){{
      var p = f.properties, g = f.geometry, kind = p.kind;
      var tip = p.type_name;
      if (p.fc_hour) tip += " " + LABELS.ty_fc_tag.replace("{{h}}", p.fc_hour);
      if (g.type === "LineString") {{
        var lls = g.coordinates.map(function(c){{ return [c[1], c[0]]; }});
        out.push(L.polyline(lls, {{pane: paneName, color: "#fff", weight: TYPHOON_STYLE.casing,
          opacity: TYPHOON_STYLE.casing_opacity, interactive: false}}));
        var ln = L.polyline(lls, {{pane: paneName, color: p.color, weight: TYPHOON_STYLE.weight,
          opacity: 1, dashArray: kind === "track_fc" ? TYPHOON_STYLE.fc_dash : null}});
        ln.bindTooltip(tip, {{sticky: true}});
        ln.on("click", function(){{ showTyphoonDetail(f); }});
        out.push(ln);
      }} else if (g.type === "Polygon") {{
        (g.coordinates || []).forEach(function(ring){{
          out.push(L.polygon(ring.map(function(c){{ return [c[1], c[0]]; }}),
            {{pane: paneName, color: p.color, weight: TYPHOON_STYLE.ring_weight,
              dashArray: TYPHOON_STYLE.ring_dash,
              fillColor: p.color, fillOpacity: TYPHOON_STYLE.ring_fill,
              interactive: false, smoothFactor: 1}}));
        }});
      }} else if (g.type === "Point") {{
        var ll = [g.coordinates[1], g.coordinates[0]];
        var hollow = kind === "center_fc";   // 空心＝未來（與事件頁 SVG 同一語意）
        var r = kind === "center_obs" ? TYPHOON_STYLE.dot_obs_latest
          : kind === "center_fc" ? TYPHOON_STYLE.dot_fc : TYPHOON_STYLE.dot_obs;
        var m = L.circleMarker(ll, {{pane: paneName, radius: r, color: p.color,
          weight: TYPHOON_STYLE.halo, fillColor: hollow ? "#fff" : p.color, fillOpacity: 1}});
        m.bindTooltip(tip, {{sticky: true}});
        m.on("click", function(){{ showTyphoonDetail(f); }});
        out.push(m);
        // 手機可點度：中心點只有 8px → 加透明命中圈（風圈 polygon 不互動，不會互相搶）
        if (kind !== "fix_obs") {{
          var hit = L.circleMarker(ll, {{pane: paneName, radius: r + TYPHOON_STYLE.hit_pad,
            stroke: false, fillColor: "#000", fillOpacity: 0.01, interactive: true}});
          hit.bindTooltip(tip, {{sticky: true}});
          hit.on("click", function(){{ showTyphoonDetail(f); }});
          out.push(hit);
        }}
      }}
    }});
    return out;
  }}

  // 疊放順序見下方註解（淡點→polygon→超閾值點→氣旋層）。
  // 否則 400+ 個淡點的透明命中圈會蓋住告警 polygon，點 polygon 變成點測站（§2-4a 定案）。
  // 氣旋層的位置（最上）理由見下方 typhoon 層加入處的註解。
  var rainAll = byType["rain"] || [];
  var rainBelow = rainAll.filter(function(f){{ return f.properties.below; }});
  var rainTop = rainAll.filter(function(f){{ return !f.properties.below; }});

  // 初始顯示與否完全跟隨 checkbox 的 `checked`（JS 不重複寫一份預設值 → 日後要改預設只改 HTML）。
  function addLayer(type, lg) {{
    layerByType[type] = lg;
    var cb = document.querySelector('.layer input[data-type="' + type + '"]');
    if (!cb || cb.checked) lg.addTo(map);
    return lg;
  }}

  if (rainBelow.length) addLayer("rain_below", L.layerGroup(pointPolys(rainBelow, BELOW_PANE)));
  Object.keys(byType).forEach(function(type){{
    if (type === "rain" || type === "typhoon") return;
    addLayer(type, L.layerGroup(polyPolys(byType[type])));
  }});
  if (rainTop.length) addLayer("rain", L.layerGroup(pointPolys(rainTop, RAIN_PANE)));
  // 氣旋層放最上（2026-10-28 復驗後改判）：真氣旋靠近時必然伴隨超閾值雨量點（半徑可到 22px），
  // 舊順序（氣旋在點下）會讓這些點把軌跡線與風圈壓在下面——最需要看路徑的時候最看不清。
  // 代價極小：氣旋層只有細線（3px）與中心命中圈可互動（風圈 polygon 與線白襯皆 interactive:false），
  // 所以只有「正正點在風中心或細線上」時改拿到氣旋卡——那裡本來就該顯示氣旋。
  var tyAll = byType["typhoon"] || [];
  if (tyAll.length) addLayer("typhoon", L.layerGroup(typhoonLayer(tyAll, TYP_PANE)));

  // 半徑隨縮放：circleMarker 的 radius 是螢幕 px，不更新的話拉進兩級後點與命中圈都還是
  // 同樣小（2026-10-26 使用者實測反應「地圖拉進後圈還是一樣小、點擊不方便」）。
  // 只重算視野內（含 15% 邊界）的；關掉的層不從 ZOOM_ITEMS 移除，但 setRadius 對
  // 未加入地圖的 layer 是 no-op（Leaflet Circle._updatePath 會查 this._map）。
  function rescaleRain() {{
    var b = map.getBounds().pad(0.15);
    for (var i = 0; i < ZOOM_ITEMS.length; i++) {{
      var it = ZOOM_ITEMS[i];
      if (!b.contains(it.m.getLatLng())) continue;
      it.m.setRadius(it.hit ? hitRadius(it.base) : dotRadius(it.base));
    }}
  }}
  map.on("zoomend", rescaleRain);

  document.querySelectorAll(".layer input").forEach(function(cb){{
    cb.addEventListener("change", function(){{
      var lg = layerByType[cb.dataset.type];
      if (!lg) return;
      if (cb.checked) lg.addTo(map); else map.removeLayer(lg);
    }});
  }});

  function row(label, value){{
    var d = document.createElement("div"); d.className = "dl";
    var k = document.createElement("div"); k.className = "dt"; k.textContent = label;
    var v = document.createElement("div"); v.className = "dd"; v.textContent = value;
    d.appendChild(k); d.appendChild(v); detail.appendChild(d);
  }}
  function showDetail(p){{
    detail.innerHTML = "";
    var h = document.createElement("div"); h.className = "type-head";
    var sw = document.createElement("span"); sw.className = "swatch"; sw.style.background = p.color;
    var name = document.createElement("span"); name.textContent = p.type_name;
    h.appendChild(sw); h.appendChild(name); detail.appendChild(h);
    row(LABELS.official, p.official_id || "—");
    row(LABELS.effective, (p.effective || "—") + " → " + (p.expires || "—"));
    row(LABELS.county, (p.counties || []).join("、") || "—");
    if ((p.towns || []).length) row(LABELS.town, p.towns.join("、"));
    row(LABELS.desc, p.description || "—");
    row(LABELS.cmam, (p.cmam_text || "—") + (p.cb_enabled ? "（" + LABELS.cb_on + "）" : "（" + LABELS.cb_off + "）"));
    addRepo(p);
    if (p.source_url){{
      var s = document.createElement("p");
      var a2 = document.createElement("a");
      a2.href = p.source_url; a2.target = "_blank"; a2.rel = "noopener";
      a2.textContent = "↗ " + LABELS.src;
      s.appendChild(a2); detail.appendChild(s);
    }}
    panel.classList.add("open");
  }}
  function addRepo(p){{
    var repo = document.createElement("div"); repo.className = "dl";
    var rk = document.createElement("div"); rk.className = "dt"; rk.textContent = LABELS.repo;
    repo.appendChild(rk);
    var links = p.repo_links || [];
    if (links.length){{
      var ul = document.createElement("ul");
      links.forEach(function(e){{
        var li = document.createElement("li");
        var a = document.createElement("a"); a.href = "../" + e.url; a.textContent = e.name;
        li.appendChild(a); ul.appendChild(li);
      }});
      repo.appendChild(ul);
    }} else {{
      var none = document.createElement("div"); none.className = "dd"; none.textContent = LABELS.repo_none;
      repo.appendChild(none);
    }}
    detail.appendChild(repo);
  }}
  function showTyphoonDetail(f){{
    var p = f.properties, g = f.geometry;
    detail.innerHTML = "";
    var h = document.createElement("div"); h.className = "type-head";
    var sw = document.createElement("span"); sw.className = "swatch round";
    sw.style.background = p.color;
    var nmEl = document.createElement("span");
    nmEl.textContent = p.type_name + (p.fc_hour ? "（" + LABELS.ty_fc_tag.replace("{{h}}", p.fc_hour) + "）" : "");
    h.appendChild(sw); h.appendChild(nmEl); detail.appendChild(h);
    if (p.no) row(LABELS.ty_no, p.no + (p.year ? "（" + p.year + "）" : ""));
    if (p.intl) row(LABELS.ty_intl, p.intl);
    if (p.cat && LABELS.cats[p.cat]) row(LABELS.ty_cat, LABELS.cats[p.cat]);
    if (g.type === "Point") {{
      row(LABELS.ty_pos, g.coordinates[1].toFixed(1) + "°N " + g.coordinates[0].toFixed(1) + "°E");
    }} else if (g.type === "LineString") {{
      // 軌跡線本身不附單點數值 → 呈現起訖位置與點數，詳情卡才不會只剩一行
      var a = g.coordinates[0], z = g.coordinates[g.coordinates.length - 1];
      row(LABELS.ty_from, a[1].toFixed(1) + "°N " + a[0].toFixed(1) + "°E");
      row(LABELS.ty_to, z[1].toFixed(1) + "°N " + z[0].toFixed(1) + "°E");
      row(LABELS.ty_n_pts, String(g.coordinates.length));
    }} else if (g.type === "Polygon") {{
      // 風圈 polygon 不互動（不搶點擊），正常不會走到這裡；保留防呆
      row(LABELS.ty_r15, (p.r15 || "—") + " km");
    }}
    if (p.time && p.time !== "—") row(LABELS.ty_time, p.time);
    if (p.fc_hour) row(LABELS.ty_fc_hour, LABELS.ty_fc_tag.replace("{{h}}", p.fc_hour));
    if (p.wind !== null && p.wind !== undefined) row(LABELS.ty_wind, p.wind + " m/s");
    if (p.gust) row(LABELS.ty_gust, p.gust + " m/s");
    if (p.pressure) row(LABELS.ty_pressure, p.pressure + " hPa");
    if (p.move_speed || p.move_pred) {{
      var mv = p.move_speed ? (p.move_speed + " km/h " + (p.move_dir || "")) : "";
      if (p.move_pred) mv += (mv ? "（" + p.move_pred + "）" : p.move_pred);
      row(LABELS.ty_move, mv);
    }}
    if (p.r15) row(LABELS.ty_r15, p.r15 + " km");
    if (p.r15_quads) row(LABELS.ty_r15q, p.r15_quads);
    if (p.r25) row(LABELS.ty_r25, p.r25 + " km");
    if (p.r70) row(LABELS.ty_r70, p.r70 + " km");
    if (p.obs_from) row(LABELS.ty_track_range, p.obs_from + " → " + p.obs_to);
    if (p.fc_hours) row(LABELS.ty_fc_span, p.fc_hours + "（" + p.n_fc + "）");
    addRepo(p);
    var note = document.createElement("p");
    note.className = "muted"; note.style.cssText = "font-size:.8rem;margin:10px 0 0";
    note.textContent = LABELS.ty_note;
    detail.appendChild(note);
    panel.classList.add("open");
  }}

  function showRainDetail(p){{
    detail.innerHTML = "";
    var h = document.createElement("div"); h.className = "type-head";
    var sw = document.createElement("span"); sw.className = "swatch round"; sw.style.background = p.color;
    var name = document.createElement("span"); name.textContent = p.name;
    h.appendChild(sw); h.appendChild(name); detail.appendChild(h);
    row(LABELS.rain_loc, [p.county, p.township].filter(Boolean).join(""));
    row(LABELS.rain_p1hr, p.p1hr + " mm");
    row(LABELS.rain_p24hr, p.p24hr + " mm");
    row(LABELS.rain_pday, p.pday + " mm");
    row(LABELS.rain_obs, p.obs || "—");
    addRepo(p);
    var note = document.createElement("p");
    note.className = "muted"; note.style.cssText = "font-size:.8rem;margin:10px 0 0";
    note.textContent = LABELS.rain_note;
    detail.appendChild(note);
    panel.classList.add("open");
  }}

  // 行動版 bottom sheet 開關
  var tab = document.getElementById("panel-tab");
  function toggle(){{
    var open = panel.classList.toggle("open");
    tab.setAttribute("aria-expanded", open ? "true" : "false");
  }}
  if (tab) tab.addEventListener("click", function(ev){{
    if (ev.target.id === "panel-close" || ev.target === tab) toggle();
  }});
  if (!DATA.features.length){{
    detail.innerHTML = {none_p};
  }}
}})();
</script>
</body>
</html>"""
        out_dir = OUT / ("map" if is_default(lang) else f"{lang}/map")
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(page, encoding="utf-8")
    return OUT
