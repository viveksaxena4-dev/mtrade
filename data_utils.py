# data_utils.py

import pandas as pd
from logger import load_history
from config import logger

def load_symbols_from_csv(path):
    """
    Load symbols and their risk mode from CSV.
    Expects columns: Symbol, Mode
    Returns a pandas DataFrame with both columns, sanitized.
    """
    try:
        try:
            df = pd.read_csv(path, encoding="utf-8")
        except UnicodeDecodeError:
            df = pd.read_csv(path, encoding="latin1")

        # Normalize column names
        df.columns = [c.strip().title() for c in df.columns]
        required = {"Symbol", "Mode"}
        if not required.issubset(df.columns):
            raise ValueError(f"CSV must contain columns: {required}")

        # --- Sanitize ---
        before = len(df)
        # Drop rows with missing Symbol
        df = df.dropna(subset=["Symbol"]).copy()
        dropped = before - len(df)
        if dropped > 0:
            logger.warning(f"⚠️ Dropped {dropped} blank rows from {path}")

        # Coerce Symbol to string
        df["Symbol"] = df["Symbol"].astype(str).str.strip()

        # Normalize Mode: default BALANCED if missing/NaN
        df["Mode"] = df["Mode"].fillna("BALANCED").astype(str).str.strip().str.upper()

        logger.info(f"📊 loaded {len(df)} valid symbols from {path}")
        return df

    except Exception as e:
        logger.error(f"❌ load_symbols error: {e}")
        return pd.DataFrame(columns=["Symbol", "Mode"])

#def get_recent_history(symbol, limit=120):
#    return load_history(symbol, limit=limit)

def get_recent_history(symbol_or_token, limit=120):
    from logger import load_history
    from config import logger
    key = str(symbol_or_token)
    logger.info(f"📥 get_recent_history called with={key}")
    df = load_history(key, limit=limit)
    logger.info(f"📊 load_history returned rows={len(df)} for key={key}")
    return df


