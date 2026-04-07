"""Customizable indicator-based entry strategy.

Each account can configure which indicators must agree before the bot trades:
- ema:  EMA20 vs EMA50 crossover direction
- vwap: Price above/below VWAP
- rsi:  RSI > 50 (bull) / < 50 (bear)
- bb:   Price outside Bollinger Bands (mean-reversion / breakout)
- macd: MACD histogram direction
- smc:  Smart Money Concepts signal

mode="all_must_agree"  → ALL selected indicators must agree → conservative
mode="any_agrees"      → ANY indicator gives a signal → aggressive
mode="majority"        → More than half must agree
"""

from __future__ import annotations

from typing import Literal


IndicatorName = Literal["ema", "vwap", "rsi", "bb", "macd", "smc"]

DEFAULT_CONFIG = {
    "indicators": ["ema", "rsi", "vwap"],
    "mode":       "all_must_agree",
    "use_smc":    False,
    "threshold":  70,
}


def evaluate_indicators(
    snapshot: dict,
    smc_signal: str | None,
    config: dict,
) -> tuple[str, str, dict[str, str]]:
    """
    Evaluate each configured indicator and return a combined signal.

    Returns:
        signal:    "buy" | "sell" | "hold"
        reason:    human-readable explanation
        votes:     {indicator: "bull" | "bear" | "neutral"} for UI display
    """
    indicators: list[str] = config.get("indicators", ["ema", "rsi", "vwap"])
    mode:        str       = config.get("mode", "all_must_agree")
    use_smc:     bool      = config.get("use_smc", False)

    votes: dict[str, str] = {}
    bull_count = 0
    bear_count = 0
    neutral_count = 0

    for ind in indicators:
        v = _vote(ind, snapshot, smc_signal)
        votes[ind] = v
        if v == "bull":
            bull_count += 1
        elif v == "bear":
            bear_count += 1
        else:
            neutral_count += 1

    # SMC can override or add a vote
    if use_smc and smc_signal in ("buy", "sell"):
        smc_v = "bull" if smc_signal == "buy" else "bear"
        votes["smc"] = smc_v
        if smc_v == "bull":   bull_count  += 1
        elif smc_v == "bear": bear_count  += 1
    elif use_smc:
        votes["smc"] = "neutral"
        neutral_count += 1

    n = len(votes)
    if n == 0:
        return "hold", "no_indicators_configured", votes

    # ── Determine signal from votes ─────────────────────────────────────
    if mode == "all_must_agree":
        if bull_count == n:
            return "buy", f"all {n} indicators bullish", votes
        if bear_count == n:
            return "sell", f"all {n} indicators bearish", votes
        return "hold", f"disagreement: {bull_count}↑ {bear_count}↓ {neutral_count}→", votes

    elif mode == "any_agrees":
        if bull_count > 0 and bear_count == 0:
            return "buy", f"{bull_count}/{n} indicators bullish", votes
        if bear_count > 0 and bull_count == 0:
            return "sell", f"{bear_count}/{n} indicators bearish", votes
        if bull_count > 0 and bear_count > 0:
            return "hold", "conflicting signals", votes
        return "hold", "no signals", votes

    elif mode == "majority":
        majority = n // 2 + 1
        if bull_count >= majority:
            return "buy", f"majority bullish {bull_count}/{n}", votes
        if bear_count >= majority:
            return "sell", f"majority bearish {bear_count}/{n}", votes
        return "hold", f"no majority: {bull_count}↑ {bear_count}↓", votes

    return "hold", "unknown_mode", votes


