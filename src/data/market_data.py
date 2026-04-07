"""Market data — real Binance public API with in-memory cache and synthetic fallback."""

from __future__ import annotations

import json
import threading
import time as _time
import urllib.request
from typing import Optional

import numpy as np
import pandas as pd

# ── Binance symbol mapping ────────────────────────────────────────────────────
BINANCE_MAP: dict[str, str] = {
    "BTC": "BTCUSDT", "ETH": "ETHUSDT", "SOL": "SOLUSDT",
    "AVAX": "AVAXUSDT", "LINK": "LINKUSDT", "ARB": "ARBUSDT", "SUI": "SUIUSDT",
}

_FALLBACK_PRICES: dict[str, float] = {
    "BTC": 68000, "ETH": 2084, "SOL": 130, "AVAX": 20,
    "LINK": 12, "ARB": 0.40, "SUI": 1.5,
}

# ── Caches ────────────────────────────────────────────────────────────────────
# KEY NOW INCLUDES LIMIT to avoid 3-bar cache polluting 200-bar cache
_klines_cache: dict[str, tuple[float, pd.DataFrame]] = {}
_price_cache:  dict[str, tuple[float, float]] = {}
_cache_lock = threading.Lock()

KLINES_TTL = 60   # seconds — candles change every 5 minutes, 60s is plenty
PRICE_TTL  = 2    # seconds — fast price updates


# ── Internal fetchers ─────────────────────────────────────────────────────────
def _binance_request(url: str, timeout: int = 6) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "CryptoPaperBot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _fetch_klines(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
    raw = json.loads(_binance_request(url))
    df = pd.DataFrame(raw, columns=[
        "open_time", "open", "high", "low", "close", "volume",
        "close_time", "quote_vol", "trades", "tbbase", "tbquote", "ignore",
    ])
    df["timestamp"] = pd.to_datetime(df["open_time"].astype("int64"), unit="ms", utc=True)
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = df[c].astype(float)
    return df[["timestamp", "open", "high", "low", "close", "volume"]].copy()


def _fetch_spot_price(symbol: str) -> float:
    url = f"https://api.binance.com/api/v3/ticker/price?symbol={symbol}"
    return float(json.loads(_binance_request(url, timeout=4))["price"])


# ── Public interface ──────────────────────────────────────────────────────────
def fetch_ohlcv(asset: str, interval: str = "5m", limit: int = 200) -> pd.DataFrame:
    """Fetch OHLCV from Binance with cache. Cache key includes limit to prevent pollution."""
    symbol = BINANCE_MAP.get(asset.upper(), asset.upper() + "USDT")
    key = f"{symbol}_{interval}_{limit}"   # ← FIX: include limit in key
    now = _time.time()

    with _cache_lock:
        if key in _klines_cache:
            cached_ts, cached_df = _klines_cache[key]
            if now - cached_ts < KLINES_TTL:
                return cached_df

    try:
        df = _fetch_klines(symbol, interval, limit)
        with _cache_lock:
            _klines_cache[key] = (now, df)
        return df
    except Exception as exc:
        print(f"[market] Binance klines error {symbol}: {exc}")
        with _cache_lock:
            if key in _klines_cache:
                return _klines_cache[key][1]   # stale but usable
        return _synthetic_fallback(asset, interval, limit)


def fetch_live_price(asset: str) -> Optional[float]:
    """Real-time spot price from Binance (2-second cache)."""
    symbol = BINANCE_MAP.get(asset.upper(), asset.upper() + "USDT")
    now = _time.time()

    with _cache_lock:
        if symbol in _price_cache:
            cached_ts, cached_price = _price_cache[symbol]
            if now - cached_ts < PRICE_TTL:
                return cached_price

    try:
        price = _fetch_spot_price(symbol)
        with _cache_lock:
            _price_cache[symbol] = (now, price)
        return price
    except Exception as exc:
        print(f"[market] Price fetch error {symbol}: {exc}")
        with _cache_lock:
            return _price_cache[symbol][1] if symbol in _price_cache else None


def get_live_tick(asset: str) -> dict:
    """
    Current in-progress 5-min candle.
    Uses the 200-bar klines cache (already warm from /market) + fresh spot price.
    Does NOT fetch its own klines to avoid cache pollution.
    """
    # Reuse the same 200-bar cache that /market uses
    df = fetch_ohlcv(asset, "5m", limit=200)
    live_price = fetch_live_price(asset)

    bar = df.iloc[-1]
    bar_open_ts = int(bar["timestamp"].timestamp())
    now = int(_time.time())
    seconds_into_bar = max(0, min(299, now - bar_open_ts))

    current_close = live_price if live_price is not None else float(bar["close"])
    bar_high = max(float(bar["high"]), current_close)
    bar_low  = min(float(bar["low"]),  current_close)

    return {
        "time":             bar_open_ts,
        "open":             round(float(bar["open"]), 4),
        "high":             round(bar_high, 4),
        "low":              round(bar_low, 4),
        "close":            round(current_close, 4),
        "volume":           round(float(bar["volume"]), 2),
        "seconds_into_bar": seconds_into_bar,
        "progress_pct":     round(seconds_into_bar / 300 * 100, 1),
        "live_price":       round(current_close, 4),
    }


async def fetch_multi_tf(asset: str) -> dict[str, pd.DataFrame]:
    return {
        "5m": fetch_ohlcv(asset, "5m", limit=200),
        "4h": fetch_ohlcv(asset, "4h", limit=100),
    }


def prewarm_cache(assets: list[str]) -> None:
    """Pre-fetch all assets into cache at startup so first requests are instant."""
    for asset in assets:
        try:
            fetch_ohlcv(asset, "5m", limit=200)
            fetch_live_price(asset)
            print(f"[market] Cache warmed: {asset}")
        except Exception as e:
            print(f"[market] Prewarm failed {asset}: {e}")


# ── Synthetic fallback ────────────────────────────────────────────────────────
def _synthetic_fallback(asset: str, interval: str, bars: int) -> pd.DataFrame:
    base_seed = abs(hash((asset, interval))) % (2**32)
    rng = np.random.default_rng(base_seed)
    now_snapped = (int(_time.time()) // 300) * 300
    start_ts = now_snapped - bars * 300
    idx = pd.to_datetime([start_ts + i * 300 for i in range(bars)], unit="s", utc=True)
    anchor = _FALLBACK_PRICES.get(asset.upper(), 100.0)
    returns = rng.normal(0, 0.003, bars)
    price_series = anchor * np.exp(np.cumsum(returns))
    spread = price_series * 0.005
    open_arr = np.roll(price_series, 1); open_arr[0] = price_series[0]
    close_arr = price_series.copy()
    high_arr = np.maximum(open_arr, close_arr) + np.abs(rng.normal(0, spread))
    low_arr  = np.minimum(open_arr, close_arr) - np.abs(rng.normal(0, spread))
    volume = np.abs(rng.normal(anchor * 5, anchor, bars)).clip(10)
    return pd.DataFrame({
        "timestamp": idx,
        "open": open_arr, "high": high_arr,
        "low": low_arr,   "close": close_arr, "volume": volume,
    })


# Keep old name for backward compat
def generate_synthetic_ohlcv(asset: str, interval: str, bars: int = 200) -> pd.DataFrame:
    return fetch_ohlcv(asset, interval, bars)
