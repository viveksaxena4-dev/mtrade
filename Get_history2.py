import sqlite3
import pandas as pd
import upstox_client
import time
from datetime import datetime, date, timedelta
from config import ACCESS_TOKEN, DB_PATH, TRADE_QUANTITY
from dateutil import parser
import pytz

def convert_to_ist(timestamp_str):
    # Parse the ISO 8601 string with timezone offset
    dt = parser.isoparse(timestamp_str)

    # Convert to IST timezone explicitly
    ist = pytz.timezone('Asia/Kolkata')
    dt_ist = dt.astimezone(ist)

    return dt_ist

# === CONFIGURATION ===
CSV_FILE = 'symbol_list.csv'  # CSV file with column 'SYMBOL'

# === SETUP UPSTOX CLIENT ===
configuration = upstox_client.Configuration()
configuration.access_token = ACCESS_TOKEN
apiInstance = upstox_client.HistoryV3Api(upstox_client.ApiClient(configuration))

# === CONNECT TO SQLITE ===
conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# === TRUNCATE HISTORY TABLE BEFORE LOADING ===
cursor.execute("DELETE FROM historical_data")
conn.commit()
print("🧹 Cleared historical_data table before import.")

# === LOAD SYMBOLS FROM CSV ===
df = pd.read_csv(CSV_FILE)
symbols = df['SYMBOL'].dropna().unique().tolist()

# === CALCULATE DYNAMIC DATE RANGE ===
to_date = date.today()
from_date = to_date - timedelta(days=30)
to_date_str = to_date.strftime("%Y-%m-%d")
from_date_str = from_date.strftime("%Y-%m-%d")
print(f"📅 Fetching data from {from_date_str} to {to_date_str}")

# === FETCH AND INSERT HOURLY DATA ===
def fetch_and_insert(symbol):
    print(f"📡 Fetching: {symbol}")
    try:
        response = apiInstance.get_historical_candle_data1(
            instrument_key=symbol,
            unit="minutes",
            interval=1,
            from_date=from_date_str,
            to_date=to_date_str
        )
        candles = response.data.candles
        rows = []
        for candle in candles:
            # Handle both object-style and list-style formats
            if isinstance(candle, dict):
                timestamp = convert_to_ist(candle['timestamp'])
                open_price = candle['open']
                high_price = candle['high']
                low_price = candle['low']
                close_price = candle['close']
                volume = candle['volume']
            else:
                timestamp = convert_to_ist(candle[0])
                open_price = candle[1]
                high_price = candle[2]
                low_price = candle[3]
                close_price = candle[4]
                volume = candle[5]

            rows.append((
                            symbol,
                            timestamp.strftime("%Y-%m-%d %H:%M:%S"),  # ✅ Convert datetime to string
                            open_price,
                            high_price,
                            low_price,
                            close_price,
                            volume
                        ))


        cursor.executemany("""
            INSERT INTO historical_data (symbol, timestamp, open, high, low, close, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, rows)
        conn.commit()
        print(f"✅ Inserted {len(rows)} rows for {symbol}")
    except Exception as e:
        print(f"❌ Error for {symbol}: {e}")

# === FETCH AND INSERT HOURLY DATA ===
def interday_fetch_and_insert(symbol):
    print(f"📡 Fetching: {symbol}")
    try:
        response = apiInstance.get_intra_day_candle_data(
            instrument_key=symbol,
            unit="minutes",
            interval=1
        )
        candles = response.data.candles
        rows = []

        for candle in candles:
            # Handle both object-style and list-style formats
            if isinstance(candle, dict):
                timestamp = convert_to_ist(candle['timestamp'])
                open_price = candle['open']
                high_price = candle['high']
                low_price = candle['low']
                close_price = candle['close']
                volume = candle['volume']
            else:
                timestamp = convert_to_ist(candle[0])
                open_price = candle[1]
                high_price = candle[2]
                low_price = candle[3]
                close_price = candle[4]
                volume = candle[5]

            rows.append((symbol, timestamp, open_price, high_price, low_price, close_price, volume))

        cursor.executemany("""
            INSERT INTO historical_data (symbol, timestamp, open, high, low, close, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, rows)
        conn.commit()
        print(f"✅ Inserted {len(rows)} rows for {symbol}")
    except Exception as e:
        print(f"❌ Error for {symbol}: {e}")


# === PROCESS ALL SYMBOLS ===
for symbol in symbols:
    fetch_and_insert(symbol)
    interday_fetch_and_insert(symbol)
    time.sleep(0.5)  # Optional: throttle to avoid rate limits

cursor.close()
conn.close()
print("🎯 All symbols processed.")
