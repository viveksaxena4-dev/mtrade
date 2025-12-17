#analytics.py

import pandas as pd

def calculate_atr(df, period=14):
    """
    Calculate Average True Range (ATR).
    Returns latest ATR value rounded to 2 decimals, or 0.0 if insufficient data.
    """
    if df is None or df.empty or len(df) < period + 1:
        return 0.0

    df = df.copy()
    df['H-L'] = df['high'] - df['low']
    df['H-PC'] = (df['high'] - df['close'].shift(1)).abs()
    df['L-PC'] = (df['low'] - df['close'].shift(1)).abs()
    df['TR'] = df[['H-L', 'H-PC', 'L-PC']].max(axis=1)

    atr_series = df['TR'].rolling(window=period).mean()
    if atr_series.dropna().empty:
        return 0.0

    return round(float(atr_series.iloc[-1]), 2)


def estimate_expected_move(df, atr_period=10, range_lookback=5, volume_boost=True):
    """
    Estimate expected intraday move using ATR, recent range, and optional volume multiplier.
    Returns rounded float, or 0.0 if insufficient data.
    """
    if df is None or df.empty or len(df) < max(atr_period, range_lookback) + 1:
        return 0.0

    df = df[df['high'] >= df['low']].copy()
    df['H-L'] = df['high'] - df['low']

    # ATR proxy
    atr_series = df['H-L'].rolling(window=atr_period).mean()
    if atr_series.dropna().empty:
        return 0.0
    atr = float(atr_series.iloc[-1])

    # Recent range
    recent_range = float(df['H-L'].iloc[-range_lookback:].mean())

    # Volume multiplier
    vol_multiplier = 1.0
    if volume_boost and 'volume' in df.columns:
        try:
            recent_vol = float(df['volume'].iloc[-1])
            avg_vol = float(df['volume'].rolling(window=atr_period).mean().iloc[-1])
            if avg_vol > 0:
                vol_multiplier = min(recent_vol / avg_vol, 2.0)
        except Exception:
            vol_multiplier = 1.0  # fallback if volume data invalid

    expected_move = (0.6 * atr + 0.4 * recent_range) * vol_multiplier
    return round(expected_move, 2)
