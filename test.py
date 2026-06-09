"""
=============================================================================
  BTC/USDT ADVANCED TECHNICAL ANALYSIS DASHBOARD
  Data Source: Binance Public API (Real BTC/USDT market data)
=============================================================================
  IMPORTANT NOTICE:
  - This tool uses REAL Binance BTC/USDT exchange data
  - OlympTrade OTC prices are SYNTHETIC - this data CANNOT match them
  - Fixed Time / Binary trading has a built-in mathematical edge AGAINST you
  - You need >52.6% win rate just to BREAK EVEN on 90% payout
  - Use this for learning technical analysis on real markets only
=============================================================================
  Indicators included:
    - EMA 9, 21, 50          : Trend direction (short/mid/long)
    - RSI 14                 : Momentum (overbought/oversold)
    - MACD (12,26,9)         : Trend momentum + crossover signals
    - Bollinger Bands (20,2) : Volatility + price extremes
    - Volume Analysis        : Confirm signal strength
    - Support & Resistance   : Key price levels
    - Signal Strength Score  : 0-100 combined indicator score
    - Win/Loss Tracker       : Track your signal accuracy
=============================================================================
  Install requirements:
    pip install requests pandas numpy ta colorama
=============================================================================
"""

import os
import sys
import csv
import time
import datetime
import traceback
import json

import requests
import numpy as np
import pandas as pd

try:
    import ta
except ImportError:
    print("Installing 'ta' library...")
    os.system(f"{sys.executable} -m pip install ta --quiet")
    import ta

try:
    from colorama import init as colorama_init, Fore, Back, Style
    colorama_init(autoreset=True)
    COLORAMA = True
except ImportError:
    os.system(f"{sys.executable} -m pip install colorama --quiet")
    try:
        from colorama import init as colorama_init, Fore, Back, Style
        colorama_init(autoreset=True)
        COLORAMA = True
    except:
        COLORAMA = False

# =============================================================================
# CONFIGURATION
# =============================================================================

SYMBOL          = "BTCUSDT"
INTERVAL        = "1m"
CANDLES_FETCH   = 100
CANDLES_DISPLAY = 15
EMA_SHORT       = 9
EMA_MID         = 21
EMA_LONG        = 50
RSI_PERIOD      = 14
MACD_FAST       = 12
MACD_SLOW       = 26
MACD_SIGNAL     = 9
BB_PERIOD       = 20
BB_STD          = 2
UPDATE_EVERY    = 2
CSV_FILE        = "btc_history.csv"
TRACKER_FILE    = "signal_tracker.json"
SR_LOOKBACK     = 50

BINANCE_KLINES  = "https://api.binance.com/api/v3/klines"
BINANCE_TICKER  = "https://api.binance.com/api/v3/ticker/price"
BINANCE_24H     = "https://api.binance.com/api/v3/ticker/24hr"

# ANSI colours
RESET   = "\033[0m"
BOLD    = "\033[1m"
GREEN   = "\033[92m"
RED     = "\033[91m"
YELLOW  = "\033[93m"
CYAN    = "\033[96m"
MAGENTA = "\033[95m"
WHITE   = "\033[97m"
DIM     = "\033[2m"
BLUE    = "\033[94m"
BG_GREEN = "\033[42m"
BG_RED   = "\033[41m"
BG_BLUE  = "\033[44m"


# =============================================================================
# SIGNAL TRACKER — records signals and outcomes
# =============================================================================

def load_tracker() -> dict:
    """Load signal tracking data from JSON file."""
    if os.path.exists(TRACKER_FILE):
        try:
            with open(TRACKER_FILE, "r") as f:
                return json.load(f)
        except:
            pass
    return {
        "total_buy_signals": 0,
        "total_sell_signals": 0,
        "signals_log": []
    }


def save_tracker(tracker: dict):
    """Save signal tracking data."""
    with open(TRACKER_FILE, "w") as f:
        json.dump(tracker, f, indent=2)


