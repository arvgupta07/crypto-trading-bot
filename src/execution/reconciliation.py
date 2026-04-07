"""State reconciliation helpers."""

from __future__ import annotations


def reconcile_state(broker, latest_prices: dict[str, float]) -> dict:
    unrealized = broker.mark_to_market(latest_prices)
    equity = broker.cash + unrealized
    exposure = sum(p.size * latest_prices.get(a, p.avg_entry) for a, p in broker.positions.items())
    return {
        "cash": broker.cash,
        "equity": equity,
        "realized_pnl": broker.realized_pnl,
        "unrealized_pnl": unrealized,
        "open_positions": len(broker.positions),
        "exposure": exposure,
    }

