from src.execution.paper_broker import PaperBroker
from src.execution.reconciliation import reconcile_state


def test_paper_broker_pnl_accounting(tmp_path):
    b = PaperBroker(10_000, 5, 2, 3, state_file=str(tmp_path / "s.json"))
    b.submit_order(
        {"asset": "BTC", "action": "buy", "allocation_usd": 1000, "order_type": "market", "tp_price": None, "sl_price": None},
        market_price=100,
        vol_ratio=0.01,
    )
    eq1 = b.equity({"BTC": 110})
    assert eq1 > 10_000


def test_tp_sl_trigger_handling(tmp_path):
    b = PaperBroker(10_000, 5, 2, 3, state_file=str(tmp_path / "s2.json"))
    b.submit_order(
        {"asset": "BTC", "action": "buy", "allocation_usd": 1000, "order_type": "market", "tp_price": 110, "sl_price": 90},
        market_price=100,
        vol_ratio=0.01,
    )
    events = b.process_candle("BTC", high=111, low=95, close=100)
    assert events and any(e["reason"] == "tp" for e in events)


def test_limit_partial_fill(tmp_path):
    b = PaperBroker(10_000, 5, 2, 3, state_file=str(tmp_path / "s3.json"))
    out = b.submit_order(
        {
            "asset": "ETH",
            "action": "buy",
            "allocation_usd": 1000,
            "order_type": "limit",
            "limit_price": 100.5,
            "tp_price": None,
            "sl_price": None,
        },
        market_price=100,
        vol_ratio=0.01,
    )
    assert out["status"] == "partial_fill"
    assert 0 < out["fill_pct"] < 1


def test_reconciliation_consistency(tmp_path):
    b = PaperBroker(10_000, 5, 2, 3, state_file=str(tmp_path / "s4.json"))
    state = reconcile_state(b, {})
    assert state["equity"] == state["cash"]
