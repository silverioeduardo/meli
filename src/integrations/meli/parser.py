"""
Normaliza o JSON de anúncio para o modelo interno.

Os nomes de campo abaixo seguem o formato historicamente usado pela API, mas
precisam ser conferidos na resposta real:
- GET /sites/{site_id}/search
- GET /items/{item_id}
- GET /items/bulk?ids=

Campos ausentes não quebram o parser: viram None e seguem o fluxo.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, Field


class NormalizedListing(BaseModel):
    item_id: str
    title: str
    price: Decimal | None = None
    original_price: Decimal | None = None
    promotional_price: Decimal | None = None
    currency_id: str | None = None
    condition: str | None = None
    listing_type_id: str | None = None
    permalink: str | None = None
    category_id: str | None = None
    seller_id: int | None = None
    seller_nickname: str | None = None
    seller_reputation_level: str | None = None
    free_shipping: bool | None = None
    shipping_mode: str | None = None
    logistic_type: str | None = None
    estimated_shipping_cost: Decimal | None = None
    available_quantity: int | None = None
    sold_quantity: int | None = None
    raw_source: str = "api"
    extras: dict[str, Any] = Field(default_factory=dict)


def _as_decimal(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _as_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _nested(data: dict[str, Any], *keys: str) -> Any:
    current: Any = data
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def parse_listing(payload: dict[str, Any], source: str = "api") -> NormalizedListing:
    if not isinstance(payload, dict):
        raise TypeError("O payload do anúncio precisa ser um objeto JSON.")

    item_id = str(payload.get("id") or payload.get("item_id") or "").strip()
    title = str(payload.get("title") or "").strip()
    if not item_id or not title:
        raise ValueError("Anúncio sem id ou title não pode ser normalizado.")

    price = _as_decimal(payload.get("price"))
    original_price = _as_decimal(payload.get("original_price"))
    promotional_price = None
    if original_price is not None and price is not None and price < original_price:
        promotional_price = price

    seller = payload.get("seller") if isinstance(payload.get("seller"), dict) else {}
    shipping = payload.get("shipping") if isinstance(payload.get("shipping"), dict) else {}
    reputation = seller.get("seller_reputation") if isinstance(seller.get("seller_reputation"), dict) else {}

    return NormalizedListing(
        item_id=item_id,
        title=title,
        price=price,
        original_price=original_price,
        promotional_price=promotional_price,
        currency_id=payload.get("currency_id"),
        condition=payload.get("condition"),
        listing_type_id=payload.get("listing_type_id"),
        permalink=payload.get("permalink"),
        category_id=payload.get("category_id"),
        seller_id=_as_int(seller.get("id") or payload.get("seller_id")),
        seller_nickname=seller.get("nickname"),
        seller_reputation_level=reputation.get("level_id") or reputation.get("power_seller_status"),
        free_shipping=shipping.get("free_shipping"),
        shipping_mode=shipping.get("mode"),
        logistic_type=shipping.get("logistic_type"),
        estimated_shipping_cost=_as_decimal(
            shipping.get("cost") or _nested(payload, "shipping", "list_cost")
        ),
        available_quantity=_as_int(payload.get("available_quantity")),
        sold_quantity=_as_int(payload.get("sold_quantity")),
        raw_source=source,
    )


def parse_search_results(payload: dict[str, Any]) -> list[NormalizedListing]:
    results = payload.get("results") if isinstance(payload, dict) else None
    if not results:
        return []

    listings: list[NormalizedListing] = []
    for item in results:
        if not isinstance(item, dict):
            continue
        try:
            listings.append(parse_listing(item, source="search"))
        except ValueError:
            # Um anúncio malformado não deve derrubar a página inteira.
            continue
    return listings
