"""Paper broker — clean, honest accounting with position guards.

Key fixes vs previous version:
- Position-already-open guard: no double-buying same asset
- Trade frequency limiter: max 1 trade per asset per TRADE_COOLDOWN_BARS bars
- Cash accounting: buy deducts cash, sell credits cash correctly
- process_candle uses real market price (not synthetic ±1%)
- Account reset and multi-account support
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class Position:
    asset: str
    side: str
    size: float
    avg_entry: float
    tp_price: Optional[float]
    sl_price: Optional[float]
    bars_open: int = 0
    partial_taken: bool = False


@dataclass
class TradeRecord:
    asset: str
    side: str
    price: float
    notional: float
    fee: float
    pnl: Optional[float] = None
    exit_reason: Optional[str] = None


class PaperBroker:
    # How many 15-second cycles to wait before re-trading same asset (40 × 15s = 10min cooldown)
    TRADE_COOLDOWN_CYCLES = 40

    def __init__(
        self,
        starting_balance: float = 10_000.0,
        fee_taker_bps: float = 7.0,
        fee_maker_bps: float = 3.0,
        base_slippage_bps: float = 5.0,
        state_file: str = "state/paper_state.json",
        account_name: str = "default",
    ) -> None:
        self.starting_balance  = starting_balance
        self.fee_taker_bps     = fee_taker_bps
        self.fee_maker_bps     = fee_maker_bps
        self.base_slippage_bps = base_slippage_bps
        self.account_name      = account_name
        self.state_file        = Path(state_file)
        self.state_file.parent.mkdir(parents=True, exist_ok=True)

        # Core state
        self.cash:           float                   = starting_balance
        self.realized_pnl:   float                   = 0.0
        self.positions:      dict[str, Position]     = {}
        self.trade_history:  list[dict]              = []
        self._last_trade_cycle: dict[str, int]       = {}  # asset → cycle counter
        self._cycle_count:   int                     = 0

        self.load_state()

    # ── Internal helpers ────────────────────────────────────────────────────

    def _fee(self, notional: float, maker: bool) -> float:
        bps = self.fee_maker_bps if maker else self.fee_taker_bps
        return notional * bps / 10_000

    def _slippage_price(self, market_price: float, notional: float, vol_ratio: float, side: str) -> float:
        """Return effective fill price after slippage (buys pay more, sells get less)."""
        slip_bps  = self.base_slippage_bps * (1 + min(2.0, vol_ratio * 40))
        slip_pct  = slip_bps / 10_000
        direction = 1 if side == "buy" else -1
        return market_price * (1 + direction * slip_pct)

    def _can_trade(self, asset: str) -> bool:
        """True if cooldown period has elapsed since last trade on this asset."""
        last = self._last_trade_cycle.get(asset, -9999)
        return (self._cycle_count - last) >= self.TRADE_COOLDOWN_CYCLES

    # ── Order execution ─────────────────────────────────────────────────────

    def submit_order(self, decision: dict, market_price: float, vol_ratio: float) -> dict:
        """Execute a paper order. Returns fill status dict."""
        self._cycle_count += 1
        action = decision.get("action", "hold")

        if action == "hold":
            return {"status": "skipped", "reason": "hold"}

        asset = decision["asset"]
        side  = "buy" if action == "buy" else "sell"

        # ── GUARD: already have position in this asset ──────────────────
        if asset in self.positions:
            existing = self.positions[asset]
            # Selling when we have a BUY position = close it properly
            if side == "sell" and existing.side == "buy":
                return self._close_position(asset, market_price, vol_ratio, "manual_sell")
            # Buying when we have a SELL position = close it
            if side == "buy" and existing.side == "sell":
                return self._close_position(asset, market_price, vol_ratio, "manual_buy")
            # Same direction: skip (avoid pyramiding)
            return {"status": "skipped", "reason": "position_already_open"}

        # ── GUARD: trade frequency cooldown ────────────────────────────
        if not self._can_trade(asset):
            return {"status": "skipped", "reason": "cooldown"}

        # ── GUARD: sufficient cash ──────────────────────────────────────
        notional = float(decision.get("allocation_usd", 0))
        if notional <= 0:
            return {"status": "skipped", "reason": "zero_allocation"}
        if side == "buy" and notional > self.cash * 0.95:
            notional = self.cash * 0.95  # Use at most 95% of available cash
        if notional < 10:
            return {"status": "skipped", "reason": "insufficient_cash"}

        fill_price = self._slippage_price(market_price, notional, vol_ratio, side)
        qty        = notional / fill_price
        fee        = self._fee(notional, maker=False)

        # ── ACCOUNTING (simple and correct) ────────────────────────────
        if side == "buy":
            self.cash -= notional + fee   # pay for the position + fee
        else:
            # Short — receive the sale proceeds, pay fee
            self.cash += notional - fee

        tp = decision.get("tp_price")
        sl = decision.get("sl_price")
        self.positions[asset] = Position(
            asset=asset, side=side, size=qty,
            avg_entry=fill_price, tp_price=tp, sl_price=sl,
        )
        self._last_trade_cycle[asset] = self._cycle_count

        self.trade_history.append({
            "asset": asset, "side": side, "price": round(fill_price, 4),
            "notional": round(notional, 2), "fee": round(fee, 4), "qty": round(qty, 6),
        })
        self.persist_state()
        return {"status": "filled", "fill_pct": 1.0, "price": round(fill_price, 4), "qty": round(qty, 6)}

    def _close_position(self, asset: str, exit_price: float, vol_ratio: float, reason: str) -> dict:
        """Close an open position and credit PnL to cash."""
        p = self.positions.get(asset)
        if not p:
            return {"status": "skipped", "reason": "no_position"}

        fill_price = self._slippage_price(exit_price, p.size * exit_price, vol_ratio, 
                                          "sell" if p.side == "buy" else "buy")
        sign       = 1 if p.side == "buy" else -1
        pnl        = (fill_price - p.avg_entry) * p.size * sign
        fee        = self._fee(p.size * fill_price, maker=False)

        # Credit/debit cash properly
        if p.side == "buy":
            self.cash += p.size * fill_price - fee   # sell the position
        else:
            self.cash -= p.size * fill_price + fee   # buy back the short

        self.realized_pnl += pnl
        self.trade_history.append({
            "asset": asset, "side": "close", "price": round(fill_price, 4),
            "notional": round(p.size * fill_price, 2), "fee": round(fee, 4),
            "pnl": round(pnl, 2), "exit_reason": reason,
        })
        del self.positions[asset]
        self.persist_state()
        return {"status": "closed", "pnl": round(pnl, 2), "reason": reason}

    # ── Candle processing (real price) ─────────────────────────────────────

    def process_candle(self, asset: str, high: float, low: float, close: float) -> list[dict]:
        """Check TP/SL exits. Uses real market prices only."""
        events: list[dict] = []
        p = self.positions.get(asset)
        if not p:
            return events
        p.bars_open += 1

        # Trailing SL: once price moves 1R in our favour, trail SL to breakeven
        if p.sl_price is not None:
            one_r = abs(p.avg_entry - p.sl_price)
            if p.side == "buy" and one_r > 0 and close - p.avg_entry >= one_r:
                p.sl_price = max(p.sl_price, p.avg_entry)   # breakeven trail
            elif p.side == "sell" and one_r > 0 and p.avg_entry - close >= one_r:
                p.sl_price = min(p.sl_price, p.avg_entry)

        hit_tp = p.tp_price and (
            (p.side == "buy"  and high  >= p.tp_price) or
            (p.side == "sell" and low   <= p.tp_price)
        )
        hit_sl = p.sl_price and (
            (p.side == "buy"  and low   <= p.sl_price) or
            (p.side == "sell" and high  >= p.sl_price)
        )
        time_stop = p.bars_open >= 60  # exit after 15 minutes (60 × 15s cycles)

        if not (hit_tp or hit_sl or time_stop):
            return events

        exit_price = (p.tp_price if hit_tp else p.sl_price if hit_sl else close)
        reason     = "tp" if hit_tp else "sl" if hit_sl else "time_stop"

        ev = self._close_position(asset, exit_price, 0.0, reason)
        events.append({"asset": asset, "exit": round(exit_price, 4), "pnl": ev.get("pnl", 0), "reason": reason})
        return events

    # ── Valuation ─────────────────────────────────────────────────────────

    def mark_to_market(self, prices: dict[str, float]) -> float:
        unrealized = 0.0
        for a, p in self.positions.items():
            price = prices.get(a, p.avg_entry)
            sign  = 1 if p.side == "buy" else -1
            unrealized += (price - p.avg_entry) * p.size * sign
        return unrealized

    def equity(self, prices: dict[str, float]) -> float:
        position_value = 0.0
        for a, p in self.positions.items():
            price = prices.get(a, p.avg_entry)
            if p.side == "buy":
                position_value += p.size * price
            else:
                # Short: value = entry + (entry - price) * size
                position_value += p.size * (2 * p.avg_entry - price)
        return self.cash + position_value

    # ── Persistence ────────────────────────────────────────────────────────

    def persist_state(self) -> None:
        payload = {
            "account_name":    self.account_name,
            "starting_balance": self.starting_balance,
            "cash":            round(self.cash, 4),
            "realized_pnl":    round(self.realized_pnl, 4),
            "positions":       {k: asdict(v) for k, v in self.positions.items()},
            "trade_history":   self.trade_history[-200:],   # cap to last 200 trades
            "cycle_count":     self._cycle_count,
            "last_trade_cycle": self._last_trade_cycle,
        }
        self.state_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load_state(self) -> None:
        if not self.state_file.exists():
            return
        try:
            payload = json.loads(self.state_file.read_text(encoding="utf-8"))
            loaded_cash = payload.get("cash", self.starting_balance)
            # Sanity check: if cash looks corrupted (> 100× starting), reset
            if abs(loaded_cash) > self.starting_balance * 100:
                print(f"[broker] Corrupted cash={loaded_cash:.0f} detected — resetting to {self.starting_balance}")
                return
            self.cash             = loaded_cash
            self.realized_pnl     = payload.get("realized_pnl", 0.0)
            self.trade_history    = payload.get("trade_history", [])
            self._cycle_count     = payload.get("cycle_count", 0)
            self._last_trade_cycle = payload.get("last_trade_cycle", {})
            self.positions        = {
                k: Position(**v) for k, v in payload.get("positions", {}).items()
            }
        except Exception as e:
            print(f"[broker] State load error: {e} — starting fresh")

    def reset(self) -> None:
        """Hard reset to starting balance."""
        self.cash              = self.starting_balance
        self.realized_pnl      = 0.0
        self.positions         = {}
        self.trade_history     = []
        self._cycle_count      = 0
        self._last_trade_cycle = {}
        if self.state_file.exists():
            self.state_file.unlink()
        print(f"[broker] Account '{self.account_name}' reset to ${self.starting_balance:,.0f}")
