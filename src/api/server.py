"""FastAPI observability + account management server."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Optional

_project_root = Path(__file__).resolve().parents[2]
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.data.market_data import fetch_ohlcv, get_live_tick
from src.execution.account_manager import (
    create_account, delete_account, get_broker, get_strategy_config,
    list_accounts, reset_account, update_strategy_config,
)
from src.indicators.indicators import compute_indicators, latest_snapshot
from src.strategy.entry_score import compute_entry_score
from src.strategy.indicator_strategy import evaluate_indicators, get_indicator_explanation
from src.strategy.regime import classify_regime
from src.strategy.smc import analyze_smc


# ── Request schemas ───────────────────────────────────────────────────────────

class CreateAccountBody(BaseModel):
    name:             str
    display_name:     str = ""
    starting_balance: float = 10_000.0
    strategy_config:  Optional[dict] = None

class StrategyConfigBody(BaseModel):
    indicators: list[str]
    mode:       str = "all_must_agree"
    use_smc:    bool = False
    threshold:  float = 70.0


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ts_to_sec(ts_val) -> int:
    """Convert pandas Timestamp to Unix seconds safely."""
    try:
        return int(ts_val.timestamp())
    except Exception:
        v = int(ts_val)
        return v // 1000 if v > 9_999_999_999 else v


def build_app(state_ref: dict[str, Any], logs_dir: str = "logs") -> FastAPI:
    app = FastAPI(title="crypto-paper-bot")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"], allow_credentials=False,
        allow_methods=["*"], allow_headers=["*"],
    )
    base = Path(logs_dir)

    # ── Core state ────────────────────────────────────────────────────────────

    @app.get("/state")
    def get_state() -> dict[str, Any]:
        return state_ref

    @app.get("/metrics")
    def get_metrics(account: str = "default") -> dict:
        broker = get_broker(account)
        prices = {}   # No live prices here — use cached from market
        return {
            "cash":          round(broker.cash, 2),
            "equity":        round(broker.equity(prices), 2),
            "realized_pnl":  round(broker.realized_pnl, 2),
            "starting_balance": broker.starting_balance,
            "return_pct":    round((broker.cash - broker.starting_balance) / broker.starting_balance * 100, 2),
            "open_positions": len(broker.positions),
            "total_trades":   len(broker.trade_history),
        }

    @app.get("/decisions")
    def get_decisions(limit: int = 200) -> list[dict]:
        fp = base / "decisions.jsonl"
        if not fp.exists():
            return []
        lines = [l for l in fp.read_text(encoding="utf-8").splitlines() if l.strip()]
        return [json.loads(l) for l in lines[-limit:]]

    @app.get("/diary")
    def get_diary() -> list[dict]:
        fp = base / "diary.jsonl"
        if not fp.exists():
            return []
        lines = [l for l in fp.read_text(encoding="utf-8").splitlines() if l.strip()]
        return [json.loads(l) for l in lines[-50:]]

    @app.get("/positions")
    def get_positions(account: str = "default") -> dict:
        broker = get_broker(account)
        return {
            "positions": {k: {
                "asset":     p.asset, "side":      p.side,
                "size":      round(p.size, 6), "avg_entry": round(p.avg_entry, 4),
                "tp_price":  round(p.tp_price, 4) if p.tp_price else None,
                "sl_price":  round(p.sl_price, 4) if p.sl_price else None,
                "bars_open": p.bars_open,
            } for k, p in broker.positions.items()},
            "cash":        round(broker.cash, 2),
            "realized_pnl": round(broker.realized_pnl, 2),
        }

    # ── Account management ────────────────────────────────────────────────────

    @app.get("/accounts")
    def get_accounts() -> list[dict]:
        return list_accounts()

    @app.post("/accounts")
    def new_account(body: CreateAccountBody) -> dict:
        if not body.name.replace("-", "").replace("_", "").isalnum():
            raise HTTPException(400, "Account name must be alphanumeric (hyphens/underscores ok)")
        result = create_account(
            name=body.name,
            display_name=body.display_name or body.name,
            starting_balance=body.starting_balance,
            strategy_config=body.strategy_config,
        )
        if "error" in result:
            raise HTTPException(409, result["error"])
        return result

    @app.post("/accounts/{name}/reset")
    def reset_acc(name: str) -> dict:
        return reset_account(name)

    @app.delete("/accounts/{name}")
    def delete_acc(name: str) -> dict:
        result = delete_account(name)
        if "error" in result:
            raise HTTPException(400, result["error"])
        return result

    @app.get("/accounts/{name}/strategy")
    def get_strategy(name: str) -> dict:
        return get_strategy_config(name)

    @app.put("/accounts/{name}/strategy")
    def set_strategy(name: str, body: StrategyConfigBody) -> dict:
        cfg = {
            "indicators": body.indicators,
            "mode":       body.mode,
            "use_smc":    body.use_smc,
            "threshold":  body.threshold,
        }
        return update_strategy_config(name, cfg)

    # ── Live market data ──────────────────────────────────────────────────────

    @app.get("/tick/{asset}")
    def get_tick(asset: str) -> dict:
        return get_live_tick(asset.upper())

    @app.get("/market/{asset}")
    def get_market(asset: str, account: str = "default") -> dict:
        asset = asset.upper()
        df_raw = fetch_ohlcv(asset, "5m", limit=200)
        df = compute_indicators(df_raw)
        df["time"] = df["timestamp"].apply(_ts_to_sec)

        candles = df[["time", "open", "high", "low", "close", "volume"]].to_dict(orient="records")

        def to_series(col: str) -> list[dict]:
            mask = df[col].notna()
            return [
                {"time": int(df.loc[i, "time"]), "value": round(float(df.loc[i, col]), 6)}
                for i in df.index[mask]
            ]

        snap = latest_snapshot(df)
        regime, confidence = classify_regime(snap)
        score, score_components = compute_entry_score(snap, regime)

        # Get strategy config for this account
        strategy_cfg = get_strategy_config(account)
        ind_signal, ind_reason, ind_votes = evaluate_indicators(snap, None, strategy_cfg)
        tradeable = (
            ind_signal in ("buy", "sell") and
            score >= strategy_cfg.get("threshold", 70)
        )

        # Build per-indicator explanations for the UI
        indicator_details = {
            ind: {
                "vote":        vote,
                "explanation": get_indicator_explanation(ind, vote, snap),
            }
            for ind, vote in ind_votes.items()
        }

        signals = []
        if tradeable:
            close = snap["close"]
            signals.append({
                "time":   int(df["time"].iloc[-1]),
                "action": ind_signal,
                "price":  round(close, 4),
                "tp":     round(close * (1.03 if ind_signal == "buy" else 0.97), 4),
                "sl":     round(close * (0.985 if ind_signal == "buy" else 1.015), 4),
                "reason": f"{ind_reason} · Score {score:.0f}/100",
            })

        return {
            "candles": candles,
            "indicators": {
                "ema20":    to_series("ema20"),
                "ema50":    to_series("ema50"),
                "vwap":     to_series("vwap"),
                "bb_upper": to_series("bb_upper"),
                "bb_lower": to_series("bb_lower"),
                "rsi14":    to_series("rsi14"),
            },
            "snapshot": {
                "regime":             regime,
                "regime_confidence":  round(confidence, 3),
                "entry_score":        round(score, 1),
                "score_components":   score_components,
                "tradeable":          tradeable,
                "indicator_signal":   ind_signal,
                "indicator_reason":   ind_reason,
                "indicator_votes":    ind_votes,
                "indicator_details":  indicator_details,
                "strategy_config":    strategy_cfg,
                "rsi14":              round(snap.get("rsi14", 50), 1),
                "macd_hist":          round(snap.get("macd_hist", 0), 4),
                "adx":                round(snap.get("adx", 0), 1),
                "close":              round(snap.get("close", 0), 4),
                "vwap":               round(snap.get("vwap", 0), 4),
                "ema20":              round(snap.get("ema20", 0), 4),
                "ema50":              round(snap.get("ema50", 0), 4),
                "atr":                round(snap.get("atr", 0), 4),
                "atr_pct":            round(snap.get("atr", 0) / max(snap.get("close", 1), 1e-9) * 100, 3),
                "volume":             round(snap.get("volume", 0), 2),
                "bb_upper":           round(snap.get("bb_upper", 0), 4),
                "bb_lower":           round(snap.get("bb_lower", 0), 4),
            },
            "signals": signals,
        }

    @app.get("/smc/{asset}")
    def get_smc(asset: str) -> dict:
        asset = asset.upper()
        df_raw = fetch_ohlcv(asset, "5m", limit=200)
        df = compute_indicators(df_raw)
        df["time"] = df["timestamp"].apply(_ts_to_sec)
        candles = df[["time", "open", "high", "low", "close", "volume"]].to_dict(orient="records")
        smc = analyze_smc(df)
        current_price = float(df["close"].iloc[-1])
        current_time  = int(df["time"].iloc[-1])
        signals = []
        if smc["signal"] in ("buy", "sell"):
            tp_mult = 1.025 if smc["signal"] == "buy" else 0.975
            sl_mult = 0.988 if smc["signal"] == "buy" else 1.012
            signals.append({
                "time":   current_time,
                "action": smc["signal"],
                "price":  round(current_price, 4),
                "tp":     round(current_price * tp_mult, 4),
                "sl":     round(current_price * sl_mult, 4),
                "reason": smc["reason"].replace("_", " "),
            })
        return {
            "candles":       candles,
            "smc":           smc,
            "signals":       signals,
            "current_price": round(current_price, 4),
            "current_time":  current_time,
        }

    @app.get("/trade_history")
    def get_trade_history(account: str = "default") -> list[dict]:
        broker = get_broker(account)
        return list(reversed(broker.trade_history[-50:]))

    return app
