# logger.py

import sqlite3
import pandas as pd
from datetime import datetime
from config import logger, DB_PATH

def init_db():
    try:
        with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
            c = conn.cursor()

            c.execute('''
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY,
                    symbol TEXT,
                    action TEXT,
                    price REAL,
                    quantity INTEGER,
                    timestamp TEXT,
                    profit_loss REAL,
                    note TEXT,
                    broker_order_id TEXT,
                    strategy_tag TEXT,
                    product TEXT,
                    cost_per_share REAL,
                    invested_amount REAL,
                    return_amount REAL
                )
            ''')

            c.execute('''
                CREATE TABLE IF NOT EXISTS holdings (
                    id INTEGER PRIMARY KEY,
                    symbol TEXT,
                    action TEXT,
                    entry_price REAL,
                    quantity INTEGER,
                    entry_time TEXT,
                    peak_price REAL,
                    trough_price REAL,
                    status TEXT DEFAULT 'OPEN',
                    ltp REAL DEFAULT 0.0,
                    notes TEXT,
                    exit_time TEXT
                )
            ''')

            c.execute('''
                CREATE TABLE IF NOT EXISTS historical_data (
                    symbol TEXT,
                    timestamp TEXT,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume INTEGER
                )
            ''')

            # Helpful indices for performance and correctness
            c.execute('CREATE INDEX IF NOT EXISTS idx_holdings_symbol_status ON holdings(symbol, status)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_trades_symbol_time ON trades(symbol, timestamp)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_hist_symbol_time ON historical_data(symbol, timestamp)')

            conn.commit()
        logger.info("✅ DB initialized")
    except Exception as e:
        logger.error(f"❌ init_db error: {e}")
        raise

def log_trade(
    symbol,
    action,
    price,
    quantity,
    timestamp,
    profit_loss=None,
    note=None,
    broker_order_id=None,
    strategy_tag=None,
    product="INTRADAY",
    cost_per_share=None
):
    """
    Logs trades and updates holdings.
    - Ensures only the latest OPEN holding for a symbol is closed on SELL.
    - Stores cost_per_share and computed invested/return amounts.
    """
    try:
        invested_amount = price * quantity if action == "BUY" else None
        return_amount   = price * quantity if action == "SELL" else None

        with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
            c = conn.cursor()

            c.execute(
                '''
                INSERT INTO trades
                (symbol, action, price, quantity, timestamp,
                 profit_loss, note, broker_order_id, strategy_tag, product,
                 cost_per_share, invested_amount, return_amount)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    symbol, action, price, quantity, timestamp,
                    profit_loss, note, broker_order_id, strategy_tag, product,
                    cost_per_share, invested_amount, return_amount
                )
            )

            if action == 'BUY':
                # Open a new holding row
                c.execute(
                    '''
                    INSERT INTO holdings
                    (symbol, action, entry_price, quantity, entry_time,
                     peak_price, trough_price, ltp, status, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)
                    ''',
                    (symbol, action, price, quantity, timestamp, price, price, price, note)
                )
            elif action == 'SELL':
                # Close only the latest OPEN holding
                c.execute('''
                    SELECT id FROM holdings
                    WHERE symbol = ? AND status = 'OPEN'
                    ORDER BY id DESC LIMIT 1
                ''', (symbol,))
                row = c.fetchone()
                if row:
                    holding_id = row[0]
                    c.execute(
                        '''
                        UPDATE holdings
                        SET status = 'CLOSED',
                            ltp = ?,
                            exit_time = ?,
                            notes = ?
                        WHERE id = ?
                        ''',
                        (price, timestamp, note or "SELL logged", holding_id)
                    )
                else:
                    logger.warning(f"⚠️ SELL received but no OPEN holding for {symbol}")

            conn.commit()

        logger.info(
            f"📦 Trade: {symbol} {action} @ ₹{price:.2f} qty={quantity} "
            f"P&L={(profit_loss if profit_loss is not None else '-')}"
            f" note={note} cost/share={(f'₹{cost_per_share:.2f}' if cost_per_share else '-')}"
            f" invested={(f'₹{invested_amount:.2f}' if invested_amount else '-')}"
            f" return={(f'₹{return_amount:.2f}' if return_amount else '-')}"
        )
    except Exception as e:
        logger.error(f"❌ log_trade error {symbol}: {e}")
        raise

def get_open_holdings1():
    try:
        with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
            c = conn.cursor()
            c.execute('''
                SELECT symbol, action, entry_price, quantity, peak_price
                FROM holdings WHERE status = 'OPEN'
                ORDER BY id DESC
            ''')
            rows = c.fetchall()
        logger.info(f"📌 Open holdings: {len(rows)}")
        return rows
    except Exception as e:
        logger.error(f"❌ get_open_holdings1 error: {e}")
        return []

def get_open_holdings(instrument_token):
    try:
        with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
            c = conn.cursor()
            c.execute('''
                SELECT symbol, action, entry_price, quantity, peak_price
                FROM holdings WHERE status = 'OPEN' AND symbol = ?
                ORDER BY id DESC
            ''', (instrument_token,))
            rows = c.fetchall()
        logger.info(f"📌 Open holdings for {instrument_token}: {len(rows)}")
        return rows
    except Exception as e:
        logger.error(f"❌ get_open_holdings error {instrument_token}: {e}")
        return []

def insert_tick_to_db(symbol, ltp, day_high=None, day_low=None, close_price=None, timestamp=None, volume=None):
    ts = timestamp or str(datetime.now())
    try:
        ltp = float(ltp) if ltp is not None else 0.0
        high = float(day_high) if day_high is not None else ltp
        low = float(day_low) if day_low is not None else ltp
        close = float(close_price) if close_price is not None else ltp
        volume = int(volume) if volume is not None else 0

        with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
            c = conn.cursor()

            c.execute('''
                INSERT INTO historical_data (symbol, timestamp, open, high, low, close, volume)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (symbol, ts, ltp, high, low, close, volume))

            # Update LTP and peak/trough for all OPEN holdings for the symbol
            c.execute('''
                SELECT id, action, peak_price, trough_price FROM holdings
                WHERE symbol = ? AND status = 'OPEN'
            ''', (symbol,))
            rows = c.fetchall()

            for holding_id, action, peak_price, trough_price in rows:
                peak_price = float(peak_price) if peak_price is not None else ltp
                trough_price = float(trough_price) if trough_price is not None else ltp

                c.execute('UPDATE holdings SET ltp = ? WHERE id = ?', (ltp, holding_id))
                if action == 'BUY' and ltp > peak_price:
                    c.execute('UPDATE holdings SET peak_price = ? WHERE id = ?', (ltp, holding_id))
                elif action == 'SELL' and ltp < trough_price:
                    c.execute('UPDATE holdings SET trough_price = ? WHERE id = ?', (ltp, holding_id))

            conn.commit()

        logger.debug(f"📝 Tick inserted {symbol} ltp={ltp}")
    except Exception as e:
        logger.error(f"❌ insert_tick error {symbol}: {e}")
        return

def load_history(symbol, limit=60):
    try:
        query = '''
            SELECT timestamp, open, high, low, close, volume
            FROM historical_data
            WHERE symbol = ?
            ORDER BY timestamp DESC
            LIMIT ?
        '''
        with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
            df = pd.read_sql(query, conn, params=(symbol, limit))
        # Oldest to newest
        df = df[::-1]
        df.dropna(inplace=True)
        return df
    except Exception as e:
        logger.error(f"❌ load_history error {symbol}: {e}")
        return pd.DataFrame()
