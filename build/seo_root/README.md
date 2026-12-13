# seo_root/ — 搜尋引擎站長驗證檔放置處

把 Google / Bing / Yandex 站長工具發的**檔案驗證檔**原樣放進這個資料夾
（例：`googleabc123.html`、`BingSiteAuth.xml`、`yandex-1a2b3c4d5e6f.html`）。
`build/site.py` 的 `build_misc_files()` 只會把**檔名前綴符合白名單**
（`google`／`yandex`／`BingSiteAuth`）的檔案原樣複製到網站根；其他檔案一律不動，
避免誤把金鑰或備份推上公開站。

驗證一次就好：檔放在這裡後，之後每期 cron build 都會帶著它。
機制與各站操作步驟 → `design/seo.md`。

注意：本 README 不会被複製（檔名不在白名單）。
