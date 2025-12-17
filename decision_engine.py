#decision_engine.py

from config import logger, RSI_NEUTRAL_LOW, RSI_NEUTRAL_HIGH

def ai_make_decision(ind):
    # Normalize lookups: try lowercase first, then uppercase
    def get_val(*keys, default=None):
        for k in keys:
            if k in ind and ind.get(k) is not None:
                try:
                    return float(ind[k])
                except Exception:
                    return default
        return default

    close       = get_val("close", "Close", default=None)
    ema         = get_val("ema", "EMA", default=None)
    sma         = get_val("sma", "SMA", default=None)
    rsi         = get_val("rsi", "RSI", default=50.0)
    macd        = get_val("macd", "MACD", default=0.0)
    macd_signal = get_val("macd_signal", "MACD_signal", default=0.0)
    bb_upper    = get_val("bb_upper", "BB_upper", default=0.0)
    bb_lower    = get_val("bb_lower", "BB_lower", default=0.0)
    symbol      = ind.get("symbol", "UNKNOWN")

    # Debug log of what we actually got
    logger.debug(f"🔎 ai_make_decision inputs for {symbol}: "
                 f"close={close}, ema={ema}, sma={sma}, rsi={rsi}, "
                 f"macd={macd}, macd_signal={macd_signal}, "
                 f"bb_upper={bb_upper}, bb_lower={bb_lower}")

    # Guard: require at least close + one moving average
    if close is None or (ema is None and sma is None):
        logger.warning("⚠️ insufficient indicators for %s", symbol)
        return "HOLD"

    score = 0
    if rsi < RSI_NEUTRAL_LOW:
        score += 2
    elif rsi > RSI_NEUTRAL_HIGH:
        score -= 2

    macd_hist = macd - macd_signal
    score += 2 if macd_hist > 0 else -2
    if ema is not None:
        score += 1 if close > ema else -1

    band_range = bb_upper - bb_lower if bb_upper > bb_lower else 0
    if band_range > 0:
        if close < (bb_lower + 0.20 * band_range):
            score += 1
        elif close > (bb_upper - 0.20 * band_range):
            score -= 1

    decision = (
        "STRONG_BUY"  if score >= 6 else
        "BUY"         if score >= 3 else
        "STRONG_SELL" if score <= -6 else
        "SELL"        if score <= -3 else
        "HOLD"
    )
    logger.info("🤖 AI %s → %s | score=%d rsi=%.1f macd_hist=%.3f ema=%s",
                symbol, decision, score, rsi, macd_hist,
                f"{ema:.2f}" if ema is not None else "None")
    return decision
