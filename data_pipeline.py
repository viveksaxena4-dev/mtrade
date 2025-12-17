# data_pipeline.py

import pytz
from dateutil import parser
import pandas as pd
from datetime import datetime
from logger import insert_tick_to_db
from data_utils import get_recent_history
from decision_engine import ai_make_decision
from signal_generator import generate_signal
from config import logger
import numpy as np
import sqlite3
from config import DB_PATH, logger
from logger import load_history



def parse_tick(instrument_token, quote_obj):
    ohlc = getattr(quote_obj, "ohlc", None)
    depth = getattr(quote_obj, "depth", None)
    buy_depth = getattr(depth, "buy", []) if depth else []
    sell_depth = getattr(depth, "sell", []) if depth else []

    high = getattr(ohlc, "high", None) if ohlc else None
    low = getattr(ohlc, "low", None) if ohlc else None
    close = getattr(ohlc, "close", None) if ohlc else None

    ts_raw = getattr(quote_obj, "timestamp", None)
    ts = None
    if ts_raw:
        try:
            ts = parser.isoparse(ts_raw).astimezone(pytz.timezone("Asia/Kolkata")).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            logger.warning(f"⚠️ bad timestamp {ts_raw}")
            ts = None
    if ts is None:
        ts = datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%Y-%m-%d %H:%M:%S")

    volume = getattr(quote_obj, "volume", None)

    def _first_price(side):
        try:
            return side[0].price if side and hasattr(side[0], "price") else None
        except Exception:
            return None

    best_bid = _first_price(buy_depth)
    best_ask = _first_price(sell_depth)

    tick = {
        "instrument_token": instrument_token,
        "trading_symbol": getattr(quote_obj, "symbol", None) or getattr(quote_obj, "trading_symbol", None),
        "ltp": getattr(quote_obj, "last_price", None),
        "close_price": close,
        "last_trade_time": ts,
        "day_high": high,
        "day_low": low,
        "volume": volume,
        "best_bid": best_bid,
        "best_ask": best_ask,
        "buy_depth": buy_depth,
        "sell_depth": sell_depth,
    }
    logger.debug(f"✅ tick parsed {tick}")

    try:
        insert_tick_to_db(
            instrument_token,
            float(tick["ltp"]) if tick["ltp"] is not None else None,
            float(high) if high is not None else None,
            float(low) if low is not None else None,
            float(close) if close is not None else None,
            ts,
            int(volume) if volume is not None else None,
        )
    except Exception as e:
        logger.error(f"❌ tick DB insert failed {instrument_token}: {e}")

    return tick

