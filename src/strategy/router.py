"""Route strategy behavior by regime."""

from __future__ import annotations


def route_regime(regime: str) -> dict:
    if regime.startswith("trend"):
        return {"mode": "continuation_breakout", "size_mult": 1.0, "stop_mult": 1.0}
    if regime == "range":
        return {"mode": "mean_reversion", "size_mult": 0.6, "stop_mult": 0.8}
    if regime == "high_volatility":
        return {"mode": "volatility_guarded", "size_mult": 0.5, "stop_mult": 1.4}
    return {"mode": "defensive_hold", "size_mult": 0.2, "stop_mult": 1.2}

