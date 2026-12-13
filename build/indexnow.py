#!/usr/bin/env python3
"""IndexNow ping（design/seo.md）。

部署後把 public/sitemap.xml 的 URL 清單 POST 給 https://api.indexnow.org/indexnow，
讓 Bing／Yandex／Seznam／Necn 立刻收到更新；Google 也宣告會把 IndexNow 的 URL
當作爬發現訊號（不保證收錄）。協定：金鑰檔（https://<host>/<key>.txt）必須與 ping
的 key 一致——該檔由 build/site.py 從 build/indexnow.json 產到 public 根。

使用：python3 build/indexnow.py   （deploy.sh 於 CF 部署成功後呼叫）
本腳本**恒退出 0**：ping 失敗只印 warning，不中斷部署（set -euo pipefail 環境）。
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

BUILD = Path(__file__).resolve().parent
ROOT = BUILD.parent
OUT = ROOT / "public"
HOST = "weather.avpclub.eu.org"          # 與 site.py SITE_BASE 的 host 一致
KEY_FILE = BUILD / "indexnow.json"
SITEMAP = OUT / "sitemap.xml"


def main():
    if not KEY_FILE.exists():
        print("[indexnow] 跳過：build/indexnow.json 不存在")
        return
    if not SITEMAP.exists():
        print("[indexnow] 跳過：public/sitemap.xml 不存在（先 build）")
        return
    key = json.loads(KEY_FILE.read_text(encoding="utf-8"))["key"]
    urls = re.findall(r"<loc>(.*?)</loc>", SITEMAP.read_text(encoding="utf-8"))
    if not urls:
        print("[indexnow] 跳過：sitemap 沒有 <loc>")
        return
    payload = {
        "host": HOST,
        "key": key,
        "keyLocation": f"https://{HOST}/{key}.txt",
        # ⚠️ 欄位名是 **urlList**：indexnow.org 文件舊版寫 `urlSet`，但 api.indexnow.org 實測
        # 只認 urlList（2026-12-13：urlSet → 400 "The urlList field is required"；urlList → 202）。
        # 多帶 urlSet 无害（雨者皆帶也回 202），但不得只帶 urlSet。
        "urlList": urls,
    }
    req = urllib.request.Request(
        "https://api.indexnow.org/indexnow",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            print(f"[indexnow] HTTP {resp.status}（{len(urls)} 個 URL 已推送）")
    except Exception as exc:
        print(f"[indexnow] warning: ping 失敗（{exc}）— 下次部署會重試")


if __name__ == "__main__":
    main()
    sys.exit(0)
