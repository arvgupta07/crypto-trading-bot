"""Strict LLM schemas and fallback helpers."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from src.config import is_valid_crypto_asset


class TradeDecision(BaseModel):
    asset: str
    action: Literal["buy", "sell", "hold"]
    allocation_usd: float = Field(ge=0)
    order_type: Literal["market", "limit"]
    limit_price: float | None = None
    tp_price: float | None = None
    sl_price: float | None = None
    exit_plan: str
    rationale: str

    @field_validator("asset")
    @classmethod
    def _valid_asset(cls, value: str) -> str:
        asset = value.upper().strip()
        if not is_valid_crypto_asset(asset):
            raise ValueError("asset must be crypto ticker only.")
        return asset


class LLMDecisionResponse(BaseModel):
    reasoning: str
    trade_decisions: list[TradeDecision]


def hold_fallback(assets: list[str], reason: str = "fallback") -> LLMDecisionResponse:
    return LLMDecisionResponse(
        reasoning=reason,
        trade_decisions=[
            TradeDecision(
                asset=a,
                action="hold",
                allocation_usd=0,
                order_type="market",
                limit_price=None,
                tp_price=None,
                sl_price=None,
                exit_plan="No trade.",
                rationale=reason,
            )
            for a in assets
        ],
    )