def log_signal(tracker: dict, signal: str, price: float, score: int,
               ema_trend: str, rsi: float, macd_signal: str, bb_signal: str):
    """Log a new signal for tracking."""
    if signal in ("BUY", "SELL"):
        entry = {
            "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "signal": signal,
            "price": round(price, 2),
            "score": score,
            "ema_trend": ema_trend,
            "rsi": round(rsi, 2),
            "macd": macd_signal,
            "bb": bb_signal
        }
        tracker["signals_log"].append(entry)
        # Keep only last 50 signals
        tracker["signals_log"] = tracker["signals_log"][-50:]
        if signal == "BUY":
            tracker["total_buy_signals"] += 1
        else:
            tracker["total_sell_signals"] += 1
        save_tracker(tracker)


# =============================================================================
# CSV SETUP
# =============================================================================

def init_csv():
    if not os.path.exists(CSV_FILE):
        with open(CSV_FILE, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "timestamp", "open", "high", "low", "close", "volume",
                "ema9", "ema21", "ema50", "rsi14",
                "macd", "macd_signal", "macd_hist",
                "bb_upper", "bb_mid", "bb_lower",
                "trend", "signal", "score"
            ])


def append_csv(row: dict):
    with open(CSV_FILE, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "timestamp", "open", "high", "low", "close", "volume",
            "ema9", "ema21", "ema50", "rsi14",
            "macd", "macd_signal", "macd_hist",
            "bb_upper", "bb_mid", "bb_lower",
            "trend", "signal", "score"
        ])
        writer.writerow(row)


# =============================================================================
# DATA FETCHING
# =============================================================================

def fetch_candles() -> pd.DataFrame:
    params = {"symbol": SYMBOL, "interval": INTERVAL, "limit": CANDLES_FETCH}
    resp = requests.get(BINANCE_KLINES, params=params, timeout=5)
    resp.raise_for_status()
    raw = resp.json()

    df = pd.DataFrame(raw, columns=[
        "open_time", "open", "high", "low", "close", "volume",
        "close_time", "quote_vol", "trades", "taker_buy_base",
        "taker_buy_quote", "ignore"
    ])
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = df[col].astype(float)
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms")
    return df[["open_time", "open", "high", "low", "close", "volume"]]


def fetch_live_price() -> float:
    resp = requests.get(BINANCE_TICKER, params={"symbol": SYMBOL}, timeout=5)
    resp.raise_for_status()
    return float(resp.json()["price"])


def fetch_24h_stats() -> dict:
    """Fetch 24-hour price statistics."""
    try:
        resp = requests.get(BINANCE_24H, params={"symbol": SYMBOL}, timeout=5)
        resp.raise_for_status()
        data = resp.json()
        return {
            "change_pct": float(data["priceChangePercent"]),
            "high_24h":   float(data["highPrice"]),
            "low_24h":    float(data["lowPrice"]),
            "volume_24h": float(data["volume"]),
            "trades_24h": int(data["count"])
        }
    except:
        return {}


# =============================================================================
# TECHNICAL INDICATORS
# =============================================================================

