"""Deterministic entry quality score — calibrated for real Binance data."""

from __future__ import annotations


def compute_entry_score(snapshot: dict, regime: str) -> tuple[float, dict]:
    """
    Score 0-100 across 5 factors (each 0-20).
    Calibrated to work with real market data from Binance.
    """
    ema20 = snapshot.get("ema20", 0)
    ema50 = snapshot.get("ema50", 0)
    rsi14 = snapshot.get("rsi14", 50)
    macd_hist = snapshot.get("macd_hist", 0)
    atr = snapshot.get("atr", 0)
    close = max(snapshot.get("close", 1), 1e-9)
    vwap = snapshot.get("vwap", close)
    volume = snapshot.get("volume", 0)  # Binance volume in base asset (e.g. ETH, BTC)
    quote_threshold = close * 5         # 5x current price = reasonable quote volume proxy

    # 1. HTF/LTF Alignment — EMA20 vs EMA50
    atr_pct = atr / close
    ema_spread_pct = abs(ema20 - ema50) / close
    if ema_spread_pct > 0.002:          # EMAs clearly separated (>0.2% apart)
        htf_ltf_alignment = 20
    elif ema_spread_pct > 0.0005:       # Some separation
        htf_ltf_alignment = 14
    else:                               # EMAs very close — no trend yet
        htf_ltf_alignment = 6

    # 2. Momentum — MACD histogram + RSI
    if macd_hist > 0 and rsi14 > 50:
        momentum = 20                   # Both agree: bullish
    elif macd_hist < 0 and rsi14 < 50:
        momentum = 20                   # Both agree: bearish (valid for short)
    elif macd_hist != 0 or (rsi14 > 45 and rsi14 < 55):
        momentum = 12                   # Partial agreement
    else:
        momentum = 6

    # 3. Volatility — ATR as % of price (want meaningful movement)
    if 0.001 < atr_pct < 0.04:         # 0.1%–4% range — good for most assets
        vol = 20
    elif 0.04 <= atr_pct < 0.07:       # High but manageable
        vol = 12
    elif atr_pct <= 0.001:             # Basically flat
        vol = 4
    else:                               # Extremely volatile (>7%)
        vol = 4

    # 4. Structure vs VWAP (price position)
    vwap_dist_pct = (close - vwap) / vwap
    if abs(vwap_dist_pct) < 0.001:     # Basically at VWAP — about to break
        structure = 14
    elif vwap_dist_pct > 0:            # Above VWAP — bullish
        structure = 20
    else:                               # Below VWAP — bearish (valid for short signals)
        structure = 14                  # Still tradeable on the short side

    # 5. Liquidity — volume relative to asset price
    # Convert to USD-equivalent: volume * price; threshold = $100k minimum
    usd_volume = volume * close
    if usd_volume > 5_000_000:         # Very liquid (BTC, ETH)
        liquidity = 20
    elif usd_volume > 500_000:         # Liquid (SOL, AVAX)
        liquidity = 16
    elif usd_volume > 50_000:          # Moderate (ARB, LINK)
        liquidity = 12
    else:                               # Low liquidity
        liquidity = 4

    base = htf_ltf_alignment + momentum + vol + structure + liquidity

    # Regime-based penalization
    if regime in {"low_liquidity", "event_risk"}:
        base *= 0.5
    elif regime == "high_volatility":
        base *= 0.8

    components = {
        "htf_ltf_alignment":   htf_ltf_alignment,
        "momentum_confirmation": momentum,
        "volatility_suitability": vol,
        "structure_quality_rr":  structure,
        "liquidity_quality":     liquidity,
    }
    return min(100.0, float(base)), components
