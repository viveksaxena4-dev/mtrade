# main.py


import time
import threading
from collections import defaultdict
from flask import Flask

import upstox_client

from config import (
    ACCESS_TOKEN,
    logger,
    MAX_PRICE,
    MAX_TOTAL_CAPITAL,
    PER_TRADE_CAPITAL,
    EXIT_PROFILES,
)
from logger import init_db, get_open_holdings1, get_open_holdings, log_trade
from data_utils import load_symbols_from_csv
from market_time import wait_until_market_opens, is_market_open, is_after_3pm
from data_pipeline import parse_tick, prepare_indicators, decide_signal
from trade_executor import execute_buy, execute_exit, force_close_all_positions
from order_manager import place_order
from summary import generate_summary
from indicator_engine import calculate_indicators
from Get_history import load_history
from profile_switcher import initialize_mode, get_active_profile, current_mode
import logging
logging.disable(logging.CRITICAL)

logger.info("🚀 Bot initialized (hybrid profile switching)")

app = Flask(__name__)
latest_summary = "Dashboard not ready yet"
_summary_lock = threading.Lock()
_csv_lock = threading.Lock()

@app.route("/")
def index():
    with _summary_lock:
        return latest_summary

def run_flask():
    app.run(port=5000, debug=False, use_reloader=False)

state = {
    "collapse_counter": {},
    "imbalance_counter": {},
    "warning_state": {},
    "rolling_bid_depth": defaultdict(list),
}

def daily_initialize_modes(csv_path="symbol_list.csv"):
    df = load_symbols_from_csv(csv_path)
    logger.info(f"📂 Loaded symbols for init: {df.to_dict(orient='records')}")

    for _, row in df.iterrows():
        symbol = row["Symbol"]
        df_ind, _ = prepare_indicators(symbol, calculate_indicators)
        if df_ind is None or len(df_ind) < 60:
            initialize_mode(symbol, row["Mode"])
            continue

        active_profile, final_mode = get_active_profile(symbol, df_ind, EXIT_PROFILES, csv_mode=row["Mode"])
        initialize_mode(symbol, final_mode)
        df.loc[df["Symbol"] == symbol, "Mode"] = final_mode
        logger.info(f"🟢 {symbol}: daily init mode set to {final_mode}")

    try:
        with _csv_lock:
            df.to_csv(csv_path, index=False)
        logger.info("✅ Daily modes initialized and CSV updated")
    except Exception as e:
        logger.error(f"❌ CSV init update error: {e}")

