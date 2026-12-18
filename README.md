# Stock Market Automation｜AI 股市資訊自動化推播系統

## 專案介紹

本專案旨在降低每日蒐集股市行情與閱讀財經新聞的時間成本，透過 Python 整合金融數據、新聞來源與生成式 AI，將市場資訊整理為結構化的中文摘要，並透過 LINE 官方帳號定時推播。

## 核心功能

### 1. 台美股行情擷取

透過 yfinance 取得各標的最新可用交易日行情，計算價格漲跌與漲跌幅，並呈現成交量及除息相關資訊。

目前追蹤標的：

- 台灣加權指數（^TWII）
- 元大台灣50（0050）
- 台積電（2330）
- 國泰台灣領袖50（00922）
- 元大高股息（0056）
- Vanguard S&P 500 ETF（VOO）

### 2. 財經新聞蒐集與整理

- 透過 Yahoo 股市 RSS 擷取最多 5 則國際財經新聞。
- 整理新聞標題與來源連結。
- 透過 TinyURL 縮短網址，提升 LINE 訊息的閱讀體驗。

### 3. 生成式 AI 市場分析

串接 Google Gemini API，透過 Prompt Engineering 設計固定的分析架構，根據財經新聞標題生成以下內容：

- 當日核心財經焦點摘要。
- 股市及產業可能受到的影響。
- 債市、利率與資金流向的可能影響。

透過備援模型機制，在主要模型呼叫失敗時嘗試使用其他模型生成分析。

### 4. 自動化排程與 LINE 推播

使用 cron-job.org 作為外部排程服務，每週一至週五台灣時間 17:30，透過 GitHub REST API 觸發 GitHub Actions。

GitHub Actions 負責建立 Python 執行環境、安裝相關套件及執行主程式，最後透過 LINE Messaging API 將市場摘要廣播給官方帳號好友。

整體流程部署於雲端，無須維持本機電腦開機。

## 系統架構

```mermaid
flowchart TD
    A["cron-job.org<br/>平日 17:30（UTC+8）"] --> B["GitHub REST API"]
    B --> C["GitHub Actions"]
    C --> D["Python - app.py"]
    D --> E["yfinance<br/>台美股行情"]
    D --> F["Yahoo 股市 RSS<br/>財經新聞"]
    F --> G["Gemini API<br/>總經分析"]
    F --> H["TinyURL<br/>新聞短網址"]
    E --> I["整合市場資訊"]
    G --> I
    H --> I
    I --> J["LINE Messaging API"]
    J --> K["LINE 官方帳號好友"]
```
