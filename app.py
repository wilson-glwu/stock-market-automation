import os
import time
import pandas as pd
import requests
import feedparser
import yfinance as yf
import google.generativeai as genai
from linebot.v3.messaging import Configuration, ApiClient, MessagingApi, BroadcastRequest, TextMessage

# 1. 設定 Gemini API
genai.configure(api_key=os.environ.get("GEMINI_API_KEY"))

# 2. 定義追蹤標的（嚴格依照指定順序）
TRACKED_ASSETS = {
    "^TWII": "加權指數 (大盤)",
    "0050.TW": "元大台灣50",
    "2330.TW": "台積電",
    "00922.TW": "國泰台灣領袖50",
    "0056.TW": "元大高股息",
    "VOO": "先鋒標普500 ETF"
}


def shorten_url(long_url):
    """轉換為 TinyURL 短網址"""
    if not long_url or not long_url.startswith("http"):
        return long_url
    try:
        api_url = f"https://tinyurl.com/api-create.php?url={requests.utils.quote(long_url)}"
        res = requests.get(api_url, timeout=5)
        if res.status_code == 200 and res.text.strip().startswith("http"):
            return res.text.strip()
    except Exception:
        pass
    return long_url


def get_dividend_for_date(stock, latest_idx, raw_div_val):
    """
    取得最新交易日股利：優先使用 history 的 Dividends，若為 0 則從 stock.dividends 比對日期
    """
    div = float(raw_div_val) if pd.notna(raw_div_val) else 0.0
    if div > 0:
        return div

    try:
        divs = stock.dividends
        if divs is not None and not divs.empty:
            latest_date_str = pd.Timestamp(latest_idx).strftime("%Y-%m-%d")
            matched = divs[divs.index.strftime("%Y-%m-%d") == latest_date_str]
            if not matched.empty:
                return float(matched.iloc[-1])
    except Exception:
        pass

    return 0.0


def fetch_market_data(assets):
    """
    抓取行情數據（關閉自動還原股息，補強股利偵測與除息標註）
    """
    market_blocks = []

    for ticker, name in assets.items():
        try:
            stock = yf.Ticker(ticker)
            hist = stock.history(period="5d", auto_adjust=False)
            hist = hist.dropna(subset=["Close"])

            if not hist.empty:
                latest_idx = hist.index[-1]
                latest = hist.iloc[-1]
                prev = hist.iloc[-2] if len(hist) > 1 else latest

                close_price = float(latest["Close"])
                prev_close = float(prev["Close"])
                change = close_price - prev_close
                pct_change = (change / prev_close) * 100 if prev_close != 0 else 0.0

                raw_vol = latest.get("Volume", 0)
                volume = int(raw_vol) if pd.notna(raw_vol) else 0
                vol_str = f"{volume:,}" if volume > 0 else "N/A"

                div = get_dividend_for_date(stock, latest_idx, latest.get("Dividends", 0))
                if div > 0:
                    div_note = f" [除息 ${div:g}]"
                    # 若 Yahoo 已將 prev_close 扣掉股息作為除息參考價，還原前一日實際收盤價供參考
                    raw_prev_close = prev_close + div
                    raw_change = close_price - raw_prev_close
                    raw_pct = (raw_change / raw_prev_close) * 100 if raw_prev_close != 0 else 0.0
                    ex_div_line = f"\n• 除息參考價推估前收: ${raw_prev_close:.2f} ({raw_change:+.2f}, {raw_pct:+.2f}%)"
                else:
                    div_note = ""
                    ex_div_line = ""

                block = (
                    f"🔹 {ticker} {name}{div_note}\n"
                    f"• 收盤價: ${close_price:.2f} ({change:+.2f}, {pct_change:+.2f}%)\n"
                    f"• 成交量: {vol_str}{ex_div_line}"
                )
                market_blocks.append(block)
            else:
                market_blocks.append(f"🔹 {ticker} {name}\n• 查無有效收盤資料")
        except Exception as e:
            print(f"抓取 {ticker} ({name}) 發生錯誤: {e}")
            market_blocks.append(f"🔹 {ticker} {name}\n• 抓取失敗")

    return "\n\n".join(market_blocks)


