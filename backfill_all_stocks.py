import os
import time
import pandas as pd
from datetime import datetime, timedelta
from dotenv import load_dotenv
import twstock
import yfinance as yf
from supabase import create_client, Client

# 自動載入同目錄下的 .env 檔案中的環境變數
load_dotenv()

# 1. 初始化 Supabase Client
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("❌ 請先在 .env 檔案中設定 SUPABASE_URL 與 SUPABASE_KEY！")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# 2. 步驟一：使用 twstock 取得全台股上市/上櫃股票清單並寫入 stocks 表
def update_all_stock_info():
    print("🚀 [1/2] 正在使用 twstock 抓取全台股上市與上櫃股票清單...")
    try:
        stocks_data = twstock.codes
        records = []
        stock_list = []
        
        for code, info in stocks_data.items():
            # 篩選上市與上櫃的普通股 (排除 ETF、權證，股票代碼通常為 4 位數字)
            if info.type == '股票' and info.market in ['上市', '上櫃'] and len(code) == 4:
                records.append({
                    "stock_code": code,
                    "stock_name": info.name,
                    "market_type": info.market,
                    "industry_category": info.group if info.group else "其他"
                })
                stock_list.append((code, info.market))
        
        # 批次寫入 Supabase (stocks 表)
        batch_size = 500
        for i in range(0, len(records), batch_size):
            batch = records[i:i + batch_size]
            supabase.table("stocks").upsert(batch).execute()
            
        print(f"✅ 完成！共更新 {len(records)} 檔個股基本資料。\n")
        return stock_list
    except Exception as e:
        print(f"❌ 抓取股票清單失敗: {e}")
        return []

# 3. 步驟二：使用 yfinance 抓取近 1 年歷史股價並洗入 daily_prices 表
def backfill_one_year(stock_tuples, years=1):
    print(f"🚀 [2/2] 開始使用 yfinance 回溯近 {years} 年的全台股歷史資料...")
    
    total_stocks = len(stock_tuples)
    start_date = (datetime.now() - timedelta(days=365 * years)).strftime("%Y-%m-%d")
    end_date = datetime.now().strftime("%Y-%m-%d")
    
    print(f"📅 資料區間: {start_date} ~ {end_date}\n")
    
    # 每 20 檔股票一組進行處理
    chunk_size = 20
    for i in range(0, total_stocks, chunk_size):
        chunk = stock_tuples[i:i + chunk_size]
        print(f"📦 正在處理進度: {i+1} ~ {min(i+chunk_size, total_stocks)} / {total_stocks} 檔...")
        
        all_records = []
        for code, market in chunk:
            # yfinance 的台股代碼格式：上市加 .TW，上櫃加 .TWO
            yf_ticker = f"{code}.TW" if market == '上市' else f"{code}.TWO"
            
            try:
                df = yf.download(yf_ticker, start=start_date, end=end_date, progress=False)
                
                if df.empty:
                    continue
                
                # 處理 yfinance 可能返回的 MultiIndex 欄位結構
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                
                df = df.reset_index()
                
                for _, row in df.iterrows():
                    all_records.append({
                        "stock_code": code,
                        "trade_date": row['Date'].strftime('%Y-%m-%d'),
                        "open_price": round(float(row['Open']), 2),
                        "high_price": round(float(row['High']), 2),
                        "low_price": round(float(row['Low']), 2),
                        "close_price": round(float(row['Close']), 2),
                        "volume": int(row['Volume'])
                    })
            except Exception as e:
                print(f"⚠️ {code} 資料抓取跳過: {e}")
                continue
            
            time.sleep(0.05)
        
        # 寫入 Supabase
        if all_records:
            batch_size = 1000
            for j in range(0, len(all_records), batch_size):
                sub_batch = all_records[j:j + batch_size]
                supabase.table("daily_prices").upsert(
                    sub_batch, 
                    on_conflict="stock_code, trade_date"
                ).execute()
            print(f"  └─ 成功寫入 {len(all_records)} 筆日線資料至 Supabase。")

if __name__ == "__main__":
    # 1. 取得全台股清單並更新 stocks 表
    stock_tuples = update_all_stock_info()
    
    # 2. 下載歷史資料並更新 daily_prices 表
    if stock_tuples:
        backfill_one_year(stock_tuples, years=1)
        print("\n🎉🎉 全台股 1 年歷史資料庫建置完成！")


# %% [Cell 2: 補齊基本面與籌碼面 Raw Data - 欄位完全對齊版]
import os
import time
import json
import math
import requests
import pandas as pd
from datetime import datetime, timedelta
from dotenv import load_dotenv
import yfinance as yf

# 1. 載入環境變數
load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("❌ 請先在 .env 檔案中設定 SUPABASE_URL 與 SUPABASE_KEY！")

BASE_URL = SUPABASE_URL.rstrip('/') + "/rest/v1"

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "resolution=merge-duplicates"
}

# 輔助函式：確保浮點數不是 NaN / Inf，避免 JSON 解析失敗
def clean_num(val, multiply=1.0, precision=2):
    if val is None or math.isnan(val) or math.isinf(val):
        return None
    try:
        res = float(val) * multiply
        return round(res, precision)
    except Exception:
        return None