def _vote(indicator: str, snapshot: dict, smc_signal: str | None) -> str:
    """Single indicator vote: 'bull' | 'bear' | 'neutral'."""

    if indicator == "ema":
        ema20 = snapshot.get("ema20", 0)
        ema50 = snapshot.get("ema50", 0)
        if ema20 <= 0 or ema50 <= 0:
            return "neutral"
        spread = abs(ema20 - ema50) / max(ema50, 1e-9)
        if spread < 0.001:              # EMAs nearly touching — no clear signal
            return "neutral"
        return "bull" if ema20 > ema50 else "bear"

    elif indicator == "vwap":
        close = snapshot.get("close", 0)
        vwap  = snapshot.get("vwap", 0)
        if close <= 0 or vwap <= 0:
            return "neutral"
        dist = abs(close - vwap) / vwap
        if dist < 0.001:                # too close to call
            return "neutral"
        return "bull" if close > vwap else "bear"

    elif indicator == "rsi":
        rsi = snapshot.get("rsi14", 50)
        if rsi > 55:  return "bull"
        if rsi < 45:  return "bear"
        return "neutral"

    elif indicator == "bb":
        close  = snapshot.get("close", 0)
        bb_hi  = snapshot.get("bb_upper", 0)
        bb_lo  = snapshot.get("bb_lower", 0)
        if close <= 0 or bb_hi <= 0 or bb_lo <= 0:
            return "neutral"
        if close >= bb_hi:  return "bear"   # overbought — mean reversion sell
        if close <= bb_lo:  return "bull"   # oversold — mean reversion buy
        return "neutral"

    elif indicator == "macd":
        hist = snapshot.get("macd_hist", 0)
        if abs(hist) < 0.0001:
            return "neutral"
        return "bull" if hist > 0 else "bear"

    elif indicator == "smc":
        if smc_signal == "buy":  return "bull"
        if smc_signal == "sell": return "bear"
        return "neutral"

    return "neutral"


def get_indicator_explanation(indicator: str, vote: str, snapshot: dict) -> str:
    """Human-readable explanation of what an indicator is doing and why."""
    explanations = {
        "ema": {
            "bull": f"EMA20 ({snapshot.get('ema20',0):.2f}) is ABOVE EMA50 ({snapshot.get('ema50',0):.2f}) → uptrend",
            "bear": f"EMA20 ({snapshot.get('ema20',0):.2f}) is BELOW EMA50 ({snapshot.get('ema50',0):.2f}) → downtrend",
            "neutral": "EMA20 and EMA50 are too close — no clear trend",
        },
        "vwap": {
            "bull": f"Price ({snapshot.get('close',0):.2f}) is ABOVE VWAP ({snapshot.get('vwap',0):.2f}) → institutional buying",
            "bear": f"Price ({snapshot.get('close',0):.2f}) is BELOW VWAP ({snapshot.get('vwap',0):.2f}) → institutional selling",
            "neutral": "Price is at VWAP — no directional bias",
        },
        "rsi": {
            "bull": f"RSI {snapshot.get('rsi14',50):.1f} > 55 → momentum is bullish",
            "bear": f"RSI {snapshot.get('rsi14',50):.1f} < 45 → momentum is bearish",
            "neutral": f"RSI {snapshot.get('rsi14',50):.1f} is in neutral zone (45-55)",
        },
        "bb": {
            "bull": "Price below lower Bollinger Band → oversold, expect bounce",
            "bear": "Price above upper Bollinger Band → overbought, expect pullback",
            "neutral": "Price inside Bollinger Bands — no extreme reading",
        },
        "macd": {
            "bull": f"MACD histogram positive ({snapshot.get('macd_hist',0):.4f}) → bullish momentum building",
            "bear": f"MACD histogram negative ({snapshot.get('macd_hist',0):.4f}) → bearish momentum building",
            "neutral": "MACD histogram near zero — no momentum signal",
        },
        "smc": {
            "bull": "Smart Money Concepts: price at bullish Order Block or FVG → buy",
            "bear": "Smart Money Concepts: price at bearish Order Block or FVG → sell",
            "neutral": "SMC: no active order block or setup at current price",
        },
    }
    return explanations.get(indicator, {}).get(vote, "—")
