# profile_switcher.py

import time
import logging
import math
from threading import RLock
import pandas as pd

logger = logging.getLogger("profile_switch")
logger.setLevel(logging.INFO)

# --- State tracking (per symbol) ---
last_switch_time = {}   # {symbol: timestamp}
current_mode = {}       # {symbol: "AGGRESSIVE"|"BALANCED"|"CONSERVATIVE"}
_state_lock = RLock()

# --- Safeguards ---
MIN_HOLD_SECONDS = 900       # 15 minutes
VALID_MODES = {"AGGRESSIVE", "BALANCED", "CONSERVATIVE"}

def _is_finite(x):
    return x is not None and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))

def detect_trend(df):
    if df is None or len(df) < 60:
        logger.info("ℹ️ detect_trend: insufficient history, skipping")
        return None
    short_ma = df["close"].rolling(10).mean().iloc[-1]
    long_ma  = df["close"].rolling(50).mean().iloc[-1]
    rsi      = df["rsi"].iloc[-1]
    atr      = df["atr"].iloc[-1]
    price    = df["close"].iloc[-1]
    if not all(_is_finite(v) for v in [short_ma, long_ma, rsi, atr, price]):
        logger.info("ℹ️ detect_trend: indicators invalid (NaN/None), skipping")
        return None
    atr_pct = atr / price if price and price > 0 else 0
    if atr_pct >= 0.02:
        logger.info(f"⚠️ Volatility spike: ATR%={atr_pct:.3f} ≥ 0.02, skipping switch")
        return None
    bullish = short_ma > long_ma * 1.01
    bearish = short_ma < long_ma * 0.99
    rsi_bull = rsi > 60
    rsi_bear = rsi < 40
    if bullish and rsi_bull:
        return "CONSERVATIVE"
    if bearish and rsi_bear:
        return "AGGRESSIVE"
    return "BALANCED"

def apply_hysteresis(symbol, new_mode, df):
    with _state_lock:
        prev_mode = current_mode.get(symbol, "BALANCED")
    rsi = df["rsi"].iloc[-1] if "rsi" in df.columns and len(df) > 0 else None
    if not _is_finite(rsi):
        return new_mode
    if prev_mode == "AGGRESSIVE" and new_mode == "BALANCED":
        if rsi < 45:
            return prev_mode
    if prev_mode == "CONSERVATIVE" and new_mode == "BALANCED":
        if rsi > 55:
            return prev_mode
    if prev_mode == "BALANCED" and new_mode == "AGGRESSIVE":
        if rsi > 38:
            return prev_mode
    if prev_mode == "BALANCED" and new_mode == "CONSERVATIVE":
        if rsi < 62:
            return prev_mode
    return new_mode

def can_switch(symbol):
    now = time.time()
    with _state_lock:
        last = last_switch_time.get(symbol, 0)
    return (now - last) >= MIN_HOLD_SECONDS

def confirm_and_switch(symbol, proposed_mode):
    if proposed_mode not in VALID_MODES:
        logger.warning(f"⚠️ {symbol}: proposed_mode={proposed_mode} invalid, sticking to BALANCED")
        proposed_mode = "BALANCED"
    if not can_switch(symbol):
        with _state_lock:
            stay_mode = current_mode.get(symbol, "BALANCED")
        logger.info(f"⏳ {symbol}: hold time not elapsed, staying in {stay_mode}")
        return stay_mode
    with _state_lock:
        current_mode[symbol] = proposed_mode
        last_switch_time[symbol] = time.time()
    logger.info(f"🔄 {symbol}: switched to {proposed_mode}")
    return proposed_mode

def initialize_mode(symbol, initial_mode):
    # Guard against NaN/None/float
    if initial_mode is None or (isinstance(initial_mode, float) and pd.isna(initial_mode)):
        mode = "BALANCED"
    else:
        try:
            mode = str(initial_mode).strip().upper()
        except Exception:
            mode = "BALANCED"

    if mode not in VALID_MODES:
        logger.warning(f"⚠️ {symbol}: init invalid mode={initial_mode}, defaulting to BALANCED")
        mode = "BALANCED"

    with _state_lock:
        current_mode[symbol] = mode
        last_switch_time[symbol] = time.time() - MIN_HOLD_SECONDS
    logger.info(f"🟢 {symbol}: initialized mode to {mode}")

REQUIRED_KEYS = [
    "LOSS_GUARD_ADAPTIVE_MULT","LOSS_GUARD_PARTIAL_MULT","LOSS_GUARD_FULL_MULT",
    "BREAKEVEN_TRIGGER_MULT","TRAIL_THRESHOLDS_PS","ADAPTIVE_FLOOR_STEP_PS",
    "ATR_STOP_MULTIPLIER","ESCALATING_ABS","ESCALATING_PCT"
]

def get_active_profile(symbol, df, exit_profiles, csv_mode=None):
    # Guard against NaN/float values
    if csv_mode is None or (isinstance(csv_mode, float) and pd.isna(csv_mode)):
        csv_mode = ""
    try:
        mode = str(csv_mode).strip().upper()
    except Exception:
        mode = ""

    base_mode = mode if mode in VALID_MODES else None
    if base_mode is None and csv_mode != "":
        logger.warning(f"⚠️ {symbol}: CSV Mode={csv_mode} invalid → using current or BALANCED")
    with _state_lock:
        fallback = current_mode.get(symbol, "BALANCED")
    base_mode = base_mode or fallback

    trend_mode = detect_trend(df)
    if trend_mode is None:
        final_mode = base_mode
        logger.info(f"ℹ️ {symbol}: trend skip → staying in {final_mode}")
    else:
        hysteresis_mode = apply_hysteresis(symbol, trend_mode, df)
        final_mode = confirm_and_switch(symbol, hysteresis_mode)

    profile = exit_profiles.get(final_mode)
    if profile is None:
        logger.error(f"❌ {symbol}: missing profile for mode={final_mode}, defaulting to BALANCED")
        final_mode = "BALANCED"
        profile = exit_profiles["BALANCED"]

    # Patch missing keys with BALANCED defaults
    base = exit_profiles["BALANCED"]
    for k in REQUIRED_KEYS:
        if k not in profile:
            logger.error(f"❌ {symbol}: profile missing {k}, patching from BALANCED")
            profile[k] = base[k]

    return profile, final_mode
