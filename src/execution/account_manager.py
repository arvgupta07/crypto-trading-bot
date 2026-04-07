"""Multi-account manager — create, reset, list, delete paper trading accounts.

Each account gets its own:
- PaperBroker instance (separate state file)
- Strategy config (which indicators to use)
- Starting balance
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from src.execution.paper_broker import PaperBroker


ACCOUNTS_DIR = Path("state/accounts")
DEFAULT_STARTING_BALANCE = 10_000.0

_ACCOUNTS: dict[str, PaperBroker] = {}   # name → broker, loaded on demand


def _state_file(name: str) -> Path:
    ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)
    return ACCOUNTS_DIR / f"{name}.json"


def _meta_file(name: str) -> Path:
    ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)
    return ACCOUNTS_DIR / f"{name}.meta.json"


def list_accounts() -> list[dict]:
    ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)
    accounts = []
    for meta in sorted(ACCOUNTS_DIR.glob("*.meta.json")):
        try:
            m = json.loads(meta.read_text())
            # Load live stats from state file
            sf = _state_file(m["name"])
            if sf.exists():
                state = json.loads(sf.read_text())
                m["cash"]         = round(state.get("cash", m["starting_balance"]), 2)
                m["realized_pnl"] = round(state.get("realized_pnl", 0), 2)
                m["positions"]    = len(state.get("positions", {}))
                m["trades"]       = len(state.get("trade_history", []))
            accounts.append(m)
        except Exception:
            pass

    # Always include default even if no file
    names = {a["name"] for a in accounts}
    if "default" not in names:
        accounts.insert(0, _default_meta())

    return accounts


def _default_meta() -> dict:
    return {
        "name":             "default",
        "display_name":     "Default Account",
        "starting_balance": DEFAULT_STARTING_BALANCE,
        "cash":             DEFAULT_STARTING_BALANCE,
        "realized_pnl":     0,
        "positions":        0,
        "trades":           0,
        "strategy_config":  _default_strategy_config(),
        "created_at":       "system",
    }


def _default_strategy_config() -> dict:
    return {
        "name":       "Traditional (EMA + RSI + VWAP)",
        "indicators": ["ema", "rsi", "vwap"],
        "mode":       "all_must_agree",    # "all_must_agree" | "any_agrees"
        "use_smc":    False,
        "threshold":  70,
    }


def get_broker(name: str = "default") -> PaperBroker:
    """Get or create a broker for the given account name."""
    if name not in _ACCOUNTS:
        # Load or create meta
        mf = _meta_file(name)
        if mf.exists():
            meta = json.loads(mf.read_text())
        else:
            meta = _default_meta()
            meta["name"] = name

        balance = meta.get("starting_balance", DEFAULT_STARTING_BALANCE)
        broker = PaperBroker(
            starting_balance=balance,
            state_file=str(_state_file(name)),
            account_name=name,
        )
        _ACCOUNTS[name] = broker

    return _ACCOUNTS[name]


def create_account(name: str, display_name: str, starting_balance: float, strategy_config: Optional[dict] = None) -> dict:
    """Create a new paper trading account."""
    if name in _ACCOUNTS:
        return {"error": f"Account '{name}' already exists"}

    meta = {
        "name":             name,
        "display_name":     display_name,
        "starting_balance": starting_balance,
        "strategy_config":  strategy_config or _default_strategy_config(),
        "created_at":       __import__("datetime").datetime.utcnow().isoformat(),
    }
    _meta_file(name).write_text(json.dumps(meta, indent=2))

    # Eagerly create the broker
    broker = PaperBroker(
        starting_balance=starting_balance,
        state_file=str(_state_file(name)),
        account_name=name,
    )
    _ACCOUNTS[name] = broker
    return meta


def reset_account(name: str) -> dict:
    """Hard reset: wipe trades, positions, cash → starting balance."""
    broker = get_broker(name)
    broker.reset()
    return {"status": "reset", "account": name, "cash": broker.starting_balance}


def delete_account(name: str) -> dict:
    """Delete an account (cannot delete 'default')."""
    if name == "default":
        return {"error": "Cannot delete the default account. Use reset instead."}

    if name in _ACCOUNTS:
        del _ACCOUNTS[name]

    sf = _state_file(name)
    mf = _meta_file(name)
    if sf.exists(): sf.unlink()
    if mf.exists(): mf.unlink()
    return {"status": "deleted", "account": name}


def get_strategy_config(name: str = "default") -> dict:
    """Get the strategy config for an account."""
    mf = _meta_file(name)
    if mf.exists():
        meta = json.loads(mf.read_text())
        return meta.get("strategy_config", _default_strategy_config())
    return _default_strategy_config()


def update_strategy_config(name: str, strategy_config: dict) -> dict:
    """Update the strategy config for an account."""
    mf = _meta_file(name)
    if mf.exists():
        meta = json.loads(mf.read_text())
    else:
        meta = _default_meta()
        meta["name"] = name
    meta["strategy_config"] = strategy_config
    mf.write_text(json.dumps(meta, indent=2))
    return strategy_config
