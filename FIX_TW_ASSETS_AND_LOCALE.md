# 台灣繁體資料與圖片修正

這個修正版處理兩個已確認的問題：

1. 新同步的英雄、裝備、海克斯與羈絆資料改由 Riot Data Dragon `zh_TW` 取得，不再把 `zh_CN` 簡轉繁當成台服翻譯。
2. 發佈打包時主動下載英雄頭像、裝備圖示及海克斯圖示，再將圖片快取放進 portable `TDE/data/assets`。若下載數量不足，打包會中止，不會再產生「成功但沒有圖片」的壓縮包。

## Windows 建置

1. 解壓本 ZIP 到新的資料夾（不要覆蓋原版）。
2. 執行 `install.cmd`（若 `.venv` 已存在且套件完整，可略過）。
3. 確認電腦可連線至 Riot Data Dragon。
4. 執行 `build_release.cmd`。
5. 必須看到 `zh_TW ... localized` 和 `Visual assets: champions=... items=... augments=...`，並且各項數量達標，才會繼續打包。
6. 成品位於 `dist\TDE_Win64_Portable.zip`，解壓後執行 `TDE\TDE.exe`。

注意：目前此修正版已完成源碼修改與本地單元測試；此執行環境無法連線下載 Riot 圖片，也不是 Windows，因此沒有在此處產生或宣稱已驗證 Windows EXE。請在 Windows 建置時讓腳本完成實際下載及 Smoke Test。