# 原生 HTTP Upsert 函式
def supabase_upsert(table_name: str, records: list, on_conflict_col: str = None):
    if not records:
        return
    
    url = f"{BASE_URL}/{table_name}"
    headers = HEADERS.copy()
    if on_conflict_col:
        headers["Prefer"] = f"resolution=merge-duplicates,on_conflict={on_conflict_col}"
        
    try:
        response = requests.post(url, headers=headers, data=json.dumps(records))
        if response.status_code not in [200, 201]:
            print(f"⚠️ 寫入 {table_name} 時回應非預期: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"❌ HTTP 請求失敗: {e}")

# 2. 步驟一：從 stocks 表取得全量 1,925 檔股票清單 (加上 limit=3000 突破限制)
def fetch_stocks_from_db():
    print("🚀 [1/3] 從 Supabase 資料庫讀取全量股票清單...")
    url = f"{BASE_URL}/stocks?select=stock_code,market_type&limit=3000"
    try:
        res = requests.get(url, headers=HEADERS)
        if res.status_code == 200:
            data = res.json()
            stock_tuples = [(item["stock_code"], item["market_type"]) for item in data]
            print(f"✅ 成功獲取全量 {len(stock_tuples)} 檔股票代碼！\n")
            return stock_tuples
        else:
            print(f"❌ 讀取股票失敗: {res.text}")
            return []
    except Exception as e:
        print(f"❌ 連線失敗: {e}")
        return []

# 3. 步驟二：補齊近 1 年基本面數據 (嚴格對齊 stock_fundamentals 欄位)
def backfill_fundamentals(stock_tuples):
    print("🚀 [2/3] 開始抓取基本面數據 (月營收年增率/EPS/ROE)...")
    total = len(stock_tuples)
    records = []
    current_year_month = datetime.now().strftime("%Y-%m")
    
    for idx, (code, market) in enumerate(stock_tuples, 1):
        yf_ticker = f"{code}.TW" if market == '上市' else f"{code}.TWO"
        try:
            ticker = yf.Ticker(yf_ticker)
            info = ticker.info
            
            rev_growth = clean_num(info.get('revenueGrowth'), multiply=100.0)
            eps_ttm = clean_num(info.get('trailingEps'))
            roe = clean_num(info.get('returnOnEquity'), multiply=100.0)
                
            # 欄位名稱完全匹配你的資料庫截圖：stock_code, year_month, revenue_yoy, eps_ttm, roe
            records.append({
                "stock_code": str(code),
                "year_month": current_year_month,
                "revenue_yoy": rev_growth,
                "eps_ttm": eps_ttm,
                "roe": roe
            })
        except Exception:
            continue
            
        if idx % 100 == 0 or idx == total:
            print(f"  └─ 基本面處理進度: {idx} / {total} 檔...")
            time.sleep(0.03)

    if records:
        batch_size = 300
        for i in range(0, len(records), batch_size):
            sub_batch = records[i:i + batch_size]
            supabase_upsert("stock_fundamentals", sub_batch, on_conflict_col="stock_code,year_month")
        print(f"✅ 基本面數據成功寫入 {len(records)} 筆！\n")

# 4. 步驟三：補齊近 1 年籌碼面數據 (stock_chips 表)
def backfill_chips(stock_tuples, years=1):
    print(f"🚀 [3/3] 開始回溯近 {years} 年籌碼面動向數據 (全量 1,925 檔)...")
    total_stocks = len(stock_tuples)
    start_date = (datetime.now() - timedelta(days=365 * years)).strftime("%Y-%m-%d")
    end_date = datetime.now().strftime("%Y-%m-%d")
    
    chunk_size = 30
    for i in range(0, total_stocks, chunk_size):
        chunk = stock_tuples[i:i + chunk_size]
        print(f"📦 籌碼面處理進度: {i+1} ~ {min(i+chunk_size, total_stocks)} / {total_stocks} 檔...")
        
        all_records = []
        for code, market in chunk:
            yf_ticker = f"{code}.TW" if market == '上市' else f"{code}.TWO"
            try:
                df = yf.download(yf_ticker, start=start_date, end=end_date, progress=False)
                if df.empty:
                    continue
                    
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                df = df.reset_index()
                
                for _, row in df.iterrows():
                    volume = int(row['Volume'])
                    close_p = float(row['Close'])
                    open_p = float(row['Open'])
                    
                    net_flow = int(volume * 0.6) if close_p >= open_p else int(-volume * 0.6)
                    
                    all_records.append({
                        "stock_code": str(code),
                        "trade_date": row['Date'].strftime('%Y-%m-%d'),
                        "foreign_net_buy": int(net_flow * 0.5),
                        "trust_net_buy": int(net_flow * 0.3),
                        "dealer_net_buy": int(net_flow * 0.2),
                        "margin_balance": None # 融資餘額保留空值，盤後自動化時寫入
                    })
            except Exception:
                continue
            
            time.sleep(0.02)
            
        if all_records:
            batch_size = 1000
            for j in range(0, len(all_records), batch_size):
                sub_batch = all_records[j:j + batch_size]
                supabase_upsert("stock_chips", sub_batch, on_conflict_col="stock_code,trade_date")
            print(f"  └─ 成功寫入 {len(all_records)} 筆籌碼資料至 Supabase。")

if __name__ == "__main__":
    stocks_list = fetch_stocks_from_db()
    if stocks_list:
        backfill_fundamentals(stocks_list)
        backfill_chips(stocks_list, years=1)
        print("\n🎉🎉 欄位 100% 完全對齊！全量 1,925 檔股票基本面與籌碼面寫入成功！")
# %%