def run_snapshot():
    global latest_summary
    ltp_map = {}
    symbol_signals = {}

    symbols_df = load_symbols_from_csv("symbol_list.csv")
    logger.info(f"📊 symbols: {symbols_df[['Symbol','Mode']].to_dict(orient='records')}")

    configuration = upstox_client.Configuration()
    configuration.access_token = ACCESS_TOKEN
    api_instance = upstox_client.MarketQuoteApi(upstox_client.ApiClient(configuration))

    try:
        sym_list = list(symbols_df["Symbol"])
        response = api_instance.get_full_market_quote(",".join(sym_list), api_version="v2")

        if not hasattr(response, "data") or not response.data:
            logger.warning("⚠️ no data from API")
            return ltp_map, symbol_signals

        initial_open_positions = get_open_holdings1()
        cached_open_positions_all = initial_open_positions

        # ✅ Iterate over API response keys directly
        for key, quote_obj in response.data.items():
            logger.info(f"📡 API key: {key}")
            instrument_token = getattr(quote_obj, "instrument_token", None)
            ltp = getattr(quote_obj, "last_price", None)

            if not instrument_token or ltp is None:
                logger.warning(f"⚠️ Missing instrument_token/LTP for {key}, skipping.")
                continue

            ltp_map[instrument_token] = ltp

            tick = parse_tick(instrument_token, quote_obj)
            buy_depth, sell_depth = tick["buy_depth"], tick["sell_depth"]
            best_bid, best_ask = tick["best_bid"], tick["best_ask"]

            df_ind, indicators = prepare_indicators(instrument_token, calculate_indicators)
            logger.info(f"🔎 Post-prepare_indicators for {instrument_token}: "
            f"df_ind_rows={0 if df_ind is None else len(df_ind)} | indicators={indicators}")

            # --- Signal decision and logging ---
            if df_ind is None or indicators is None:
                final_signal_norm = "No Signal"
                logger.warning(f"⚠️ insufficient indicators for {instrument_token} | "
                               f"df_ind={df_ind is None} | indicators={indicators}")
            else:
                final_signal = decide_signal(instrument_token, df_ind, indicators)
                final_signal_norm = final_signal if final_signal in ("BUY", "SELL") else "No Signal"
                logger.info(f"🎯 Signal for {key} ({instrument_token}): {final_signal_norm}")

                csv_mode = symbols_df.loc[symbols_df["Symbol"] == instrument_token, "Mode"].values[0]
                active_profile, final_mode = get_active_profile(instrument_token, df_ind, EXIT_PROFILES, csv_mode=csv_mode)
                logger.info(f"📊 {instrument_token} active mode: {final_mode}")

                if final_signal_norm == "BUY":
                    open_positions_symbol = get_open_holdings(instrument_token)
                    open_symbols = [s for s, _, _, _, _ in open_positions_symbol]

                    if instrument_token not in open_symbols:
                        qty = execute_buy(
                            configuration, instrument_token, ltp, df_ind,
                            cached_open_positions_all, MAX_PRICE,
                            PER_TRADE_CAPITAL, MAX_TOTAL_CAPITAL
                        )
                        if qty:
                            resp = place_order(configuration, instrument_token, "BUY", ltp, qty, instrument_token=instrument_token)
                            order_id = getattr(resp, "order_id", None) if resp else None
                            log_trade(
                                instrument_token, "BUY", ltp, qty,
                                time.strftime("%Y-%m-%d %H:%M:%S"),
                                None, None, order_id
                            )
                        # ✅ ensure signal is recorded before continue
                        symbol_signals[instrument_token] = final_signal_norm
                        continue

                holding = next((h for h in initial_open_positions if h[0] == instrument_token), None)
                if holding:
                    sym, action, entry_price, quantity, ref_price = holding
                    execute_exit(
                        configuration, instrument_token, action, entry_price, quantity,
                        ref_price, ltp, df_ind, buy_depth, sell_depth, best_bid, best_ask,
                        state, product="I",
                        profile=active_profile
                    )
                    symbols_df.loc[symbols_df["Symbol"] == instrument_token, "Mode"] = final_mode

            # ✅ Always populate symbol_signals
            symbol_signals[instrument_token] = final_signal_norm

        # 🔍 Cycle summary
        summary_counts = {
            "BUY": sum(1 for s in symbol_signals.values() if s == "BUY"),
            "SELL": sum(1 for s in symbol_signals.values() if s == "SELL"),
            "No Signal": sum(1 for s in symbol_signals.values() if s == "No Signal"),
        }
        logger.info(f"🎯 All symbols processed. Cycle summary: {summary_counts}")

    except Exception as e:
        import traceback
        logger.error(f"❌ snapshot error: {e}\n{traceback.format_exc()}")

    try:
        with _summary_lock:
            latest_summary = generate_summary(symbol_signals)
        logger.info("✅ dashboard updated")
    except Exception as e:
        logger.error(f"❌ summary error: {e}")

    try:
        with _csv_lock:
            symbols_df.to_csv("symbol_list.csv", index=False)
    except Exception as e:
        logger.error(f"❌ CSV sync error: {e}")

    return ltp_map, symbol_signals

def run_continuous_loop():
    configuration = upstox_client.Configuration()
    configuration.access_token = ACCESS_TOKEN

    wait_until_market_opens(logger)
    daily_initialize_modes("symbol_list.csv")

    positions_force_closed = False

    try:
        while True:
            if not is_market_open():
                logger.info("🛑 market closed")
                break

            ltp_map, symbol_signals = run_snapshot()

            if is_after_3pm() and not positions_force_closed:
                try:
                    force_close_all_positions(configuration, ltp_map)
                    positions_force_closed = True
                except Exception as e:
                    logger.error(f"❌ force_close error: {e}")

            time.sleep(30)
    except KeyboardInterrupt:
        logger.info("🧹 graceful shutdown")

if __name__ == "__main__":
    init_db()
    #Only load history if a real token is present
    if ACCESS_TOKEN and ACCESS_TOKEN != "YOUR_ACCESS_TOKEN":
        print("📂 Loading historical data first...")
        history_loaded = load_history()
    else:
        logger.warning("❌ No valid ACCESS_TOKEN → skipping history load")
        history_loaded = False

    if history_loaded:
        print("✅ History loaded. Starting trading engine...")
        threading.Thread(target=run_flask, daemon=True).start()
        run_continuous_loop()
    else:
        print("❌ History failed or disabled. Trading engine will not start.")

    #run_continuous_loop()
