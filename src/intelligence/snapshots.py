"""Monta um snapshot simples a partir de anúncios já normalizados."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from statistics import median
from typing import Any

from integrations.meli.parser import NormalizedListing
from intelligence.keywords import extract_title_terms


def _prices(listings: list[NormalizedListing]) -> list[Decimal]:
    return [item.price for item in listings if item.price is not None]


def build_snapshot(query: str, listings: list[NormalizedListing]) -> dict[str, Any]:
    prices = _prices(listings)
    shipping_costs = [
        item.estimated_shipping_cost
        for item in listings
        if item.estimated_shipping_cost is not None
    ]
    snapshot = {
        "captured_at": datetime.now(UTC).isoformat(),
        "query": query,
        "sample_size": len(listings),
        "price_min": min(prices) if prices else None,
        "price_median": Decimal(str(median(prices))) if prices else None,
        "price_max": max(prices) if prices else None,
        "promo_count": sum(1 for item in listings if item.promotional_price is not None),
        "free_shipping_count": sum(1 for item in listings if item.free_shipping),
        "shipping_cost_median": Decimal(str(median(shipping_costs))) if shipping_costs else None,
        "conditions": _count_values(item.condition for item in listings),
        "top_title_terms": extract_title_terms([item.title for item in listings]),
        "listings": [item.model_dump(mode="json") for item in listings],
    }
    return snapshot


def _count_values(values: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        if not value:
            continue
        key = str(value)
        counts[key] = counts.get(key, 0) + 1
    return counts
