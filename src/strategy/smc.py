"""
Smart Money Concepts (SMC) Strategy
====================================
Concepts implemented:
- Market Structure (Bullish/Bearish via Higher Highs/Lows, Lower Lows/Highs)
- Break of Structure (BOS) — confirms trend direction
- Change of Character (CHoCH) — signals trend reversal
- Order Blocks (OB) — last opposing candle before a strong impulse move
- Fair Value Gaps (FVG) — 3-candle imbalances where price traded inefficiently
- Premium / Discount Zones — price relative to the current range midpoint

Entry Logic:
- Bullish BOS detected → structure is BULLISH
  → Wait for price to retrace into a BULLISH ORDER BLOCK or BULLISH FVG
  → BUY when price enters the zone (discount preferred)
- Bearish BOS detected → structure is BEARISH
  → Wait for price to retrace into a BEARISH ORDER BLOCK or BEARISH FVG
  → SELL when price enters the zone (premium preferred)
- CHoCH (Change of Character) → early reversal trade opportunity
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import pandas as pd


# ── Data structures ──────────────────────────────────────────────────────────

@dataclass
class SwingPoint:
    kind:      Literal['high', 'low']
    price:     float
    time:      int
    bar_index: int


@dataclass
class OrderBlock:
    ob_type:   Literal['bullish', 'bearish']
    high:      float
    low:       float
    mid:       float
    time:      int   # unix seconds of the OB candle
    bar_index: int


@dataclass
class FairValueGap:
    fvg_type:  Literal['bullish', 'bearish']
    top:       float
    bottom:    float
    mid:       float
    time:      int   # unix seconds of the middle candle
    bar_index: int
    filled:    bool = False


# ── Swing detection ───────────────────────────────────────────────────────────

def _detect_swings(df: pd.DataFrame, lookback: int = 3) -> tuple[list[SwingPoint], list[SwingPoint]]:
    """Detect swing highs and lows using a simple pivot algorithm."""
    highs: list[SwingPoint] = []
    lows:  list[SwingPoint] = []
    n = len(df)

    for i in range(lookback, n - lookback):
        # Swing high: candle[i].high is the highest in the window
        window_highs = df['high'].iloc[i - lookback: i + lookback + 1]
        if df['high'].iloc[i] == window_highs.max() and (window_highs == df['high'].iloc[i]).sum() == 1:
            highs.append(SwingPoint('high', float(df['high'].iloc[i]), int(df['time'].iloc[i]), i))

        # Swing low: candle[i].low is the lowest in the window
        window_lows = df['low'].iloc[i - lookback: i + lookback + 1]
        if df['low'].iloc[i] == window_lows.min() and (window_lows == df['low'].iloc[i]).sum() == 1:
            lows.append(SwingPoint('low', float(df['low'].iloc[i]), int(df['time'].iloc[i]), i))

    return highs, lows


# ── Market Structure ─────────────────────────────────────────────────────────

def _classify_structure(highs: list[SwingPoint], lows: list[SwingPoint]) -> tuple[str, str | None]:
    """
    Returns (structure, event) where:
      structure: 'bullish' | 'bearish' | 'neutral'
      event:     'bos' | 'choch' | None
    """
    if len(highs) < 2 or len(lows) < 2:
        return 'neutral', None

    # Sort by bar index (recency)
    sh = sorted(highs, key=lambda x: x.bar_index)
    sl = sorted(lows,  key=lambda x: x.bar_index)

    # Take last 4 of each
    recent_highs = sh[-4:]
    recent_lows  = sl[-4:]

    # Higher Highs + Higher Lows = bullish
    hh = len(recent_highs) >= 2 and recent_highs[-1].price > recent_highs[-2].price
    hl = len(recent_lows)  >= 2 and recent_lows[-1].price  > recent_lows[-2].price
    ll = len(recent_lows)  >= 2 and recent_lows[-1].price  < recent_lows[-2].price
    lh = len(recent_highs) >= 2 and recent_highs[-1].price < recent_highs[-2].price

    if hh and hl:
        return 'bullish', 'bos'
    if ll and lh:
        return 'bearish', 'bos'
    # CHoCH: first break in opposite direction
    if hh and ll:
        return 'bullish', 'choch'
    if ll and hh:
        return 'bearish', 'choch'

    return 'neutral', None


# ── Order Blocks ─────────────────────────────────────────────────────────────

def _detect_order_blocks(df: pd.DataFrame, atr: float, lookforward: int = 6) -> list[OrderBlock]:
    """
    Order Block = last opposing candle before a strong impulse move.
    - Bullish OB: bearish candle before price rallies >= 1.5 * ATR
    - Bearish OB: bullish candle before price sells off >= 1.5 * ATR
    """
    obs: list[OrderBlock] = []
    n = len(df)
    min_move = atr * 1.5

    for i in range(1, n - lookforward):
        c = df.iloc[i]

        # Potential bullish OB (bearish candle)
        if c['close'] < c['open']:
            future_max = df['high'].iloc[i + 1: i + lookforward + 1].max()
            if future_max - c['high'] >= min_move:
                obs.append(OrderBlock(
                    ob_type='bullish',
                    high=float(c['high']), low=float(c['low']),
                    mid=float((c['high'] + c['low']) / 2),
                    time=int(df['time'].iloc[i]), bar_index=i,
                ))

        # Potential bearish OB (bullish candle)
        elif c['close'] > c['open']:
            future_min = df['low'].iloc[i + 1: i + lookforward + 1].min()
            if c['low'] - future_min >= min_move:
                obs.append(OrderBlock(
                    ob_type='bearish',
                    high=float(c['high']), low=float(c['low']),
                    mid=float((c['high'] + c['low']) / 2),
                    time=int(df['time'].iloc[i]), bar_index=i,
                ))

    return obs[-12:]  # Return most recent 12


# ── Fair Value Gaps ──────────────────────────────────────────────────────────

def _detect_fvg(df: pd.DataFrame, min_gap_pct: float = 0.0003) -> list[FairValueGap]:
    """
    3-candle pattern:
    - Bullish FVG: df[i-1].high < df[i+1].low  (upside gap — price never traded between)
    - Bearish FVG: df[i-1].low  > df[i+1].high (downside gap — price never traded between)
    """
    fvgs: list[FairValueGap] = []
    n = len(df)

    for i in range(1, n - 1):
        prev = df.iloc[i - 1]
        curr = df.iloc[i]
        nxt  = df.iloc[i + 1]

        close_price = max(float(curr['close']), 1e-9)

        # Bullish FVG
        if prev['high'] < nxt['low']:
            gap_pct = (nxt['low'] - prev['high']) / close_price
            if gap_pct >= min_gap_pct:
                fvgs.append(FairValueGap(
                    fvg_type='bullish',
                    top=float(nxt['low']), bottom=float(prev['high']),
                    mid=float((nxt['low'] + prev['high']) / 2),
                    time=int(df['time'].iloc[i]), bar_index=i,
                ))

        # Bearish FVG
        elif prev['low'] > nxt['high']:
            gap_pct = (prev['low'] - nxt['high']) / close_price
            if gap_pct >= min_gap_pct:
                fvgs.append(FairValueGap(
                    fvg_type='bearish',
                    top=float(prev['low']), bottom=float(nxt['high']),
                    mid=float((prev['low'] + nxt['high']) / 2),
                    time=int(df['time'].iloc[i]), bar_index=i,
                ))

    # Mark FVGs as filled if price has traded through them
    current_price = float(df['close'].iloc[-1])
    for fvg in fvgs:
        if fvg.fvg_type == 'bullish' and current_price < fvg.bottom:
            fvg.filled = True
        elif fvg.fvg_type == 'bearish' and current_price > fvg.top:
            fvg.filled = True

    return fvgs[-20:]


# ── Premium / Discount ────────────────────────────────────────────────────────

def _premium_discount(highs: list[SwingPoint], lows: list[SwingPoint], price: float) -> str:
    if not highs or not lows:
        return 'equilibrium'
    rng_high = max(h.price for h in highs[-5:])
    rng_low  = min(l.price for l in lows[-5:])
    mid = (rng_high + rng_low) / 2
    if price > mid * 1.001:
        return 'premium'
    if price < mid * 0.999:
        return 'discount'
    return 'equilibrium'


# ── Zone Hit Check ────────────────────────────────────────────────────────────

def _in_zone(price: float, high: float, low: float, buffer: float = 0.0015) -> bool:
    """Is price within or near a supply/demand zone?"""
    buf = price * buffer
    return (low - buf) <= price <= (high + buf)


# ── Main Analysis ─────────────────────────────────────────────────────────────

def analyze_smc(df: pd.DataFrame) -> dict:
    """
    Full SMC analysis. Returns a dict ready to be serialized and sent to the API.
    `df` must have columns: time (unix seconds), open, high, low, close, volume, atr.
    """
    if len(df) < 30:
        return {
            'signal': 'hold', 'reason': 'insufficient_data',
            'structure': 'neutral', 'bos_choch': None,
            'premium_discount': 'equilibrium',
            'order_blocks': [], 'fair_value_gaps': [],
            'swing_highs': [], 'swing_lows': [],
        }

    atr = float(df['atr'].iloc[-1]) if 'atr' in df.columns and not pd.isna(df['atr'].iloc[-1]) else float((df['high'] - df['low']).rolling(14).mean().iloc[-1])
    current_price = float(df['close'].iloc[-1])
    current_time  = int(df['time'].iloc[-1])

    # Detect swing points
    highs, lows = _detect_swings(df, lookback=3)

    # Market structure + BOS/CHoCH
    structure, event = _classify_structure(highs, lows)

    # Order blocks + FVGs
    obs  = _detect_order_blocks(df, atr)
    fvgs = _detect_fvg(df)

    # Premium/Discount zone
    pd_zone = _premium_discount(highs, lows, current_price)

    # ── Signal logic ──────────────────────────────────
    signal = 'hold'
    reason = 'waiting_for_setup'

    # Recent (last 40 bars) active OBs/FVGs for signal
    recent_cut = max(0, len(df) - 40)
    bullish_obs  = [ob for ob in obs  if ob.ob_type  == 'bullish' and ob.bar_index >= recent_cut]
    bearish_obs  = [ob for ob in obs  if ob.ob_type  == 'bearish' and ob.bar_index >= recent_cut]
    bullish_fvgs = [f  for f  in fvgs if f.fvg_type  == 'bullish' and f.bar_index  >= recent_cut and not f.filled]
    bearish_fvgs = [f  for f  in fvgs if f.fvg_type  == 'bearish' and f.bar_index  >= recent_cut and not f.filled]

    if structure == 'bullish':
        # Buy from discount: OB or FVG
        for ob in reversed(bullish_obs):
            if _in_zone(current_price, ob.high, ob.low):
                signal = 'buy'
                reason = f'price_at_bullish_ob_{ob.high:.2f}-{ob.low:.2f}'
                break
        if signal == 'hold':
            for fvg in reversed(bullish_fvgs):
                if _in_zone(current_price, fvg.top, fvg.bottom):
                    signal = 'buy'
                    reason = f'price_in_bullish_fvg_{fvg.top:.2f}-{fvg.bottom:.2f}'
                    break
        if signal == 'hold' and event == 'choch':
            signal = 'buy'
            reason = 'change_of_character_bullish'

    elif structure == 'bearish':
        # Sell from premium: OB or FVG
        for ob in reversed(bearish_obs):
            if _in_zone(current_price, ob.high, ob.low):
                signal = 'sell'
                reason = f'price_at_bearish_ob_{ob.high:.2f}-{ob.low:.2f}'
                break
        if signal == 'hold':
            for fvg in reversed(bearish_fvgs):
                if _in_zone(current_price, fvg.top, fvg.bottom):
                    signal = 'sell'
                    reason = f'price_in_bearish_fvg_{fvg.top:.2f}-{fvg.bottom:.2f}'
                    break
        if signal == 'hold' and event == 'choch':
            signal = 'sell'
            reason = 'change_of_character_bearish'

    return {
        'signal':           signal,
        'reason':           reason,
        'structure':        structure,
        'bos_choch':        event,
        'premium_discount': pd_zone,
        'order_blocks': [
            {'type': ob.ob_type, 'high': ob.high, 'low': ob.low, 'mid': ob.mid, 'time': ob.time, 'active': True}
            for ob in obs[-10:]
        ],
        'fair_value_gaps': [
            {'type': f.fvg_type, 'top': f.top, 'bottom': f.bottom, 'mid': f.mid, 'time': f.time, 'filled': f.filled}
            for f in fvgs[-15:] if not f.filled
        ],
        'swing_highs': [{'price': h.price, 'time': h.time} for h in highs[-6:]],
        'swing_lows':  [{'price': l.price, 'time': l.time} for l in lows[-6:]],
    }
