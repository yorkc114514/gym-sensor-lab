# Gym Sensor Lab

健身房感測資料工具。

## 功能

- 固定 seed 的溫度、濕度與亮度模擬資料，每分鐘一筆。
- CSV 欄位驗證、重複時間與缺漏處理。
- 依起訖時間篩選並匯出 CSV，起點包含、終點不包含。
- 按日期、小時或裝置分檔，匯出 ZIP。
- 數值統計、資料覆蓋率與離線分析報告。
- 本機網頁查詢與下載。
- 感測圖表與資料預覽。
- DeepSeek 使用情況分析；API 無法使用時改產生離線報告。
- Markdown 與可列印 HTML 報告。

## 執行環境

Python 3.12，無第三方執行套件。

## 執行

```cmd
py -3 app.py serve
```

Ubuntu 將 `py -3` 換為 `python3`。

瀏覽器開啟 <http://127.0.0.1:8000>；Ctrl+C 停止服務。

## 資料

使用 2026/12/2 至 12/20 的模擬資料，共 27,340 筆，時區為 UTC+8。`is_simulated=true` 表示模擬資料；空白數值視為缺漏。

## 時間篩選

```cmd
py -3 app.py slice --start 2026-12-02T07:00 --end 2026-12-02T08:00 --output slice.csv
```

## DeepSeek

將 `.env.example` 複製為 `.env`，設定 `DEEPSEEK_API_KEY` 與 `DEEPSEEK_MODEL` 後重新啟動。只有生成 AI 報告時才呼叫 API；未設定金鑰時仍可使用離線報告。金鑰不加入版本管理。

報告根據指定時段的統計摘要整理可能原因。溫濕度與亮度無法確認實際人數或場地使用率。

## Docker

先建立 `.env`，再執行：

```cmd
docker compose up --build -d
```

`sensor_data` 與 `sensor_reports` volume 保存資料與報告。`docker compose down` 保留 volume；加上 `-v` 會移除資料。

## 測試

```cmd
py -3 -m unittest discover -s tests -v
```

## 固定時段查詢範例

`query_example.py` 讀取 `examples/query_window.json`，輸出指定時段的資料筆數及首尾時間。預設 07:00 至 08:00 為 60 筆。
