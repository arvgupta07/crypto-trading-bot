"""Deterministic regime classification — calibrated for real Binance 5-min data."""

from __future__ import annotations


def classify_regime(snapshot: dict) -> tuple[str, float]:
    """
    Classifies the current market regime using real indicator values.
    Returns (regime_name, confidence 0-1).
    
    Real ETH 5m ATR is ~$5-20 on a $2000 price → atr/price ≈ 0.25%-1%.
    Real BTC 5m ATR is ~$50-200 on a $68000 price → atr/price ≈ 0.07%-0.3%.
    """
    ema20  = snapshot.get("ema20", 0)
    ema50  = snapshot.get("ema50", 0)
    adx    = snapshot.get("adx", 0)
    atr    = snapshot.get("atr", 0)
    close  = max(snapshot.get("close", 1), 1e-9)
    volume = snapshot.get("volume", 0)
    rsi14  = snapshot.get("rsi14", 50)

    vol_ratio = atr / close   # e.g. 0.003 for 0.3%
    usd_volume = volume * close

    # Low liquidity: under $10k in volume (very small/illiquid bar)
    if usd_volume < 10_000:
        return "low_liquidity", 0.9

    # Extreme volatility: ATR > 3% of price (major news event or crash)
    if vol_ratio > 0.03:
        return "high_volatility", min(1.0, vol_ratio * 20)

    # Strong trend up: ADX > 20, EMA20 > EMA50, RSI confirms
    if adx > 20 and ema20 > ema50 and rsi14 > 45:
        confidence = min(1.0, adx / 50)
        return "trend_up", confidence

    # Strong trend down: ADX > 20, EMA20 < EMA50, RSI confirms
    if adx > 20 and ema20 < ema50 and rsi14 < 55:
        confidence = min(1.0, adx / 50)
        return "trend_down", confidence

    # Moderate trend up (weaker ADX)
    if adx > 15 and ema20 > ema50:
        return "trend_up", min(0.65, adx / 50)

    # Moderate trend down (weaker ADX)
    if adx > 15 and ema20 < ema50:
        return "trend_down", min(0.65, adx / 50)

    # Event risk: very low volatility (tight range before a breakout)
    if vol_ratio < 0.0005:
        return "event_risk", 0.55

    # Default: ranging / no trend
    return "range", 0.60
