#!/usr/bin/env python3
"""產生網站 favicon（design/seo.md）。

輸出（commit 進 repo，build 時由 site.py 的 static 複製環進 public/assets/）：
  build/static/favicon.svg            現代瀏覽器（SVG，縮放不糊）
  build/static/favicon.png            512px 兜底（舊瀏覽器 alternate icon）
  build/static/apple-touch-icon.png   180px（iOS 圖標、Google 也讀）

改設計就改本檔重跑：python3 build/make_favicon.py
SVG 與 PNG 是手寫兩份同一圖（PIL 無 SVG 匯入器）；改一處必改兩處，不得只改其一。
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "static"
S = 512          # 基準座標系（SVG viewBox 與 PNG 設計座標共用）
SS = 4           # PNG 超取樣倍率（畫 4 倍再縮，邊緣才不鋸齒）

# Site colors: --head-bg #0c0f12, --accent #64b5f6, --sea #aad3df, --ink #e4e8ec, sun #f6c344
SUN, CLOUD, RAIN = "#f6c344", "#e4e8ec", "#64b5f6"


def draw_mark(d, k):
    """在座標乘 k 的畫布上畫同一圖（太陽＋雲＋雨）。"""
    r = lambda v: v * k  # noqa: E731
    # 太陽（雲後右上）
    d.ellipse([r(300), r(90), r(470), r(260)], fill=SUN)
    # 雲：三圓＋底條（底條圓角端由圓覆蓋，接縫藏在中間）
    for cx, cy, rr in [(190, 300, 95), (300, 285, 112), (400, 320, 78)]:
        d.ellipse([r(cx - rr), r(cy - rr), r(cx + rr), r(cy + rr)], fill=CLOUD)
    d.rounded_rectangle([r(150), r(330), r(430), r(420)], radius=r(45), fill=CLOUD)
    # 雨：三條斜線（左下）
    for x in (185, 265, 345):
        d.line([r(x), r(435), r(x - 22), r(500)], fill=RAIN, width=r(20))


def make_png(path, size):
    img = Image.new("RGBA", (S * SS, S * SS), (0, 0, 0, 0))
    draw_mark(ImageDraw.Draw(img), SS)
    img = img.resize((size, size), Image.LANCZOS)
    img.save(path, "PNG")
    print(f"已產生 {path}（{size}x{size}）")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {S} {S}">
<circle cx="385" cy="175" r="85" fill="{SUN}"/>
<circle cx="190" cy="300" r="95" fill="{CLOUD}"/>
<circle cx="300" cy="285" r="112" fill="{CLOUD}"/>
<circle cx="400" cy="320" r="78" fill="{CLOUD}"/>
<rect x="150" y="330" width="280" height="90" rx="45" fill="{CLOUD}"/>
<path d="M185 435 L163 500 M265 435 L243 500 M345 435 L323 500" stroke="{RAIN}" stroke-width="20" stroke-linecap="round" fill="none"/>
</svg>
"""
    (OUT / "favicon.svg").write_text(svg, encoding="utf-8")
    print(f"已產生 {OUT / 'favicon.svg'}")
    make_png(OUT / "favicon.png", 512)
    make_png(OUT / "apple-touch-icon.png", 180)


if __name__ == "__main__":
    main()