def prepare_indicators(instrument_token, calculate_indicators_fn):

    # Load recent history
    df = get_recent_history(instrument_token, limit=120)
    if df is None or df.empty:
        logger.warning(
            f"⚠️ insufficient indicators for {instrument_token} | "
            f"raw_rows={0 if df is None else len(df)} | ind_rows=0 | required_cols=[]"
        )
        return None, None

    logger.info(f"📜 History for {instrument_token}: rows={len(df)}, "
                f"cols={list(df.columns)}, head={df.head(3).to_dict('records')}")

    if len(df) < 60:
        logger.warning(
            f"⚠️ insufficient indicators for {instrument_token} | "
            f"raw_rows={len(df)} (<60) | ind_rows=0 | required_cols=[]"
        )
        return None, None

    # Compute indicators
    try:
        df_ind = calculate_indicators_fn(df, drop_na=True, symbol=instrument_token)
    except Exception as e:
        logger.error(f"❌ indicator error {instrument_token}: {e}", exc_info=True)
        return None, None

    # Check validity of indicator DataFrame
    if df_ind is None or df_ind.empty or len(df_ind) < 2:
        logger.warning(
            f"⚠️ insufficient indicators for {instrument_token} | "
            f"raw_rows={len(df)} | ind_rows={0 if df_ind is None else len(df_ind)} | "
            f"required_cols={list(df_ind.columns) if df_ind is not None else []}"
        )
        return None, None

    # Required columns for minimum viability
    required = ["close", "rsi", "atr"]
    logger.debug(f"{instrument_token} df_ind columns={list(df_ind.columns)} "
                 f"dtypes={df_ind.dtypes.to_dict()}")

    # Missing columns check
    missing_cols = [c for c in required if c not in df_ind.columns]
    if missing_cols:
        logger.warning(
            f"⚠️ insufficient indicators for {instrument_token} | "
            f"raw_rows={len(df)} | ind_rows={len(df_ind)} | "
            f"required_cols={list(df_ind.columns)} | missing={missing_cols}"
        )
        return None, None

    # NaN check in latest row (robust)
    latest_row = df_ind.iloc[-1]
    nan_cols = []
    for c in required:
        val = latest_row.get(c)
        isna = pd.isna(val)
        logger.debug(f"{instrument_token} latest {c}={val} type={type(val)} isna={isna}")
        if val is None or isna:
            nan_cols.append(c)

    if nan_cols:
        logger.warning(
            f"⚠️ insufficient indicators for {instrument_token} | "
            f"raw_rows={len(df)} | ind_rows={len(df_ind)} | "
            f"required_cols={list(df_ind.columns)} | nan_cols={nan_cols} | "
            f"row={latest_row.to_dict()}"
        )
        return None, None

    # Debug: log the latest row values
    logger.info(f"📊 Final indicators for {instrument_token}: "
                f"{latest_row[required].to_dict()}")

    # Build indicators dict with all keys AI expects
    indicators = {
        "close": float(latest_row.get("close")),
        "RSI": float(latest_row.get("rsi")),
        "ATR": float(latest_row.get("atr")),
        "EMA": float(latest_row.get("ema")) if "ema" in df_ind.columns else None,
        "SMA": float(latest_row.get("sma")) if "sma" in df_ind.columns else None,
        "MACD": float(latest_row.get("macd")) if "macd" in df_ind.columns else None,
        "MACD_signal": float(latest_row.get("macd_signal")) if "macd_signal" in df_ind.columns else None,
        "BB_upper": float(latest_row.get("bb_upper")) if "bb_upper" in df_ind.columns else None,
        "BB_lower": float(latest_row.get("bb_lower")) if "bb_lower" in df_ind.columns else None,
        "symbol": instrument_token,
    }

    return df_ind, indicators

def decide_signal(
    instrument_token,
    df_ind,
    indicators,
    use_sma=True,
    use_bbands=True,
    use_strict_logic=True
):
    """Combines AI decision with legacy/adaptive generator."""

    logger.info(f"🔎 decide_signal received indicators for {instrument_token}: {indicators}")

    try:
        logger.info(f"➡️ calling ai_make_decision for {instrument_token}")
        ai_decision_value = ai_make_decision(indicators) if indicators else "HOLD"
        logger.info(f"⬅️ ai_make_decision returned {ai_decision_value} for {instrument_token}")
    except Exception as e:
        logger.error("❌ AI decision error: %s", e)
        ai_decision_value = None  # force legacy path

    ai_decision_value = (ai_decision_value or "").upper()

    try:
        logger.info(f"➡️ calling generate_signal for {instrument_token}")
        legacy_signal = generate_signal(
            df_ind,
            use_sma=use_sma,
            use_bbands=use_bbands,
            use_strict_logic=use_strict_logic
        ) if df_ind is not None else None
        logger.info(f"⬅️ generate_signal returned {legacy_signal} for {instrument_token}")
    except Exception as e:
        logger.error(f"❌ Legacy signal error {instrument_token}: {e}")
        legacy_signal = None

    final_raw = ai_decision_value if ai_decision_value in {"BUY","SELL","STRONG_BUY","STRONG_SELL"} else legacy_signal
    final_signal = "BUY" if final_raw in {"BUY","STRONG_BUY"} else ("SELL" if final_raw in {"SELL","STRONG_SELL"} else "No Signal")

    # 🔍 Debug: log both AI and legacy paths
    logger.info(f"🎯 {instrument_token} | AI={ai_decision_value} | Legacy={legacy_signal} | Final={final_signal}")
    return final_signal
