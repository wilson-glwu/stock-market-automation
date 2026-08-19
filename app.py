import os
import time
import requests
import feedparser
import yfinance as yf
import google.generativeai as genai
from linebot.v3.messaging import Configuration, ApiClient, MessagingApi, BroadcastRequest, TextMessage

# 1. 設定 Gemini API
genai.configure(api_key=os.environ.get("GEMINI_API_KEY"))

# 2. 定義追蹤標的與中文名稱
TRACKED_ASSETS = {
    "0050.TW": "元大台灣50",
    "0056.TW": "元大高股息",
    "00922.TW": "國泰台灣領袖50",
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
    """抓取標的行情"""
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
                market_type = "美股" if not ticker.endswith(".TW") else "台股"
                market_lines.append(
                    f"• [{market_type}] {name} ({ticker}): {close_price:.2f} ({change:+.2f}, {pct_change:+.2f}%)"
                )
        except Exception as e:
            print(f"抓取 {ticker} 行情錯誤: {e}")
    return "\n".join(market_lines)

def fetch_fallback_news():
    """抓取即時焦點財經新聞（支援 RSS 備援，解決 yfinance ETF 無新聞問題）"""
    news_lines = []
    # 使用 Yahoo 財經總經 RSS 作為穩定資料源
    rss_url = "https://tw.stock.yahoo.com/rss?category=intl-markets"
    feed = feedparser.parse(rss_url)
    
    for entry in feed.entries[:3]:
        title = entry.title
        short_link = shorten_url(entry.link)
        news_lines.append(f"• {title}\n  🔗 {short_link}")
        
    return "\n".join(news_lines) if news_lines else "今日無重大即時外電。"

def generate_comprehensive_report(market_data, news_data, max_retries=3):
    """自動適配可用模型的 Gemini 生成函式"""
    prompt = f"""
你是一位專業的金融分析師。請根據以下今日追蹤行情與財經新聞，生成一份清晰精準的「每日資產與總經晨報」：

【今日追蹤標的即時行情】
{market_data}

【即時市場焦點新聞】
{news_data}

請提供以下三部分分析（請精簡扼要、排版清晰）：
1. 📊 市場核心動能與資金趨勢（結合美股 VOO 與台股 0050/00922/0056）
2. 🎯 核心標的點評（市值型 0050/00922 vs 高股息 0056 的配置建議）
3. ⚠️ 近期重大總經風險與觀察點
"""
    # 候選模型清單（依優先順序嘗試）
    candidate_models = [
        "gemini-1.5-pro",
        "gemini-1.5-flash-latest",
        "gemini-2.0-flash",
        "gemini-1.5-pro-latest"
    ]
    
    # 嘗試從帳號動態抓取支援的模型
    target_model_name = None
    try:
        available_models = [
            m.name for m in genai.list_models() 
            if "generateContent" in m.supported_generation_methods
        ]
        # 優先尋找 flash 或 pro
        for cand in candidate_models:
            for avail in available_models:
                if cand in avail:
                    target_model_name = avail
                    break
            if target_model_name:
                break
        
        # 若清單比對不到，直接取第一個可用模型
        if not target_model_name and available_models:
            target_model_name = available_models[0]
    except Exception as e:
        print(f"⚠️ 取得可用模型清單失敗，將使用預設名稱: {e}")
        target_model_name = "gemini-1.5-pro"

    print(f"🤖 正在使用 Gemini 模型端點: {target_model_name}")
    model = genai.GenerativeModel(target_model_name)

    for attempt in range(1, max_retries + 1):
        try:
            response = model.generate_content(prompt)
            return response.text
        except Exception as e:
            print(f"⚠️ 第 {attempt} 次生成失敗: {e}")
            if attempt < max_retries:
                time.sleep(3 * attempt)
            else:
                return f"❌ Gemini 分析生成失敗：{e}"

def send_line_broadcast(message_text):
    """發送 LINE 訊息廣播"""
    line_token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")
    if not line_token:
        print("⚠️ 未設定 LINE_CHANNEL_ACCESS_TOKEN，跳過推播。")
        return
    try:
        configuration = Configuration(access_token=line_token)
        with ApiClient(configuration) as api_client:
            line_bot_api = MessagingApi(api_client)
            broadcast_request = BroadcastRequest(messages=[TextMessage(text=message_text[:4900])])
            line_bot_api.broadcast(broadcast_request)
            print("✅ LINE 訊息廣播發送成功！")
    except Exception as e:
        print(f"❌ LINE 訊息發送失敗: {e}")

def main():
    print("1. 抓取行情數據...")
    market_data = fetch_market_data(TRACKED_ASSETS)
    
    print("2. 抓取財經焦點新聞...")
    news_data = fetch_fallback_news()
    
    print("3. 生成 AI 總經分析...")
    ai_analysis = generate_comprehensive_report(market_data, news_data)
    
    final_output = (
        f"📈 【每日資產與總經晨報】\n\n"
        f"【標的行情概覽】\n{market_data}\n\n"
        f"【焦點新聞速報】\n{news_data}\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"{ai_analysis}"
    )
    
    print("\n--- 準備發送 ---\n")
    print(final_output)
    send_line_broadcast(final_output)

if __name__ == "__main__":
    main()