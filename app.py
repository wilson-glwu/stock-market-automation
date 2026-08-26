import os
import time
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
    "VOO": "先鋒標普500 ETF (美股)"
}

def shorten_url(long_url):
    """轉換為 TinyURL 短網址"""
    if not long_url or not long_url.startswith("http"):
        return long_url
    try:
        api_url = f"https://tinyurl.com/api-create.php?url={requests.utils.quote(long_url)}"
        res = requests.get(api_url, timeout=5)
        if res.status_code == 200:
            return res.text.strip()
    except Exception:
        pass
    return long_url

def fetch_market_data(assets):
    """依序抓取行情數據"""
    market_lines = []
    for ticker, name in assets.items():
        try:
            stock = yf.Ticker(ticker)
            hist = stock.history(period="5d")
            if not hist.empty:
                latest = hist.iloc[-1]
                prev = hist.iloc[-2] if len(hist) > 1 else latest
                close_price = latest['Close']
                change = close_price - prev['Close']
                pct_change = (change / prev['Close']) * 100
                
                if ticker.startswith("^"):
                    market_type = "指數"
                elif ticker.endswith(".TW"):
                    market_type = "台股"
                else:
                    market_type = "美股"
                    
                market_lines.append(
                    f"• [{market_type}] {name} ({ticker}): {close_price:.2f} ({change:+.2f}, {pct_change:+.2f}%)"
                )
        except Exception as e:
            print(f"抓取 {ticker} ({name}) 發生錯誤: {e}")
            
    return "\n".join(market_lines)

def fetch_rss_news():
    """抓取即時焦點財經新聞 RSS（擴充為 5 篇）"""
    news_lines = []
    rss_url = "https://tw.stock.yahoo.com/rss?category=intl-markets"
    feed = feedparser.parse(rss_url)
    
    # 取前 5 篇最新新聞
    for entry in feed.entries[:5]:
        title = entry.title
        short_link = shorten_url(entry.link)
        news_lines.append(f"• {title}\n  🔗 {short_link}")
        
    return "\n".join(news_lines) if news_lines else "今日無重大即時外電。"

def generate_news_macro_report(news_data):
    """純粹針對 5 篇新聞進行深度的總經與市場趨勢解讀"""
    prompt = f"""
你是一位專業的資深總體經濟與金融市場分析師。請根據下方擷取的【今日 5 則焦點財經新聞】，產出一份深入、客觀且條理分明的「每日全球總經與市場趨勢晨報」。

【即時焦點新聞】
{news_data}

---
請依照以下格式進行解析（語氣精準專業，排版保持條理）：

📊 【一、 全球總經核心脈動】
- 綜合上述 5 則新聞，歸納出當前市場最關注的 2~3 個核心主題（如：科技/AI 資本支出、利率與貨幣政策、地緣政治或供應鏈變動）。

🧭 【二、 股債與產業趨勢影響】
- 分析這些事件對於整體股票市場（科技權值、大盤走勢）及總體投資氛圍帶來的潛在利多或利空影響。

⚠️ 【三、 風險觀察與未來焦點】
- 提示投資人近期需持續追蹤的重大總經指標或潛在市場風險。
"""

    models_to_try = [
        "models/gemini-1.5-flash",
        "models/gemini-1.5-pro",
        "models/gemini-2.0-flash",
        "gemini-1.5-flash",
        "gemini-1.5-pro"
    ]
    
    last_error = ""
    for model_name in models_to_try:
        try:
            print(f"🤖 嘗試調用模型: {model_name}...")
            model = genai.GenerativeModel(model_name)
            response = model.generate_content(prompt)
            if response and response.text:
                return response.text
        except Exception as e:
            print(f"⚠️ 模型 {model_name} 失敗: {e}")
            last_error = str(e)
            time.sleep(1)
            
    return f"❌ Gemini 總經分析生成失敗：{last_error}"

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
    print("1. 抓取行情數據（依指定順序）...")
    market_data = fetch_market_data(TRACKED_ASSETS)
    
    print("2. 抓取焦點新聞（5 篇）...")
    news_data = fetch_rss_news()
    
    print("3. 生成純新聞總經 AI 深度晨報...")
    ai_analysis = generate_news_macro_report(news_data)
    
    final_output = (
        f"📈 【每日資產與總經晨報】\n\n"
        f"【標的行情概覽】\n{market_data}\n\n"
        f"【焦點新聞速報】\n{news_data}\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"{ai_analysis}"
    )
    
    print("\n--- 產出成果與推播 ---\n")
    print(final_output)
    send_line_broadcast(final_output)

if __name__ == "__main__":
    main()