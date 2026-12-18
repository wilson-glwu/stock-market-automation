# Stock AI Agent

用 Python 整理台美股行情與財經新聞，透過 LINE 官方帳號向好友廣播中文市場摘要。

## 報告內容

- **行情**　透過 yfinance 取得台灣加權指數、0050、2330、00922、0056 與 VOO 的收盤價、漲跌幅和成交量，並標註除息資訊。
- **新聞與分析**　從 Yahoo 股市 RSS 擷取最多 5 則新聞，附上原文連結，並由 Gemini 根據標題整理市場焦點與股債市可能受到的影響。

## 手動執行

1. 在 GitHub 的 **Settings → Secrets and variables → Actions** 新增兩個 Repository secrets，分別為 `GEMINI_API_KEY` 和 `LINE_CHANNEL_ACCESS_TOKEN`。
2. 前往 **Actions → Daily Stock Notification → Run workflow**，執行 `app.py`。成功送出後，LINE 官方帳號的好友會收到廣播。

另附獨立腳本 `backfill_all_stocks.py`，可將台股清單、歷史行情、基本面與籌碼資料寫入 Supabase。上述工作流程不會執行此腳本。

> AI 分析僅依據新聞標題生成，內容可能有誤，僅供參考。
