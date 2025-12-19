# signal_generator.py

import logging
import pandas as pd
import numpy as np

logger = logging.getLogger("signals")
logger.setLevel(logging.INFO)

# --- NEW: Enhanced buy signal parameters ---
ENHANCED_BUY_FEATURES = True  # Set to False to disable enhanced features
USE_VOLUME_CONFIRMATION = True
USE_RSI_DIVERGENCE = True
MIN_VOLUME_SPIKE = 1.5  # 50% above average volume
RSI_BULLISH_DIVERGENCE_LOOKBACK = 14

# --- Adaptive BUY helper ---
def evaluate_buy_signal(latest, prev, df, time_now, use_sma=True, use_bbands=True, use_strict_logic=True):
    score = 0
    reasons = []

    # --- Indicators ---
    rsi = latest.get('rsi') or latest.get('RSI')
    prev_rsi = prev.get('rsi') or prev.get('RSI')
    macd = latest.get('macd') or latest.get('MACD')
    macd_signal = latest.get('macd_signal') or latest.get('MACD_signal')
    close = latest.get('close') or latest.get('Close')
    ema = latest.get('ema') or latest.get('EMA')
    sma = latest.get('sma') or latest.get('SMA')
    bb_upper = latest.get('bb_upper') or latest.get('BB_upper')
    bb_lower = latest.get('bb_lower') or latest.get('BB_lower')
    atr = latest.get('atr') or latest.get('ATR')
    adx = latest.get('adx') or latest.get('ADX')
    volume = latest.get('volume') or latest.get('Volume')
    prev_volume = prev.get('volume') or prev.get('Volume')

    # --- Adaptive RSI threshold based on regime ---
    rsi_threshold = 40 if (adx is not None and adx > 25) else 30

    # --- RSI confirmation (stronger weight) ---
    if rsi is not None and prev_rsi is not None:
        if rsi > rsi_threshold and rsi > prev_rsi:
            score += 2
            reasons.append("RSI rising above regime threshold")

    # --- NEW: RSI Bullish Divergence Detection ---
    if USE_RSI_DIVERGENCE and rsi is not None and 'close' in df.columns and 'rsi' in df.columns:
        if detect_bullish_rsi_divergence(df, RSI_BULLISH_DIVERGENCE_LOOKBACK):
            score += 2
            reasons.append("RSI bullish divergence detected")

    # --- MACD confirmation ---
    if macd is not None and macd_signal is not None:
        if macd > macd_signal:
            score += 1
            reasons.append("MACD crossover bullish")
        prev_macd = prev.get('macd') or prev.get('MACD') or macd
        if (macd - macd_signal) > 0 and macd > prev_macd:
            score += 1
            reasons.append("MACD histogram positive & slope up")

    # --- Price action guard ---
    prev_close = prev.get('close') or prev.get('Close')
    if close is not None and prev_close is not None:
        if close > prev_close:
            score += 1
            reasons.append("Bullish candle (close > prev close)")

    # --- NEW: Volume Confirmation ---
    if USE_VOLUME_CONFIRMATION and volume is not None and prev_volume is not None:
        # Check for volume spike
        if len(df) > 20 and 'volume' in df.columns:
            avg_volume = df['volume'].rolling(20).mean().iloc[-2]
            if volume > avg_volume * MIN_VOLUME_SPIKE:
                score += 1
                reasons.append(f"Volume spike ({volume/avg_volume:.1f}x average)")
        
        # Check for increasing volume on up move
        if close > prev_close and volume > prev_volume * 1.2:
            score += 1
            reasons.append("Volume increasing on up move")

    # --- Trend filters ---
    if ema is not None and close is not None and close > ema:
        score += 1
        reasons.append("Close > EMA")
    if use_sma and sma is not None and close is not None and close > sma:
        score += 1
        reasons.append("Close > SMA")

    # --- Bollinger adaptive filter ---
    if use_bbands and bb_lower is not None and close is not None:
        band_distance = (close - bb_lower) / close
        if band_distance < 0.02:  # within 2% of lower band
            score += 1
            reasons.append("Near lower Bollinger band")

    # --- Volatility guard (ATR relative to its mean) ---
    if atr is not None and 'atr' in df.columns:
        avg_atr = df['atr'].rolling(14).mean().iloc[-1]
        if pd.notnull(avg_atr) and atr < 1.5 * avg_atr:
            score += 1
            reasons.append("ATR within normal range")

    # --- NEW: Momentum Check ---
    if ENHANCED_BUY_FEATURES and len(df) > 5:
        # Check if price is making higher lows
        recent_lows = df['close'].rolling(5).min().iloc[-5:]
        if len(recent_lows) >= 3 and all(recent_lows[i] > recent_lows[i-1] for i in range(1, len(recent_lows))):
            score += 1
            reasons.append("Higher lows pattern")

    # --- Adaptive threshold (time-of-day + strict mode) ---
    required = 4 if use_strict_logic else 3
    if time_now < pd.to_datetime("10:30").time():
        required += 1  # stricter in noisy morning session

    logger.info(f"🧮 BUY score={score}, required={required}, reasons={reasons}")
    if score >= required:
        logger.info("✅ BUY signal triggered")
        return "BUY"
    return None


