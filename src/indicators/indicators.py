"""Local indicator computation."""

from __future__ import annotations

import pandas as pd


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    x = df.copy()
    x["ema20"] = x["close"].ewm(span=20).mean()
    x["ema50"] = x["close"].ewm(span=50).mean()
    delta = x["close"].diff()
    gains = delta.clip(lower=0).rolling(7).mean()
    losses = -delta.clip(upper=0).rolling(7).mean()
    x["rsi7"] = 100 - (100 / (1 + gains / losses.replace(0, 1e-9)))
    gains14 = delta.clip(lower=0).rolling(14).mean()
    losses14 = -delta.clip(upper=0).rolling(14).mean()
    x["rsi14"] = 100 - (100 / (1 + gains14 / losses14.replace(0, 1e-9)))
    ema12 = x["close"].ewm(span=12).mean()
    ema26 = x["close"].ewm(span=26).mean()
    x["macd"] = ema12 - ema26
    x["macd_signal"] = x["macd"].ewm(span=9).mean()
    x["macd_hist"] = x["macd"] - x["macd_signal"]
    tr = pd.concat(
        [
            (x["high"] - x["low"]).abs(),
            (x["high"] - x["close"].shift(1)).abs(),
            (x["low"] - x["close"].shift(1)).abs(),
        ],
        axis=1,
    ).max(axis=1)
    x["atr"] = tr.rolling(14).mean()
    m = x["close"].rolling(20).mean()
    s = x["close"].rolling(20).std(ddof=0)
    x["bb_mid"] = m
    x["bb_upper"] = m + 2 * s
    x["bb_lower"] = m - 2 * s
    up = x["high"].diff()
    down = -x["low"].diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    atr = tr.rolling(14).mean().replace(0, 1e-9)
    plus_di = 100 * (plus_dm.rolling(14).sum() / atr)
    minus_di = 100 * (minus_dm.rolling(14).sum() / atr)
    dx = ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, 1e-9)) * 100
    x["adx"] = dx.rolling(14).mean()
    x["obv"] = (x["volume"] * x["close"].diff().fillna(0).apply(lambda a: 1 if a > 0 else (-1 if a < 0 else 0))).cumsum()
    x["vwap"] = (x["close"] * x["volume"]).cumsum() / x["volume"].cumsum().replace(0, 1e-9)
    return x


def latest_snapshot(df: pd.DataFrame) -> dict:
    row = df.iloc[-1]
    return {k: float(row[k]) for k in df.columns if k not in ("timestamp",)}

