import datetime
import os
import feedparser
import yfinance as yf
from dotenv import load_dotenv
from google import genai
from linebot.v3.messaging import (
    ApiClient,
    Configuration,
    MessagingApi,
    BroadcastRequest,  # 修復：原本這裡漏掉了逗號
    TextMessage,
)

# 1. 優先載入與 app.py 同目錄下的 .env 檔案
load_dotenv()

# 2. 讀取環境變數
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
LINE_CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")

PORTFOLIO = ["0050.TW", "2330.TW", "8284.TWO"]

# 除錯防呆檢查
if not GEMINI_API_KEY:
    raise ValueError(
        "❌ 找不到 GEMINI_API_KEY！請檢查 .env 檔案是否放在與 app.py 相同的資料夾中。"
    )

gemini_client = genai.Client(api_key=GEMINI_API_KEY)
configuration = Configuration(access_token=LINE_CHANNEL_ACCESS_TOKEN)


def send_line_message(text: str):
    """將訊息透過 LINE 廣播給所有加好友的使用者"""
    try:
        with ApiClient(configuration) as api_client:
            line_bot_api = MessagingApi(api_client)
            # 使用 BroadcastRequest 群發給所有好友
            broadcast_request = BroadcastRequest(
                messages=[TextMessage(text=text)]
            )
            line_bot_api.broadcast(broadcast_request)
            print("✅ [LINE] 廣播訊息推播成功給所有好友！")
    except Exception as e:
        print(f"❌ [LINE] 廣播推播失敗，原因: {e}")


def get_stock_report() -> str:
    """抓取持股行情與配息資訊"""
    print("📈 正在抓取持股最新行情與股利資訊...")
    summary = "📊 【持股每日行情與股利摘要】\n"
    tw_time = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    summary += f"📅 產出時間：{tw_time.strftime('%Y-%m-%d %H:%M')}\n\n"

    for symbol in PORTFOLIO:
        try:
            ticker = yf.Ticker(symbol)
            hist = ticker.history(period="5d")

            if len(hist) < 2:
                summary += f"🔹 {symbol}: 暫無交易數據\n\n"
                continue

            latest_close = hist["Close"].iloc[-1]
            prev_close = hist["Close"].iloc[-2]
            change_pct = ((latest_close - prev_close) / prev_close) * 100
            volume = hist["Volume"].iloc[-1]

            dividends = ticker.dividends
            div_info = "無歷史配息紀錄"
            if not dividends.empty:
                last_div_date = dividends.index[-1]
                if getattr(last_div_date, "tzinfo", None) is not None:
                    last_div_date = last_div_date.tz_convert(None)

                div_datetime = getattr(
                    last_div_date, "to_pydatetime", lambda: last_div_date
                )()
                days_diff = (datetime.datetime.now() - div_datetime).days
                last_val = dividends.iloc[-1]
                date_str = last_div_date.strftime("%Y-%m-%d")

                if days_diff <= 30:
                    div_info = f"🚨 近 30 日除息：${last_val} 元 (除息日: {date_str})"
                else:
                    div_info = f"最新一次配息：${last_val} 元 (除息日: {date_str})"

            summary += f"🔹 {symbol}\n"
            summary += f"• 收盤價: ${latest_close:.2f} ({change_pct:+.2f}%)\n"
            summary += f"• 成交量: {volume:,}\n"
            summary += f"• 股利資訊: {div_info}\n\n"

        except Exception as e:
            summary += f"❌ {symbol} 抓取失敗: {e}\n\n"

    return summary


def get_macro_analysis_report() -> str:
    """抓取新聞並由 Gemini 生成總經分析"""
    print("🤖 正在抓取實時 Google News 並呼叫 Gemini 分析...")

    rss_url = "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    feed = feedparser.parse(rss_url)

    news_list = []
    links_formatted = ""

    for i, entry in enumerate(feed.entries[:5], 1):
        news_list.append(f"{i}. {entry.title}")
        links_formatted += f"🔗 {entry.title}\n{entry.link}\n\n"

    news_text = "\n".join(news_list)

    prompt = f"""
    以下是剛剛抓取到的最新國際與國內財經新聞標題：
    {news_text}

    請你扮演一位高度專業、客觀中立的財經分析師，根據上述新聞以及當前的全球總體經濟局勢，為我總結一份簡報：
    1. 【今日核心焦點摘要】（精煉整理 2~3 個核心重點）
    2. 【對股市 / 債市的客觀影響評估】
    
    要求：
    - 用字簡煉客觀中立，切勿使用誇大詞彙。
    - 排版清晰，適合在手機 LINE 上閱讀。
    """

    try:
        response = gemini_client.models.generate_content(
            model="gemini-flash-latest", contents=prompt
        )

        final_report = "🌐 【實時總經新聞與市場分析摘要】\n\n"
        final_report += response.text.strip() + "\n\n"
        final_report += "📰 【今日參考新聞來源連結】\n"
        final_report += links_formatted.strip()

        return final_report

    except Exception as e:
        return f"❌ Gemini 總經分析生成失敗，原因: {e}"


def run_daily_job():
    print("\n⏰ 開始執行每日股市與新聞簡報推播流程...")
    stock_msg = get_stock_report()
    send_line_message(stock_msg)

    macro_msg = get_macro_analysis_report()
    send_line_message(macro_msg)
    print("🎉 每日推播流程執行完成！\n")


if __name__ == "__main__":
    run_daily_job()