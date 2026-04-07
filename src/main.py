"""Main runtime loop — multi-account edition.

How it works:
- One shared market-data fetch per cycle (all assets, once)
- For EVERY paper account found in state/accounts/, the bot evaluates
  that account's strategy config and submits trades to its own broker
- The UI is just a viewport — all accounts trade in the background
  regardless of which one you are viewing
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import datetime, timezone

import uvicorn

from src.api.server import build_app
from src.config import load_settings
from src.data.market_data import fetch_multi_tf, prewarm_cache
from src.execution.account_manager import get_broker, get_strategy_config, list_accounts
from src.execution.reconciliation import reconcile_state
from src.indicators.indicators import compute_indicators, latest_snapshot
from src.logging.journal import Journal
from src.risk.risk_manager import RiskManager
from src.strategy.entry_score import compute_entry_score
from src.strategy.indicator_strategy import evaluate_indicators
from src.strategy.regime import classify_regime


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--assets", nargs="*", default=None)
    return p.parse_args()


# ── Per-account risk managers (created lazily) ──────────────────────────────
_risk_managers: dict[str, RiskManager] = {}


def _get_risk(account_name: str, settings) -> RiskManager:
    if account_name not in _risk_managers:
        _risk_managers[account_name] = RiskManager(settings)
    return _risk_managers[account_name]


# ── Build trade decision for one asset based on indicator signals ────────────

def _make_decision(asset: str, snap: dict, strategy_cfg: dict) -> dict | None:
    """
    Use the account's configured indicators to build a trade decision.
    Returns a decision dict (action, tp, sl, allocation_usd) or None if hold.
    """
    ind_signal, reason, votes = evaluate_indicators(snap, None, strategy_cfg)
    score, _ = compute_entry_score(snap, classify_regime(snap)[0])
    threshold = strategy_cfg.get("threshold", 70)

    if ind_signal not in ("buy", "sell"):
        return None
    if score < threshold:
        return None

    close = float(snap["close"])
    if ind_signal == "buy":
        tp = round(close * 1.03, 6)
        sl = round(close * 0.985, 6)
    else:
        tp = round(close * 0.97, 6)
        sl = round(close * 1.015, 6)

    return {
        "asset":          asset,
        "action":         ind_signal,
        "allocation_usd": 500.0,   # risk manager will resize this
        "order_type":     "market",
        "limit_price":    None,
        "tp_price":       tp,
        "sl_price":       sl,
        "exit_plan":      f"TP {tp} | SL {sl}",
        "rationale":      f"{reason} | score={score:.0f}",
    }


# ── Single account cycle ─────────────────────────────────────────────────────

async def _run_account_cycle(
    account_name: str,
    settings,
    journal: Journal,
    snapshots: dict[str, dict],   # pre-computed this cycle: {asset: snap}
    latest_prices: dict[str, float],
    state_ref: dict,
) -> None:
    """Execute one trading cycle for a single account."""
    broker       = get_broker(account_name)
    strategy_cfg = get_strategy_config(account_name)
    risk         = _get_risk(account_name, settings)

    is_default = (account_name == "default")

    for asset, snap in snapshots.items():
        decision_dict = _make_decision(asset, snap, strategy_cfg)
        if decision_dict is None:
            if is_default:
                journal.append_jsonl(journal.decisions, {
                    "account": account_name, "asset": asset, "action": "hold",
                    "blocked_reason": "indicator_hold",
                })
            continue

        price = latest_prices.get(asset, 0.0)
        atr   = float(snap.get("atr", 0.0))

        # Build a pydantic-like dict for the risk manager
        from src.agent.schemas import TradeDecision
        try:
            td = TradeDecision(
                asset=decision_dict["asset"],
                action=decision_dict["action"],
                allocation_usd=decision_dict["allocation_usd"],
                order_type=decision_dict["order_type"],
                limit_price=None,
                tp_price=decision_dict["tp_price"],
                sl_price=decision_dict["sl_price"],
                exit_plan=decision_dict["exit_plan"],
                rationale=decision_dict["rationale"],
            )
        except Exception as e:
            print(f"[{account_name}] schema error: {e}")
            continue

        result = risk.enforce(
            td,
            settings.data.allowed_crypto_assets,
            broker.equity(latest_prices),
            reconcile_state(broker, latest_prices)["exposure"],
            len(broker.positions),
            price,
            0.0 if asset in {"BTC", "ETH"} else 10.0,
            max(0.0, -broker.realized_pnl / max(settings.data.starting_balance, 1e-9) * 100),
        )

        if not result.approved:
            if is_default:
                journal.append_jsonl(journal.decisions, {
                    "account": account_name, "asset": asset,
                    "action": "hold", "blocked_reason": result.blocked_reason,
                })
            continue

        fill = broker.submit_order(
            result.decision.model_dump(),
            market_price=price,
            vol_ratio=atr / max(price, 1e-9),
        )

        regime, conf = classify_regime(snap)
        score, components = compute_entry_score(snap, regime)
        log_entry = {
            "account": account_name, "asset": asset,
            "action": result.decision.action,
            "regime": regime, "regime_confidence": conf,
            "entry_score": score, "entry_score_components": components,
            "expected_rr": result.expected_rr,
            "fill": fill,
            "rationale": decision_dict["rationale"],
        }
        journal.append_jsonl(journal.decisions, log_entry)
        if fill.get("status") == "filled":
            print(f"[{account_name}] ✓ {result.decision.action.upper()} {asset} @ {price:.2f} | {decision_dict['rationale'][:60]}")

    # Process open positions (TP/SL/time-stop)
    for asset in list(broker.positions.keys()):
        p = latest_prices.get(asset)
        if p:
            broker.process_candle(asset, high=p * 1.005, low=p * 0.995, close=p)

    # Update shared state_ref only for the default account (used by /state endpoint)
    if is_default:
        rec = reconcile_state(broker, latest_prices)
        state_ref.clear()
        state_ref.update(rec)
        journal.set_metrics(rec)
        journal.append_jsonl(journal.diary, {"ts": datetime.now(tz=timezone.utc).isoformat(), **rec})


# ── Main cycle (shared market data fetch → fan-out to all accounts) ──────────

async def run_all_accounts(settings, journal: Journal, assets: list[str], state_ref: dict) -> None:
    """
    Fetch market data ONCE, then run every active account against it.
    This is the key efficiency: O(1) network calls regardless of how many accounts exist.
    """
    # ── Step 1: fetch market data for all assets (shared across all accounts) ──
    snapshots:      dict[str, dict]  = {}
    latest_prices:  dict[str, float] = {}

    for asset in assets:
        if asset not in settings.data.allowed_crypto_assets:
            continue
        try:
            candles = await fetch_multi_tf(asset)
            ind_5m  = compute_indicators(candles["5m"])
            snap    = latest_snapshot(ind_5m)
            snapshots[asset]     = snap
            latest_prices[asset] = float(snap["close"])
        except Exception as e:
            print(f"[market] Error fetching {asset}: {e}")

    if not snapshots:
        return

    # ── Step 2: fan-out — run every account in parallel ───────────────────
    all_accs = list_accounts()
    if not all_accs:
        all_accs = [{"name": "default"}]

    tasks = [
        _run_account_cycle(
            acc["name"], settings, journal,
            snapshots, latest_prices, state_ref,
        )
        for acc in all_accs
    ]
    await asyncio.gather(*tasks)


def start_api(host: str, port: int, state_ref: dict) -> None:
    app = build_app(state_ref)
    uvicorn.run(app, host=host, port=port, log_level="warning")


async def main() -> None:
    settings = load_settings()
    args     = parse_args()
    assets   = [a.upper() for a in args.assets] if args.assets else settings.data.assets
    if not assets:
        assets = settings.data.allowed_crypto_assets

    journal   = Journal()
    state_ref: dict = {}

    # Start API server in background thread
    t = threading.Thread(target=start_api, args=(settings.data.api_host, settings.data.api_port, state_ref), daemon=True)
    t.start()

    # Pre-warm Binance cache for instant first load
    import time as _time; _time.sleep(0.5)
    prewarm_cache(assets)

    print(f"[bot] Started — trading {len(assets)} assets across all paper accounts every 15s")

    cycle = 0
    while True:
        cycle += 1
        accs = list_accounts()
        print(f"[bot] Cycle {cycle} — {len(accs)} account(s): {[a['name'] for a in accs]}")
        await run_all_accounts(settings, journal, assets, state_ref)
        await asyncio.sleep(15)


if __name__ == "__main__":
    asyncio.run(main())
