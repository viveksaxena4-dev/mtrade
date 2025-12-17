# get_history.py
import sqlite3
import pandas as pd
import upstox_client
import time
from datetime import date, timedelta
from config import ACCESS_TOKEN, DB_PATH, logger
from dateutil import parser
import pytz

def convert_to_ist(timestamp_str):
    try:
        dt = parser.isoparse(str(timestamp_str))
        ist = pytz.timezone('Asia/Kolkata')
        return dt.astimezone(ist)
    except Exception:
        # fallback: return as naive UTC string
        return pd.to_datetime(timestamp_str, errors="coerce")

def load_history():
    """
    Reloads historical_data table for all symbols in symbol_list.csv.
    Returns True if successful.
    """
    CSV_FILE = 'symbol_list.csv'
    configuration = upstox_client.Configuration()
    configuration.access_token = ACCESS_TOKEN
    apiInstance = upstox_client.HistoryV3Api(upstox_client.ApiClient(configuration))

    df = pd.read_csv(CSV_FILE)
    # Prefer instrument_key column if available
    if "INSTRUMENT_KEY" in df.columns:
        symbols = df['INSTRUMENT_KEY'].dropna().unique().tolist()
    else:
        symbols = df['Symbol'].dropna().unique().tolist()

    to_date = date.today()
    from_date = to_date - timedelta(days=30)
    to_date_str = to_date.strftime("%Y-%m-%d")
    from_date_str = from_date.strftime("%Y-%m-%d")
    logger.info(f"📅 Fetching data from {from_date_str} to {to_date_str}")
    
    # ✅ Clear table once before inserting fresh data
    with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
        c = conn.cursor()
        c.execute("DELETE FROM historical_data")
        conn.commit()
    logger.info("🧹 Cleared historical_data table before reload")

    def fetch_and_insert(symbol):
        logger.info(f"📡 Fetching history: {symbol}")
        rows = []
        try:
            response = apiInstance.get_historical_candle_data1(
                instrument_key=str(symbol),
                unit="minutes",
                interval=1,
                from_date=from_date_str,
                to_date=to_date_str
            )
            candles = getattr(response, "data", {}).candles if response else []
            for candle in candles:
                try:
                    if isinstance(candle, dict):
                        ts = convert_to_ist(candle.get('timestamp'))
                        open_price = candle.get('open')
                        high_price = candle.get('high')
                        low_price = candle.get('low')
                        close_price = candle.get('close')
                        volume = candle.get('volume')
                    else:
                        ts = convert_to_ist(candle[0])
                        open_price, high_price, low_price, close_price, volume = candle[1:6]
                    rows.append((symbol, str(ts), open_price, high_price, low_price, close_price, volume))
                except Exception:
                    continue
            with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
                c = conn.cursor()
                c.executemany("""
                    INSERT INTO historical_data (symbol, timestamp, open, high, low, close, volume)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, rows)
                conn.commit()
            logger.info(f"✅ Inserted {len(rows)} rows for {symbol}")
        except Exception as e:
            logger.error(f"❌ Error fetching {symbol}: {e}")

    def intraday_fetch_and_insert(symbol):
        logger.info(f"📡 Fetching intraday: {symbol}")
        rows = []
        try:
            response = apiInstance.get_intra_day_candle_data(
                instrument_key=str(symbol),
                unit="minutes",
                interval=1
            )
            candles = getattr(response, "data", {}).candles if response else []
            for candle in candles:
                try:
                    if isinstance(candle, dict):
                        ts = convert_to_ist(candle.get('timestamp'))
                        open_price = candle.get('open')
                        high_price = candle.get('high')
                        low_price = candle.get('low')
                        close_price = candle.get('close')
                        volume = candle.get('volume')
                    else:
                        ts = convert_to_ist(candle[0])
                        open_price, high_price, low_price, close_price, volume = candle[1:6]
                    rows.append((symbol, str(ts), open_price, high_price, low_price, close_price, volume))
                except Exception:
                    continue
            with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
                c = conn.cursor()
                c.executemany("""
                    INSERT INTO historical_data (symbol, timestamp, open, high, low, close, volume)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, rows)
                conn.commit()
            logger.info(f"✅ Inserted {len(rows)} intraday rows for {symbol}")
        except Exception as e:
            logger.error(f"❌ Error intraday {symbol}: {e}")

    for symbol in symbols:
        fetch_and_insert(symbol)
        intraday_fetch_and_insert(symbol)
        time.sleep(0.5)

    logger.info("🎯 All symbols processed.")
    return True
