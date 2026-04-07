"""Configuration loading and validation."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Sequence

from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError, field_validator


NON_CRYPTO_PREFIX_DENYLIST = ("xyz:", "stock:", "fx:", "forex:", "tradfi:")


class SettingsModel(BaseModel):
    openai_api_key: str = Field(default="")
    model_name: str = Field(default="gpt-4.1-mini")
    paper_mode: bool = Field(default=True)
    signal_only_if_no_key: bool = Field(default=True)
    market_scope: str = Field(default="crypto_only")
    allowed_crypto_assets: list[str]
    assets: list[str]
    interval: str = Field(default="5m")
    starting_balance: float = Field(default=10000)
    risk_pct_per_trade: float = Field(default=0.005)
    entry_score_threshold: float = Field(default=70)
    max_position_pct: float = Field(default=10)
    max_total_exposure_pct: float = Field(default=50)
    max_leverage: float = Field(default=5)
    daily_loss_circuit_breaker_pct: float = Field(default=10)
    max_concurrent_positions: int = Field(default=5)
    min_balance_reserve_pct: float = Field(default=20)
    mandatory_sl_pct: float = Field(default=5)
    max_loss_per_position_pct: float = Field(default=20)
    max_alt_exposure_pct: float = Field(default=30)
    fee_taker_bps: float = Field(default=5)
    fee_maker_bps: float = Field(default=2)
    base_slippage_bps: float = Field(default=3)
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=3000)

    @field_validator("market_scope")
    @classmethod
    def _validate_scope(cls, value: str) -> str:
        if value != "crypto_only":
            raise ValueError("MARKET_SCOPE must be crypto_only.")
        return value

    @field_validator("allowed_crypto_assets")
    @classmethod
    def _validate_allowed_assets(cls, assets: list[str]) -> list[str]:
        if not assets:
            raise ValueError("ALLOWED_CRYPTO_ASSETS cannot be empty.")
        for asset in assets:
            if not is_valid_crypto_asset(asset):
                raise ValueError(f"Invalid allowed crypto asset: {asset}")
        return assets


@dataclass(slots=True)
class Settings:
    data: SettingsModel

    @property
    def signal_only_mode(self) -> bool:
        return self.data.signal_only_if_no_key and not self.data.openai_api_key


def parse_assets(raw: str | Sequence[str]) -> list[str]:
    if isinstance(raw, str):
        parts = [x.strip().upper() for x in raw.split(",") if x.strip()]
    else:
        parts = [x.strip().upper() for x in raw if x.strip()]
    return parts


def is_valid_crypto_asset(asset: str) -> bool:
    if ":" in asset:
        return False
    lowered = asset.lower()
    if lowered.startswith(NON_CRYPTO_PREFIX_DENYLIST):
        return False
    return asset.isalpha() and 2 <= len(asset) <= 10


def load_settings() -> Settings:
    load_dotenv()
    payload = {
        "openai_api_key": os.getenv("OPENAI_API_KEY", ""),
        "model_name": os.getenv("MODEL_NAME", "gpt-4.1-mini"),
        "paper_mode": os.getenv("PAPER_MODE", "true").lower() == "true",
        "signal_only_if_no_key": os.getenv("SIGNAL_ONLY_IF_NO_KEY", "true").lower() == "true",
        "market_scope": os.getenv("MARKET_SCOPE", "crypto_only"),
        "allowed_crypto_assets": parse_assets(os.getenv("ALLOWED_CRYPTO_ASSETS", "")),
        "assets": parse_assets(os.getenv("ASSETS", "")),
        "interval": os.getenv("INTERVAL", "5m"),
        "starting_balance": float(os.getenv("STARTING_BALANCE", "10000")),
        "risk_pct_per_trade": float(os.getenv("RISK_PCT_PER_TRADE", "0.005")),
        "entry_score_threshold": float(os.getenv("ENTRY_SCORE_THRESHOLD", "70")),
        "max_position_pct": float(os.getenv("MAX_POSITION_PCT", "10")),
        "max_total_exposure_pct": float(os.getenv("MAX_TOTAL_EXPOSURE_PCT", "50")),
        "max_leverage": float(os.getenv("MAX_LEVERAGE", "5")),
        "daily_loss_circuit_breaker_pct": float(os.getenv("DAILY_LOSS_CIRCUIT_BREAKER_PCT", "10")),
        "max_concurrent_positions": int(os.getenv("MAX_CONCURRENT_POSITIONS", "5")),
        "min_balance_reserve_pct": float(os.getenv("MIN_BALANCE_RESERVE_PCT", "20")),
        "mandatory_sl_pct": float(os.getenv("MANDATORY_SL_PCT", "5")),
        "max_loss_per_position_pct": float(os.getenv("MAX_LOSS_PER_POSITION_PCT", "20")),
        "max_alt_exposure_pct": float(os.getenv("MAX_ALT_EXPOSURE_PCT", "30")),
        "fee_taker_bps": float(os.getenv("FEE_TAKER_BPS", "5")),
        "fee_maker_bps": float(os.getenv("FEE_MAKER_BPS", "2")),
        "base_slippage_bps": float(os.getenv("BASE_SLIPPAGE_BPS", "3")),
        "api_host": os.getenv("API_HOST", "127.0.0.1"),
        "api_port": int(os.getenv("API_PORT", "3000")),
    }
    try:
        return Settings(data=SettingsModel.model_validate(payload))
    except ValidationError as exc:
        raise RuntimeError(f"Configuration error: {exc}") from exc
