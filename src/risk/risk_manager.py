"""Deterministic risk checks and trade normalization."""

from __future__ import annotations

from dataclasses import dataclass

from src.agent.schemas import TradeDecision
from src.config import Settings, is_valid_crypto_asset


@dataclass(slots=True)
class RiskResult:
    approved: bool
    decision: TradeDecision
    blocked_reason: str | None = None
    expected_rr: float = 0.0


class RiskManager:
    def __init__(self, settings: Settings) -> None:
        self.s = settings.data
        self.consecutive_losses = 0
        self.cooldown_cycles = 0

    def _auto_insert_sl(self, d: TradeDecision, price: float) -> TradeDecision:
        if d.sl_price is not None:
            return d
        sl_pct = self.s.mandatory_sl_pct / 100
        sl = price * (1 - sl_pct if d.action == "buy" else 1 + sl_pct)
        d.sl_price = sl
        return d

    def _risk_size_from_stop(self, equity: float, decision: TradeDecision, price: float) -> float:
        risk_budget = equity * self.s.risk_pct_per_trade
        if not decision.sl_price:
            return 0
        stop_distance = abs(price - decision.sl_price)
        if stop_distance <= 0:
            return 0
        units = risk_budget / stop_distance
        notional = units * price
        return max(0.0, notional)

    def enforce(
        self,
        decision: TradeDecision,
        allowed_assets: list[str],
        equity: float,
        current_total_exposure: float,
        concurrent_positions: int,
        price: float,
        alt_exposure_pct: float,
        daily_loss_pct: float,
    ) -> RiskResult:
        if decision.asset not in allowed_assets:
            decision.action = "hold"
            decision.rationale = "asset_not_allowed"
            return RiskResult(False, decision, "asset_not_allowed")
        if not is_valid_crypto_asset(decision.asset):
            decision.action = "hold"
            decision.rationale = "invalid_asset_from_llm"
            return RiskResult(False, decision, "invalid_asset_from_llm")
        if daily_loss_pct >= self.s.daily_loss_circuit_breaker_pct:
            return RiskResult(False, decision, "daily_loss_circuit_breaker")
        if self.cooldown_cycles > 0:
            self.cooldown_cycles -= 1
            return RiskResult(False, decision, "cooldown_active")
        if concurrent_positions >= self.s.max_concurrent_positions:
            return RiskResult(False, decision, "max_concurrent_positions")
        if alt_exposure_pct > self.s.max_alt_exposure_pct:
            return RiskResult(False, decision, "max_alt_exposure_pct")

        decision = self._auto_insert_sl(decision, price)
        risk_notional = self._risk_size_from_stop(equity, decision, price)
        cap_position = equity * self.s.max_position_pct / 100
        cap_total = max(0.0, equity * self.s.max_total_exposure_pct / 100 - current_total_exposure)
        reserve_floor = equity * self.s.min_balance_reserve_pct / 100
        cap_cash = max(0.0, equity - reserve_floor)
        final_notional = min(risk_notional, cap_position, cap_total, cap_cash)
        if final_notional <= 0:
            return RiskResult(False, decision, "risk_caps_blocked")
        decision.allocation_usd = final_notional
        rr = 0.0
        if decision.tp_price and decision.sl_price:
            rr = abs(decision.tp_price - price) / max(abs(price - decision.sl_price), 1e-9)
        return RiskResult(True, decision, None, rr)

    def on_closed_trade(self, realized_r: float) -> None:
        if realized_r < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0
        if self.consecutive_losses >= 3:
            self.cooldown_cycles = 2

