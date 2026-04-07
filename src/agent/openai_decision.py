"""Rule-based decision engine (no API key required).

Replaces the OpenAI layer with a fully deterministic strategy:
- trend_up  + score >= threshold  ->  BUY
- trend_down + score >= threshold ->  SELL
- everything else                 ->  HOLD

If an OpenAI key IS provided, it still calls GPT as before.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from pydantic import ValidationError

from src.agent.schemas import LLMDecisionResponse, TradeDecision, hold_fallback
from src.logging.journal import Journal


def _prompt(assets: list[str], contexts: dict[str, dict]) -> str:
    return (
        "Return JSON only with keys reasoning and trade_decisions.\n"
        "Assets must be from allowed list only.\n"
        f"Allowed assets: {assets}\n"
        f"Context: {json.dumps(contexts)}"
    )


def _call_openai(api_key: str, model: str, prompt: str) -> str:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        payload = json.loads(res.read().decode("utf-8"))
    return payload["choices"][0]["message"]["content"]


def _validate_or_raise(raw: str, allowed_assets: list[str]) -> LLMDecisionResponse:
    parsed = json.loads(raw)
    decision = LLMDecisionResponse.model_validate(parsed)
    sanitized: list[TradeDecision] = []
    for t in decision.trade_decisions:
        if t.asset not in allowed_assets:
            sanitized.append(
                TradeDecision(
                    asset=allowed_assets[0],
                    action="hold",
                    allocation_usd=0,
                    order_type="market",
                    limit_price=None,
                    tp_price=None,
                    sl_price=None,
                    exit_plan="blocked-invalid-asset",
                    rationale="invalid_asset_from_llm",
                )
            )
        else:
            sanitized.append(t)
    decision.trade_decisions = sanitized
    return decision


def _rule_based_decisions(
    allowed_assets: list[str],
    contexts: dict[str, dict[str, Any]],
    threshold: float = 70.0,
) -> LLMDecisionResponse:
    """Deterministic rule-based strategy used when no OpenAI key is provided."""
    decisions: list[TradeDecision] = []
    for asset in allowed_assets:
        ctx = contexts.get(asset)
        if not ctx:
            decisions.append(_hold(asset, "no_context"))
            continue

        regime = ctx.get("regime", "range")
        score  = ctx.get("entry_score", 0)
        snap   = ctx.get("snapshot", {})
        close  = snap.get("close", 0)

        if score < threshold:
            decisions.append(_hold(asset, f"score_below_threshold_{score:.0f}"))
            continue

        if regime == "trend_up":
            # Price above VWAP + EMA20 > EMA50 confirmed by entry score
            tp = close * 1.03   # 3% take profit
            sl = close * 0.985  # 1.5% stop loss -> ~2:1 RR
            decisions.append(TradeDecision(
                asset=asset,
                action="buy",
                allocation_usd=500.0,  # placeholder; risk manager overwrites this
                order_type="market",
                limit_price=None,
                tp_price=round(tp, 6),
                sl_price=round(sl, 6),
                exit_plan=f"TP {tp:.4f} | SL {sl:.4f}",
                rationale=f"trend_up regime score={score:.0f} close={close:.4f}",
            ))

        elif regime == "trend_down":
            # Price below VWAP + EMA20 < EMA50
            tp = close * 0.97   # 3% profit (short)
            sl = close * 1.015  # 1.5% stop (short)
            decisions.append(TradeDecision(
                asset=asset,
                action="sell",
                allocation_usd=500.0,
                order_type="market",
                limit_price=None,
                tp_price=round(tp, 6),
                sl_price=round(sl, 6),
                exit_plan=f"TP {tp:.4f} | SL {sl:.4f} (short)",
                rationale=f"trend_down regime score={score:.0f} close={close:.4f}",
            ))

        else:
            decisions.append(_hold(asset, f"regime={regime}_not_trending"))

    return LLMDecisionResponse(
        reasoning="rule_based_no_api_key",
        trade_decisions=decisions,
    )


def _hold(asset: str, reason: str) -> TradeDecision:
    return TradeDecision(
        asset=asset,
        action="hold",
        allocation_usd=0,
        order_type="market",
        limit_price=None,
        tp_price=None,
        sl_price=None,
        exit_plan="No trade.",
        rationale=reason,
    )


def request_decisions(
    api_key: str,
    model_name: str,
    allowed_assets: list[str],
    contexts: dict[str, dict[str, Any]],
    journal: Journal,
) -> LLMDecisionResponse:
    # --- No API key: use fully deterministic rule-based strategy ---
    if not api_key:
        return _rule_based_decisions(allowed_assets, contexts)

    # --- OpenAI key present: call LLM ---
    prompt = _prompt(allowed_assets, contexts)
    journal.append_text(journal.prompts, prompt)
    for attempt in range(2):
        try:
            raw = _call_openai(api_key, model_name, prompt if attempt == 0 else f"JSON only.\n{prompt}")
            journal.append_text(journal.llm_requests, raw)
            return _validate_or_raise(raw, allowed_assets)
        except (json.JSONDecodeError, KeyError, ValidationError, urllib.error.URLError):
            continue
    return hold_fallback(allowed_assets, "llm_invalid_json_fallback_hold")