# --- NEW: Bullish RSI Divergence Detection ---
def detect_bullish_rsi_divergence(df, lookback=14):
    """
    Detect bullish RSI divergence (price makes lower low, RSI makes higher low)
    """
    if len(df) < lookback + 5:
        return False
    
    # Get recent data
    recent_df = df.tail(lookback + 5).copy()
    
    # Find price lows and corresponding RSI values
    price_lows = []
    rsi_at_lows = []
    
    for i in range(3, len(recent_df) - 2):
        if (recent_df['close'].iloc[i] < recent_df['close'].iloc[i-1] and
            recent_df['close'].iloc[i] < recent_df['close'].iloc[i-2] and
            recent_df['close'].iloc[i] < recent_df['close'].iloc[i+1] and
            recent_df['close'].iloc[i] < recent_df['close'].iloc[i+2]):
            
            price_lows.append(recent_df['close'].iloc[i])
            rsi_at_lows.append(recent_df['rsi'].iloc[i])
    
    # Check for divergence (at least 2 lows to compare)
    if len(price_lows) >= 2:
        # Latest low should be lower price but higher RSI
        if (price_lows[-1] < price_lows[-2] and  # Price making lower low
            rsi_at_lows[-1] > rsi_at_lows[-2]):  # RSI making higher low
            return True
    
    return False


# --- Legacy + Adaptive Signal Generator ---
def generate_signal(df, use_sma=True, use_bbands=True, use_strict_logic=True):
    logger.info(f"🔍 generate_signal called with {len(df)} rows")

    if df.empty or df.isnull().any(axis=1).iloc[-1]:
        logger.warning("⚠️ Latest row has missing values, skipping signal generation.")
        return None

    latest = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else latest

    # Log all indicator values
    logger.info(f"📊 Latest indicators: {latest.to_dict()}")

    rsi = latest.get('rsi') or latest.get('RSI')
    prev_rsi = prev.get('rsi') or prev.get('RSI')
    macd = latest.get('macd') or latest.get('MACD')
    macd_signal = latest.get('macd_signal') or latest.get('MACD_signal')
    close = latest.get('close') or latest.get('Close')
    ema = latest.get('ema') or latest.get('EMA')
    sma = latest.get('sma') or latest.get('SMA')
    bb_upper = latest.get('bb_upper') or latest.get('BB_upper')
    bb_lower = latest.get('bb_lower') or latest.get('BB_lower')

    logger.info(f"🔍 RSI={rsi}, prev_RSI={prev_rsi}, MACD={macd}, MACD_signal={macd_signal}, Close={close}, EMA={ema}, SMA={sma}, BB_upper={bb_upper}, BB_lower={bb_lower}")

    # Time filter
    time_now = pd.Timestamp.now().time()
    if time_now < pd.to_datetime("09:20").time() or time_now > pd.to_datetime("15:30").time():
        logger.info("⏱️ Outside trading window, skipping signal.")
        return None

    if rsi is None or close is None:
        logger.info("❌ Missing RSI/Close, no signal.")
        return None

    if 40 <= rsi <= 60:
        logger.info("⚠️ RSI neutral zone, no signal.")
        return None

    # --- BUY: adaptive scoring ---
    buy_signal = evaluate_buy_signal(
        latest=latest,
        prev=prev,
        df=df,
        time_now=time_now,
        use_sma=use_sma,
        use_bbands=use_bbands,
        use_strict_logic=use_strict_logic
    )
    if buy_signal:
        return buy_signal

    # --- SELL: legacy logic ---
    sell_conditions = [
        rsi > 65 and rsi < prev_rsi,
        macd < macd_signal,
        close < ema
    ]
    if use_sma and sma is not None:
        sell_conditions.append(close < sma)
    if use_bbands and bb_upper is not None:
        sell_conditions.append(close > bb_upper)

    sell_passed = sum(bool(x) for x in sell_conditions)
    logger.info(f"🧪 SELL conditions matched: {sell_passed}/{len(sell_conditions)}")

    if sell_passed >= 3:
        logger.info("✅ SELL signal triggered")
        return "SELL"

    logger.info("❌ No signal triggered.")
    return None
