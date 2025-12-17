# indicator_engine.py

import pandas as pd
from config import logger

try:
    import talib
    TALIB_AVAILABLE = True
except Exception:
    TALIB_AVAILABLE = False
    logger.warning("⚠️ TA-Lib not available; using pandas fallbacks")

def _wilder_ewm(series, period):
    return series.ewm(alpha=1/period, adjust=False).mean()

def _pandas_indicators(df, ema_period, rsi_period, sma_period, bbands_period,
                       macd_fast, macd_slow, macd_signal, atr_period=14):
    out = df.copy()
    out['ema'] = out['close'].ewm(span=ema_period, adjust=False).mean()
    out['sma'] = out['close'].rolling(window=sma_period).mean()

    delta = out['close'].diff()
    up = delta.clip(lower=0)
    down = -delta.clip(upper=0)
    roll_up = _wilder_ewm(up, rsi_period)
    roll_down = _wilder_ewm(down, rsi_period)
    rs = roll_up / (roll_down.replace(0, 1e-9))
    out['rsi'] = 100 - (100 / (1 + rs))

    ema_fast = out['close'].ewm(span=macd_fast, adjust=False).mean()
    ema_slow = out['close'].ewm(span=macd_slow, adjust=False).mean()
    macd = ema_fast - ema_slow
    macd_signal_series = macd.ewm(span=macd_signal, adjust=False).mean()
    out['macd'] = macd
    out['macd_signal'] = macd_signal_series

    rolling = out['close'].rolling(window=bbands_period)
    out['bb_middle'] = rolling.mean()
    std = rolling.std()
    out['bb_upper'] = out['bb_middle'] + 2 * std
    out['bb_lower'] = out['bb_middle'] - 2 * std

    # ATR fallback (Wilder smoothing)
    high = pd.to_numeric(out.get("high"), errors="coerce")
    low = pd.to_numeric(out.get("low"), errors="coerce")
    close = out['close']
    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    out['atr'] = _wilder_ewm(tr, atr_period)

    return out

def calculate_indicators(df, ema_period=20, rsi_period=14,
                         macd_fast=6, macd_slow=13, macd_signal=5,
                         sma_period=20, bbands_period=20, atr_period=14,
                         drop_na=True, symbol=None):
    df = df.copy()
    # Enforce numeric types
    df['close'] = pd.to_numeric(df['close'], errors='coerce')
    df['high'] = pd.to_numeric(df.get('high'), errors='coerce')
    df['low'] = pd.to_numeric(df.get('low'), errors='coerce')

    logger.info(f"🔎 Raw history for {symbol}: rows={len(df)}, "
                f"cols={list(df.columns)}, head={df.head(3).to_dict('records')}")

    if TALIB_AVAILABLE:
        df['ema'] = talib.EMA(df['close'], timeperiod=ema_period)
        df['rsi'] = talib.RSI(df['close'], timeperiod=rsi_period)
        macd, macdsignal, _ = talib.MACD(df['close'],
                                         fastperiod=macd_fast,
                                         slowperiod=macd_slow,
                                         signalperiod=macd_signal)
        df['macd'] = macd
        df['macd_signal'] = macdsignal
        df['sma'] = talib.SMA(df['close'], timeperiod=sma_period)
        upper, middle, lower = talib.BBANDS(df['close'], timeperiod=bbands_period)
        df['bb_upper'], df['bb_middle'], df['bb_lower'] = upper, middle, lower
        df['atr'] = talib.ATR(df['high'], df['low'], df['close'], timeperiod=atr_period)
    else:
        df = _pandas_indicators(df, ema_period, rsi_period, sma_period,
                                bbands_period, macd_fast, macd_slow, macd_signal,
                                atr_period=atr_period)

    # Normalize column names
    df.rename(columns=lambda c: c.strip().lower(), inplace=True)

    if drop_na:
        # Enforce numeric types for required columns
        for col in ['close', 'rsi', 'atr']:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')
        # Forward/backward fill required columns
        df[['close','rsi','atr']] = df[['close','rsi','atr']].ffill().bfill()
        # Drop rows where any required column is still NaN
        before_drop = len(df)
        df.dropna(subset=['close','rsi','atr'], inplace=True)
        after_drop = len(df)
        if before_drop != after_drop:
            logger.debug(f"🧹 Dropped {before_drop - after_drop} rows with NaN in required cols "
                         f"for {symbol}")

    # Debug log: last row indicators + column names
    if not df.empty:
        last = df.iloc[-1]
        logger.info(f"📊 Indicators for {symbol or 'unknown'}: "
                    f"close={last.get('close')}, rsi={last.get('rsi')}, atr={last.get('atr')} "
                    f"cols={list(df.columns)} dtypes={df.dtypes.to_dict()}")

    return df