def fetch_rss_news():
    """抓取 5 則焦點新聞並產出乾淨的標題與連結"""
    rss_url = "https://tw.stock.yahoo.com/rss?category=intl-markets"
    feed = feedparser.parse(rss_url)

    entries = getattr(feed, "entries", [])[:5]
    if not entries:
        return "目前無可用新聞標題", "• 暫無焦點新聞"

    news_items = []
    news_lines_for_display = []

    for entry in entries:
        title = getattr(entry, "title", "無標題").strip()
        link = getattr(entry, "link", "").strip()
        short_link = shorten_url(link)
        news_items.append(title)
        news_lines_for_display.append(f"• {title}\n  🔗 {short_link}")

    news_titles_str = "\n".join([f"{i+1}. {t}" for i, t in enumerate(news_items)])
    news_display_str = "\n".join(news_lines_for_display)

    return news_titles_str, news_display_str


def generate_macro_analysis(news_titles):
    """使用可用模型生成總經文本分析"""
    prompt = f"""
你是一位專業的金融總經分析師。請根據下方提供的【今日 5 則焦點財經新聞】，產出結構嚴謹、分析深刻的市場評估。

【最新財經焦點新聞清單】
{news_titles}

---
請務必嚴格依照以下格式與語氣生成（不要自行增加其他無關的大標題）：

🌐 【實時總經新聞與市場分析摘要】

【最新財經焦點與市場評估】

📌 一、 今日核心焦點摘要

1. [核心主題一]：
[從新聞中提煉的深入摘要分析]

2. [核心主題二]：
[從新聞中提煉的深入摘要分析]

3. [核心主題三]：
[從新聞中提煉的深入摘要分析]

---

📊 二、 對股市 / 債市客觀影響評估

【股市影響】
- [分析大盤、科技權值股或類股輪動的具體影響]
- [分析資金風險偏好與盤面結構變化]

【債市與資金面影響】
- [分析對公債殖利率、降息/升息預期或避險情緒的影響]
- [分析市場流動性或資金配置動向]
"""
    models_to_try = [
        "gemini-3.6-flash",
        "gemini-3.7-flash",
    ]

    for model_name in models_to_try:
        try:
            print(f"🤖 正在調用模型: {model_name}...")
            model = genai.GenerativeModel(model_name)
            response = model.generate_content(prompt)
            text = getattr(response, "text", None)
            if text and text.strip():
                return text.strip()
        except Exception as e:
            print(f"⚠️ 模型 {model_name} 失敗: {e}")
            time.sleep(1)

    return "❌ Gemini 分析生成失敗，請檢查 API 模型權限。"


def send_line_broadcast(message_text):
    """發送 LINE 推播訊息"""
    line_token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")
    if not line_token:
        print("⚠️ 未設定 LINE_CHANNEL_ACCESS_TOKEN，跳過推播。")
        return

    try:
        safe_text = message_text[:4900]
        configuration = Configuration(access_token=line_token)
        with ApiClient(configuration) as api_client:
            line_bot_api = MessagingApi(api_client)
            broadcast_request = BroadcastRequest(messages=[TextMessage(text=safe_text)])
            line_bot_api.broadcast(broadcast_request)
            print("✅ LINE 訊息廣播成功發送！")
    except Exception as e:
        print(f"❌ LINE 訊息發送失敗: {e}")


def main():
    print("1. 抓取行情數據（條列排版與成交量）...")
    market_data = fetch_market_data(TRACKED_ASSETS)

    print("2. 抓取焦點新聞（5 篇）...")
    news_titles, news_display = fetch_rss_news()

    print("3. 生成總經文本分析...")
    ai_analysis = generate_macro_analysis(news_titles)

    final_output = (
        f"📈 【每日行情概覽】\n\n"
        f"{market_data}\n\n"
        f"━━━━━━━━━━━━━━━\n\n"
        f"{ai_analysis}\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"📰 【即時焦點新聞連結】\n\n"
        f"{news_display}"
    )

    print("\n--- 產出成果 ---\n")
    print(final_output)
    send_line_broadcast(final_output)


if __name__ == "__main__":
    main()
