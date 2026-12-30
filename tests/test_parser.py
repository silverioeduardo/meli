from decimal import Decimal

import pytest

from integrations.meli.parser import parse_listing, parse_search_results
from intelligence.keywords import extract_title_terms

SEARCH_ITEM = {
    "id": "MLB123",
    "title": "Garrafa Térmica Inox 1L com Tampa",
    "price": 89.9,
    "original_price": 119.9,
    "currency_id": "BRL",
    "condition": "new",
    "listing_type_id": "gold_special",
    "permalink": "https://produto.mercadolivre.com.br/MLB123",
    "category_id": "MLB1234",
    "seller": {
        "id": 9988,
        "nickname": "LOJAEXEMPLO",
        "seller_reputation": {"level_id": "5_green"},
    },
    "shipping": {
        "free_shipping": True,
        "mode": "me2",
        "logistic_type": "drop_off",
    },
    "available_quantity": 50,
}


def test_parse_listing_normaliza_campos_principais():
    listing = parse_listing(SEARCH_ITEM)
    assert listing.item_id == "MLB123"
    assert listing.price == Decimal("89.9")
    assert listing.promotional_price == Decimal("89.9")
    assert listing.original_price == Decimal("119.9")
    assert listing.seller_nickname == "LOJAEXEMPLO"
    assert listing.free_shipping is True
    assert listing.seller_reputation_level == "5_green"


def test_parse_listing_aceita_campos_ausentes():
    listing = parse_listing({"id": "MLB999", "title": "Item simples"})
    assert listing.price is None
    assert listing.seller_id is None
    assert listing.free_shipping is None


def test_parse_listing_rejeita_item_sem_titulo():
    with pytest.raises(ValueError):
        parse_listing({"id": "MLB000"})


def test_parse_search_ignora_item_malformado():
    payload = {"results": [SEARCH_ITEM, {"id": "SEM_TITULO"}, "nao-e-objeto"]}
    listings = parse_search_results(payload)
    assert len(listings) == 1
    assert listings[0].item_id == "MLB123"


def test_termos_recorrentes_ignoram_stopwords():
    terms = extract_title_terms(
        [
            "Garrafa térmica inox 1L com tampa",
            "Garrafa térmica 1 litro inox",
            "Garrafa inox térmica para café",
        ]
    )
    labels = [term for term, _count in terms]
    assert "garrafa" in labels
    assert "inox" in labels
    assert "com" not in labels
