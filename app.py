import os
import time
import requests
import yfinance as yf
import google.generativeai as genai
from linebot.v3.messaging import Configuration, ApiClient, MessagingApi, BroadcastRequest, TextMessage

# 1. 設定 Gemini API
genai.configure(api_key=os.environ.get("GEMINI_API_KEY"))

# 2. 定義追蹤標的與中文名稱對照表
TRACKED_ASSETS = {
    "0050.TW": "元大台灣50",
    "0056.TW": "元大高股息",
    "00922.TW": "國泰台灣領袖50",
    "VOO": "先鋒標普500 ETF (美股)"
}

def shorten_url(long_url):
    """將新聞連結轉為 TinyURL 短網址"""
    if not long_url or not long_url.startswith("http"):
        return long_url
    try:
        api_url = f"https://tinyurl.com/api-create.php?url={requests.utils.quote(long_url)}"
        res = requests.get(api_url, timeout=5)
        if res.status_code == 200:
            return res.text.strip()
    except Exception as e:
        print(f"短網址轉換失敗: {e}")
    return long_url

def fetch_market_and_news(assets):
    """取得標的即時價格、漲跌幅及重點新聞"""
    market_lines = []
    news_lines = []
    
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
            
            if hasattr(stock, 'news') and stock.news:
                top_news = stock.news[0]
                title = top_news.get('title', '')
                raw_link = top_news.get('link', '')
                short_link = shorten_url(raw_link)
                if title and short_link:
                    news_lines.append(f"• [{name}] {title}\n  🔗 {short_link}")
                    
        except Exception as e:
            print(f"抓取 {ticker} ({name}) 發生錯誤: {e}")
            
    market_str = "\n".join(market_lines)
    news_str = "\n".join(news_lines) if news_lines else "目前無最新焦點新聞。"
    return market_str, news_str

def generate_comprehensive_report(market_data, news_data, max_retries=3, delay=5):
    """呼叫 Gemini 生成總經分析"""
    prompt = f"""
你是一位專業的資深量化與總經投資分析師。請根據下方提供的今日追蹤資產最新數據與相關新聞，產出一份結構嚴謹、分析深入且適合投資人快速閱讀的「每日金融與總經市場晨報」。

【今日追蹤標的即時行情】
{market_data}

【即時市場焦點新聞】
{news_data}

---
請依照以下格式與規範生成報告（語氣專業、精準客觀，排版保持條理）：

📊 【一、 市場核心脈動速覽】
- 總結台美股大盤今日整體動能與資金流向（結合美股 VOO 與台股 0050/00922/0056 的表現差異）。
- 歸納 2 點影響當前盤勢的關鍵總經指標。

🎯 【二、 核心標的深度點評】
請針對以下重點標的分項點評：
1. 0050 (元大台灣50) & 00922 (國泰台灣領袖50)
2. 0056 (元大高股息)
3. VOO (先鋒標普500)

⚠️ 【三、 總經風險與配置策略建議】
- 提示未來 1~2 週內需關注的重大財經事件。
- 給予穩健型與成長型投資人的資產配置與風險管理建議。
"""
    # 建議寫法（自動對應最新版 Flash 模型）：
    model = genai.GenerativeModel("gemini-1.5-flash-latest")
    for attempt in range(1, max_retries + 1):
        try:
            response = model.generate_content(prompt)
            return response.text
        except Exception as e:
            print(f"⚠️ 第 {attempt} 次呼叫 Gemini 失敗: {e}")
            if attempt < max_retries:
                time.sleep(delay * attempt)
            else:
                return f"❌ Gemini 分析生成失敗（已重試 {max_retries} 次）：{e}"

def send_line_broadcast(message_text):
    """透過 LINE Messaging API 廣播訊息給所有加入官方帳號的好友"""
    line_token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")
    if not line_token:
        print("⚠️ 未設定 LINE_CHANNEL_ACCESS_TOKEN，跳過推播。")
        return
        
    try:
        # LINE 訊息單則上限為 5000 字元，截斷以防超標報錯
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
    print("正在抓取行情數據與焦點新聞...")
    market_data, news_data = fetch_market_and_news(TRACKED_ASSETS)
    
    print("正在透過 Gemini 生成全面市場分析...")
    ai_analysis = generate_comprehensive_report(market_data, news_data)
    
    final_output = (
        f"📈 【每日資產與總經晨報】\n\n"
        f"【標的行情概覽】\n{market_data}\n\n"
        f"【焦點新聞速報】\n{news_data}\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"{ai_analysis}"
    )
    
    print("\n--- 準備推播訊息 ---")
    send_line_broadcast(final_output)

if __name__ == "__main__":
    main()