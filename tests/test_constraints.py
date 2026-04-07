from src.agent.openai_decision import request_decisions
from src.agent.schemas import TradeDecision
from src.config import Settings, SettingsModel, is_valid_crypto_asset
from src.logging.journal import Journal
from src.risk.risk_manager import RiskManager


def _settings() -> Settings:
    m = SettingsModel(
        openai_api_key="",
        model_name="x",
        paper_mode=True,
        signal_only_if_no_key=True,
        market_scope="crypto_only",
        allowed_crypto_assets=["BTC", "ETH", "SOL"],
        assets=["BTC"],
    )
    return Settings(data=m)


def test_whitelist_enforcement_crypto_only():
    s = _settings()
    rm = RiskManager(s)
    d = TradeDecision(
        asset="XRP",
        action="buy",
        allocation_usd=100,
        order_type="market",
        limit_price=None,
        tp_price=110,
        sl_price=95,
        exit_plan="x",
        rationale="x",
    )
    result = rm.enforce(d, s.data.allowed_crypto_assets, 10_000, 0, 0, 100, 0, 0)
    assert not result.approved
    assert result.blocked_reason == "asset_not_allowed"


def test_invalid_symbol_rejection():
    assert not is_valid_crypto_asset("xyz:SPY")
    assert not is_valid_crypto_asset("FX:EURUSD")


def test_malformed_llm_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr("src.agent.openai_decision._call_openai", lambda *args, **kwargs: "not-json")
    j = Journal(str(tmp_path))
    out = request_decisions("key", "model", ["BTC", "ETH"], {"BTC": {}}, j)
    assert all(d.action == "hold" for d in out.trade_decisions)


def test_mandatory_stoploss_auto_insert():
    s = _settings()
    rm = RiskManager(s)
    d = TradeDecision(
        asset="BTC",
        action="buy",
        allocation_usd=100,
        order_type="market",
        limit_price=None,
        tp_price=110,
        sl_price=None,
        exit_plan="x",
        rationale="x",
    )
    r = rm.enforce(d, s.data.allowed_crypto_assets, 10_000, 0, 0, 100, 0, 0)
    assert r.decision.sl_price is not None


def test_risk_caps_and_circuit_breaker():
    s = _settings()
    rm = RiskManager(s)
    d = TradeDecision(
        asset="BTC",
        action="buy",
        allocation_usd=100,
        order_type="market",
        limit_price=None,
        tp_price=120,
        sl_price=90,
        exit_plan="x",
        rationale="x",
    )
    blocked = rm.enforce(d, s.data.allowed_crypto_assets, 10_000, 0, 0, 100, 0, 20)
    assert blocked.blocked_reason == "daily_loss_circuit_breaker"