def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Compute all technical indicators."""

    # EMAs
    df["ema9"]  = ta.trend.EMAIndicator(df["close"], window=EMA_SHORT).ema_indicator()
    df["ema21"] = ta.trend.EMAIndicator(df["close"], window=EMA_MID).ema_indicator()
    df["ema50"] = ta.trend.EMAIndicator(df["close"], window=EMA_LONG).ema_indicator()

    # RSI
    df["rsi14"] = ta.momentum.RSIIndicator(df["close"], window=RSI_PERIOD).rsi()

    # MACD
    macd_obj = ta.trend.MACD(
        df["close"],
        window_fast=MACD_FAST,
        window_slow=MACD_SLOW,
        window_sign=MACD_SIGNAL
    )
    df["macd"]        = macd_obj.macd()
    df["macd_signal"] = macd_obj.macd_signal()
    df["macd_hist"]   = macd_obj.macd_diff()

    # Bollinger Bands
    bb_obj = ta.volatility.BollingerBands(
        df["close"], window=BB_PERIOD, window_dev=BB_STD
    )
    df["bb_upper"] = bb_obj.bollinger_hband()
    df["bb_mid"]   = bb_obj.bollinger_mavg()
    df["bb_lower"] = bb_obj.bollinger_lband()
    df["bb_width"] = (df["bb_upper"] - df["bb_lower"]) / df["bb_mid"] * 100

    # Volume MA (20-period)
    df["vol_ma20"] = df["volume"].rolling(20).mean()

    # ATR (Average True Range) — volatility measure
    df["atr"] = ta.volatility.AverageTrueRange(
        df["high"], df["low"], df["close"], window=14
    ).average_true_range()

    return df


# =============================================================================
# SIGNAL DETECTION — MULTI-INDICATOR SCORING SYSTEM
# =============================================================================

def detect_trend(df: pd.DataFrame) -> str:
    """Detect trend using EMA alignment."""
    last = df.iloc[-1]
    e9, e21, e50 = last["ema9"], last["ema21"], last["ema50"]

    if e9 > e21 > e50:
        return "STRONG BULL"
    elif e9 > e21:
        return "BULLISH"
    elif e9 < e21 < e50:
        return "STRONG BEAR"
    elif e9 < e21:
        return "BEARISH"
    else:
        return "SIDEWAYS"


def detect_macd_signal(df: pd.DataFrame) -> str:
    """Detect MACD crossover signal."""
    if len(df) < 3:
        return "NONE"
    curr = df.iloc[-1]
    prev = df.iloc[-2]

    macd_curr = curr["macd"]
    sig_curr  = curr["macd_signal"]
    macd_prev = prev["macd"]
    sig_prev  = prev["macd_signal"]

    if macd_prev < sig_prev and macd_curr > sig_curr:
        return "BULLISH_CROSS"
    elif macd_prev > sig_prev and macd_curr < sig_curr:
        return "BEARISH_CROSS"
    elif macd_curr > sig_curr:
        return "BULLISH"
    elif macd_curr < sig_curr:
        return "BEARISH"
    return "NONE"


def detect_bb_signal(df: pd.DataFrame, live_price: float) -> str:
    """Detect Bollinger Band signal."""
    last = df.iloc[-1]
    upper = last["bb_upper"]
    lower = last["bb_lower"]
    mid   = last["bb_mid"]

    if live_price <= lower:
        return "OVERSOLD"       # Price at lower band — possible bounce up
    elif live_price >= upper:
        return "OVERBOUGHT"     # Price at upper band — possible reversal down
    elif live_price > mid:
        return "ABOVE_MID"
    else:
        return "BELOW_MID"


def detect_volume_signal(df: pd.DataFrame) -> str:
    """Check if current volume is above average (confirms moves)."""
    last = df.iloc[-1]
    vol    = last["volume"]
    vol_ma = last["vol_ma20"]
    if pd.isna(vol_ma) or vol_ma == 0:
        return "NORMAL"
    ratio = vol / vol_ma
    if ratio >= 1.5:
        return "HIGH"       # Strong volume — confirms signal
    elif ratio >= 1.2:
        return "ABOVE_AVG"
    elif ratio < 0.7:
        return "LOW"        # Weak volume — signal less reliable
    return "NORMAL"


def compute_signal_score(df: pd.DataFrame, live_price: float) -> tuple:
    """
    Compute a 0-100 signal strength score.
    Higher score = stronger BUY signal
    Lower score  = stronger SELL signal
    50 = neutral

    Returns: (score, signal, details_dict)
    """
    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) >= 2 else last

    score = 50  # Start neutral
    details = {}

    # ── EMA Alignment (max ±20 points) ────────────────────────────────────
    e9, e21, e50 = last["ema9"], last["ema21"], last["ema50"]
    if e9 > e21 > e50:
        score += 20
        details["ema"] = "STRONG BULL (+20)"
    elif e9 > e21:
        score += 10
        details["ema"] = "BULL (+10)"
    elif e9 < e21 < e50:
        score -= 20
        details["ema"] = "STRONG BEAR (-20)"
    elif e9 < e21:
        score -= 10
        details["ema"] = "BEAR (-10)"
    else:
        details["ema"] = "NEUTRAL (0)"

    # ── RSI (max ±15 points) ──────────────────────────────────────────────
    rsi = last["rsi14"]
    if rsi < 30:
        score += 15
        details["rsi"] = f"OVERSOLD {rsi:.1f} (+15)"
    elif rsi < 45:
        score += 8
        details["rsi"] = f"WEAK {rsi:.1f} (+8)"
    elif rsi > 70:
        score -= 15
        details["rsi"] = f"OVERBOUGHT {rsi:.1f} (-15)"
    elif rsi > 55:
        score -= 8
        details["rsi"] = f"STRONG {rsi:.1f} (-8)"
    else:
        details["rsi"] = f"NEUTRAL {rsi:.1f} (0)"

    # ── MACD (max ±20 points) ─────────────────────────────────────────────
    macd_sig = detect_macd_signal(df)
    if macd_sig == "BULLISH_CROSS":
        score += 20
        details["macd"] = "BULL CROSS (+20)"
    elif macd_sig == "BULLISH":
        score += 8
        details["macd"] = "BULL (+8)"
    elif macd_sig == "BEARISH_CROSS":
        score -= 20
        details["macd"] = "BEAR CROSS (-20)"
    elif macd_sig == "BEARISH":
        score -= 8
        details["macd"] = "BEAR (-8)"
    else:
        details["macd"] = "NEUTRAL (0)"

    # ── Bollinger Bands (max ±15 points) ─────────────────────────────────
    bb_sig = detect_bb_signal(df, live_price)
    if bb_sig == "OVERSOLD":
        score += 15
        details["bb"] = "AT LOWER BAND (+15)"
    elif bb_sig == "ABOVE_MID":
        score += 5
        details["bb"] = "ABOVE MID (+5)"
    elif bb_sig == "OVERBOUGHT":
        score -= 15
        details["bb"] = "AT UPPER BAND (-15)"
    elif bb_sig == "BELOW_MID":
        score -= 5
        details["bb"] = "BELOW MID (-5)"
    else:
        details["bb"] = "NEUTRAL (0)"

    # ── Volume confirmation (max ±10 points) ─────────────────────────────
    vol_sig = detect_volume_signal(df)
    if vol_sig == "HIGH":
        # High volume confirms whichever direction we're pointing
        if score > 50:
            score += 10
            details["vol"] = "HIGH CONFIRMS BUY (+10)"
        else:
            score -= 10
            details["vol"] = "HIGH CONFIRMS SELL (-10)"
    elif vol_sig == "LOW":
        # Low volume — reduce confidence
        score = 50 + (score - 50) * 0.7  # Pull toward neutral
        details["vol"] = "LOW VOLUME (signal weakened)"
    else:
        details["vol"] = "NORMAL (0)"

    # Clamp to 0-100
    score = max(0, min(100, int(score)))

    # Determine final signal
    if score >= 70:
        signal = "BUY"
    elif score <= 30:
        signal = "SELL"
    else:
        signal = "NONE"

    details["bb_sig"]   = bb_sig
    details["macd_sig"] = macd_sig
    details["vol_sig"]  = vol_sig

    return score, signal, details


# =============================================================================
# SUPPORT & RESISTANCE
# =============================================================================

def find_support_resistance(df: pd.DataFrame):
    recent = df.tail(SR_LOOKBACK)
    lows, highs = [], []

    for i in range(1, len(recent) - 1):
        pl = recent.iloc[i-1]["low"];  cl = recent.iloc[i]["low"];  nl = recent.iloc[i+1]["low"]
        ph = recent.iloc[i-1]["high"]; ch = recent.iloc[i]["high"]; nh = recent.iloc[i+1]["high"]
        if cl < pl and cl < nl:
            lows.append(cl)
        if ch > ph and ch > nh:
            highs.append(ch)

    support    = round(np.mean(lows[-3:]),  2) if lows  else round(recent["low"].min(),  2)
    resistance = round(np.mean(highs[-3:]), 2) if highs else round(recent["high"].max(), 2)
    return support, resistance


# =============================================================================
# TERMINAL DISPLAY
# =============================================================================

def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")


def score_bar(score: int, width: int = 30) -> str:
    """Draw a visual score bar from 0-100."""
    filled = int(score / 100 * width)
    empty  = width - filled

    if score >= 70:
        bar_colour = GREEN
    elif score <= 30:
        bar_colour = RED
    else:
        bar_colour = YELLOW

    bar = f"{bar_colour}{'█' * filled}{DIM}{'░' * empty}{RESET}"
    return bar


def colour_value(val: float, good_direction: str = "high") -> str:
    """Colour a value green/red based on context."""
    if good_direction == "high":
        return f"{GREEN}{val:,.2f}{RESET}" if val >= 0 else f"{RED}{val:,.2f}{RESET}"
    else:
        return f"{RED}{val:,.2f}{RESET}" if val >= 0 else f"{GREEN}{val:,.2f}{RESET}"


def draw_dashboard(df, live_price, prev_price, trend, score, signal,
                   details, support, resistance, stats_24h, tracker,
                   last_signals_list, error_msg=""):

    clear_screen()
    now  = datetime.datetime.now().strftime("%Y-%m-%d  %H:%M:%S")
    last = df.iloc[-1]

    # ── Header ────────────────────────────────────────────────────────────
    print(f"{BOLD}{CYAN}{'═'*74}{RESET}")
    print(f"{BOLD}{CYAN}  📊  BTC/USDT ADVANCED DASHBOARD  |  Binance Real-Time Data{RESET}")
    print(f"{BOLD}{CYAN}{'═'*74}{RESET}")
    print(f"{DIM}  ⚠  Real Binance data only — NOT connected to OlympTrade OTC prices{RESET}")
    print(f"{BOLD}{CYAN}{'─'*74}{RESET}")

    # ── Live Price + 24h stats ────────────────────────────────────────────
    arrow = f"{GREEN}▲{RESET}" if live_price >= prev_price else f"{RED}▼{RESET}"
    price_col = GREEN if live_price >= prev_price else RED
    chg   = stats_24h.get("change_pct", 0)
    chg_c = GREEN if chg >= 0 else RED
    chg_s = "▲" if chg >= 0 else "▼"

    print(f"  {BOLD}Live Price  :{RESET}  {price_col}{BOLD}$ {live_price:>12,.2f}{RESET}  {arrow}   {DIM}{now}{RESET}")

    if stats_24h:
        print(f"  {BOLD}24h Change  :{RESET}  {chg_c}{chg_s} {abs(chg):.2f}%{RESET}   "
              f"{DIM}High: ${stats_24h['high_24h']:,.2f}   Low: ${stats_24h['low_24h']:,.2f}{RESET}")
    print(f"{BOLD}{CYAN}{'─'*74}{RESET}")

    # ── Indicator Values ──────────────────────────────────────────────────
    e9  = last["ema9"]
    e21 = last["ema21"]
    e50 = last["ema50"]
    rsi = last["rsi14"]
    macd_val  = last["macd"]
    macd_sig  = last["macd_signal"]
    macd_hist = last["macd_hist"]
    bb_upper  = last["bb_upper"]
    bb_lower  = last["bb_lower"]
    bb_mid    = last["bb_mid"]
    bb_width  = last["bb_width"]
    vol       = last["volume"]
    vol_ma    = last["vol_ma20"]
    atr       = last["atr"]

    # EMA colours
    ema_bull = e9 > e21
    e9_c  = GREEN if ema_bull else RED
    e21_c = GREEN if e9 > e21 else RED

    # RSI colour
    if rsi >= 70:
        rsi_c = f"{RED}{rsi:.2f} ⚠ OVERBOUGHT{RESET}"
    elif rsi <= 30:
        rsi_c = f"{GREEN}{rsi:.2f} ⚠ OVERSOLD{RESET}"
    elif rsi >= 50:
        rsi_c = f"{GREEN}{rsi:.2f}{RESET}"
    else:
        rsi_c = f"{RED}{rsi:.2f}{RESET}"

    # MACD colour
    hist_c = GREEN if macd_hist >= 0 else RED
    macd_arrow = "▲" if macd_hist >= 0 else "▼"

    print(f"  {BOLD}EMA  9/21/50:{RESET}  "
          f"{e9_c}${e9:>10,.2f}{RESET} / "
          f"{e21_c}${e21:>10,.2f}{RESET} / "
          f"{DIM}${e50:>10,.2f}{RESET}")

    print(f"  {BOLD}RSI 14      :{RESET}  {rsi_c}")

    print(f"  {BOLD}MACD        :{RESET}  "
          f"MACD={CYAN}{macd_val:+.2f}{RESET}  "
          f"Signal={CYAN}{macd_sig:+.2f}{RESET}  "
          f"Hist={hist_c}{macd_hist:+.2f} {macd_arrow}{RESET}")

    print(f"  {BOLD}Bollinger   :{RESET}  "
          f"Upper={RED}${bb_upper:,.2f}{RESET}  "
          f"Mid={WHITE}${bb_mid:,.2f}{RESET}  "
          f"Lower={GREEN}${bb_lower:,.2f}{RESET}  "
          f"{DIM}Width={bb_width:.2f}%{RESET}")

    vol_ratio = vol / vol_ma if vol_ma and vol_ma > 0 else 1.0
    vol_c = GREEN if vol_ratio >= 1.2 else (RED if vol_ratio < 0.8 else WHITE)
    print(f"  {BOLD}Volume      :{RESET}  "
          f"{vol_c}{vol:,.2f}{RESET}  "
          f"{DIM}(MA: {vol_ma:,.2f}  Ratio: {vol_ratio:.2f}x){RESET}  "
          f"ATR={YELLOW}{atr:.2f}{RESET}")

    print(f"  {BOLD}Support     :{RESET}  {GREEN}${support:,.2f}{RESET}   "
          f"{BOLD}Resistance  :{RESET}  {RED}${resistance:,.2f}{RESET}")

    print(f"{BOLD}{CYAN}{'─'*74}{RESET}")

    # ── Trend ─────────────────────────────────────────────────────────────
    if "STRONG BULL" in trend:
        trend_str = f"{GREEN}{BOLD}▲▲ STRONG BULLISH (EMA 9>21>50){RESET}"
    elif trend == "BULLISH":
        trend_str = f"{GREEN}{BOLD}▲ BULLISH (EMA 9>21){RESET}"
    elif "STRONG BEAR" in trend:
        trend_str = f"{RED}{BOLD}▼▼ STRONG BEARISH (EMA 9<21<50){RESET}"
    elif trend == "BEARISH":
        trend_str = f"{RED}{BOLD}▼ BEARISH (EMA 9<21){RESET}"
    else:
        trend_str = f"{YELLOW}{BOLD}↔ SIDEWAYS{RESET}"

    print(f"  {BOLD}Trend       :{RESET}  {trend_str}")

    # ── Signal Score ──────────────────────────────────────────────────────
    bar = score_bar(score)
    if score >= 70:
        score_label = f"{GREEN}{BOLD}{score}/100  →  BUY ZONE{RESET}"
    elif score <= 30:
        score_label = f"{RED}{BOLD}{score}/100  →  SELL ZONE{RESET}"
    else:
        score_label = f"{YELLOW}{score}/100  →  NEUTRAL ZONE{RESET}"

    print(f"  {BOLD}Score       :{RESET}  [{bar}]  {score_label}")

    # ── Signal ────────────────────────────────────────────────────────────
    if signal == "BUY":
        sig_str = f"{BG_GREEN}{BOLD}  ✦  BUY SIGNAL — Score {score}/100  {RESET}"
    elif signal == "SELL":
        sig_str = f"{BG_RED}{BOLD}  ✦  SELL SIGNAL — Score {score}/100  {RESET}"
    else:
        sig_str = f"{DIM}  —  No strong signal (score {score}/100 — neutral zone)  {RESET}"

    print(f"  {BOLD}Signal      :{RESET}  {sig_str}")

    # ── Score Breakdown ───────────────────────────────────────────────────
    print(f"{BOLD}{CYAN}{'─'*74}{RESET}")
    print(f"  {BOLD}{WHITE}Score Breakdown:{RESET}")
    print(f"  {DIM}  EMA  : {details.get('ema',  'N/A'):<28}"
          f"  RSI  : {details.get('rsi',  'N/A')}{RESET}")
    print(f"  {DIM}  MACD : {details.get('macd', 'N/A'):<28}"
          f"  BB   : {details.get('bb',   'N/A')}{RESET}")
    print(f"  {DIM}  Vol  : {details.get('vol',  'N/A')}{RESET}")
    print(f"{BOLD}{CYAN}{'─'*74}{RESET}")

    # ── Last N candles ────────────────────────────────────────────────────
    print(f"  {BOLD}{WHITE}Last {CANDLES_DISPLAY} Candles{RESET}")
    print(f"  {DIM}{'Time':<7} {'Close':>10} {'RSI':>7} {'MACD_H':>8} {'EMA9':>10} {'Vol':>10}  Dir{RESET}")
    print(f"  {DIM}{'─'*60}{RESET}")

    for _, row in df.tail(CANDLES_DISPLAY).iterrows():
        t   = row["open_time"].strftime("%H:%M")
        o, c = row["open"], row["close"]
        rv  = row["rsi14"]
        mh  = row["macd_hist"]
        e9v = row["ema9"]
        v   = row["volume"]

        dir_sym = f"{GREEN}▲{RESET}" if c >= o else f"{RED}▼{RESET}"
        c_col   = GREEN if c >= o else RED
        r_col   = GREEN if rv >= 50 else RED
        m_col   = GREEN if mh >= 0 else RED

        print(f"  {DIM}{t:<7}{RESET}"
              f" {c_col}{c:>10,.2f}{RESET}"
              f" {r_col}{rv:>7.1f}{RESET}"
              f" {m_col}{mh:>8.2f}{RESET}"
              f" {e9v:>10,.2f}"
              f" {v:>10,.2f}"
              f"  {dir_sym}")

    print(f"{BOLD}{CYAN}{'─'*74}{RESET}")

    # ── Signal History ────────────────────────────────────────────────────
    buy_total  = tracker.get("total_buy_signals", 0)
    sell_total = tracker.get("total_sell_signals", 0)
    print(f"  {BOLD}{WHITE}Signal History:{RESET}  "
          f"{GREEN}BUY: {buy_total}{RESET}   {RED}SELL: {sell_total}{RESET}")

    if last_signals_list:
        print(f"  {DIM}Recent signals:{RESET}")
        for s in last_signals_list[-5:]:
            sc = GREEN if s["signal"] == "BUY" else RED
            print(f"  {DIM}  {s['time'][-8:]}  {sc}{s['signal']:4}{RESET}"
                  f"  {DIM}@ ${s['price']:,.2f}  score={s['score']}{RESET}")

    print(f"{BOLD}{CYAN}{'─'*74}{RESET}")

    # ── Footer ────────────────────────────────────────────────────────────
    print(f"  {DIM}Saved: {CSV_FILE}  |  Signals: {TRACKER_FILE}  |"
          f"  Refresh: {UPDATE_EVERY}s  |  Ctrl+C to quit{RESET}")

    if error_msg:
        print(f"\n  {YELLOW}⚠  {error_msg}{RESET}")

    print(f"{BOLD}{CYAN}{'═'*74}{RESET}\n")


# =============================================================================
# MAIN LOOP
# =============================================================================

def main():
    init_csv()
    tracker     = load_tracker()
    prev_price  = 0.0
    error_msg   = ""
    last_ts     = None
    last_signal = "NONE"
    stats_24h   = {}
    stats_tick  = 0   # Refresh 24h stats every 30 cycles

    print(f"{CYAN}  Connecting to Binance API...{RESET}")
    time.sleep(1)

    while True:
        try:
            # Fetch candle data and indicators
            df = fetch_candles()
            df = compute_indicators(df)
            df = df.dropna(subset=["ema9", "ema21", "ema50", "rsi14",
                                   "macd", "macd_signal", "bb_upper"])

            live_price = fetch_live_price()

            # Refresh 24h stats every 30 cycles (~60s)
            if stats_tick % 30 == 0:
                stats_24h = fetch_24h_stats()
            stats_tick += 1

            trend                  = detect_trend(df)
            score, signal, details = compute_signal_score(df, live_price)
            support, resistance    = find_support_resistance(df)

            # Log signal if new
            if signal != "NONE" and signal != last_signal:
                log_signal(
                    tracker, signal, live_price, score,
                    trend, df.iloc[-1]["rsi14"],
                    details.get("macd_sig", ""), details.get("bb_sig", "")
                )
                last_signal = signal

            last_signals_list = tracker.get("signals_log", [])

            draw_dashboard(
                df, live_price, prev_price,
                trend, score, signal, details,
                support, resistance, stats_24h,
                tracker, last_signals_list, error_msg
            )

            prev_price = live_price
            error_msg  = ""

            # Save to CSV once per candle
            last_row = df.iloc[-1]
            ts = str(last_row["open_time"])
            if ts != last_ts:
                append_csv({
                    "timestamp"   : ts,
                    "open"        : round(last_row["open"],      2),
                    "high"        : round(last_row["high"],      2),
                    "low"         : round(last_row["low"],       2),
                    "close"       : round(last_row["close"],     2),
                    "volume"      : round(last_row["volume"],    4),
                    "ema9"        : round(last_row["ema9"],      2),
                    "ema21"       : round(last_row["ema21"],     2),
                    "ema50"       : round(last_row["ema50"],     2),
                    "rsi14"       : round(last_row["rsi14"],     2),
                    "macd"        : round(last_row["macd"],      4),
                    "macd_signal" : round(last_row["macd_signal"], 4),
                    "macd_hist"   : round(last_row["macd_hist"], 4),
                    "bb_upper"    : round(last_row["bb_upper"],  2),
                    "bb_mid"      : round(last_row["bb_mid"],    2),
                    "bb_lower"    : round(last_row["bb_lower"],  2),
                    "trend"       : trend,
                    "signal"      : signal,
                    "score"       : score,
                })
                last_ts = ts

        except requests.exceptions.ConnectionError:
            error_msg = "Connection failed. Check internet connection."
        except requests.exceptions.Timeout:
            error_msg = "Request timed out. Retrying..."
        except requests.exceptions.HTTPError as e:
            error_msg = f"HTTP error: {e}"
        except KeyboardInterrupt:
            print(f"\n{YELLOW}  Stopped. Data saved to {CSV_FILE} and {TRACKER_FILE}{RESET}\n")
            sys.exit(0)
        except Exception as e:
            error_msg = str(e)[:80]

        time.sleep(UPDATE_EVERY)


# =============================================================================
# ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    if sys.version_info < (3, 7):
        print("Python 3.7+ required.")
        sys.exit(1)

    missing = []
    for lib in ["requests", "pandas", "numpy", "ta"]:
        try:
            __import__(lib)
        except ImportError:
            missing.append(lib)

    if missing:
        print(f"Installing: {', '.join(missing)}")
        os.system(f"{sys.executable} -m pip install {' '.join(missing)} --quiet")

    main()