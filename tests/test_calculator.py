from decimal import Decimal

import pytest
from pydantic import ValidationError

from pricing.calculator import calculate_pricing, margin_at_price, price_for_margin
from pricing.models import MarketSnapshot, PricingInput, Verdict


def _base(**overrides):
    data = {
        "sku_name": "Garrafa térmica inox 1L",
        "supplier_cost": Decimal("30"),
        "tax_pct": Decimal("8"),
        "commission_pct": Decimal("12"),
        "shipping_cost": Decimal("10"),
        "fixed_fee": Decimal("0"),
        "target_margin_pct": Decimal("20"),
        "min_margin_pct": Decimal("8"),
    }
    data.update(overrides)
    return PricingInput(**data)


def test_preco_minimo_e_ponto_de_equilibrio():
    payload = _base()
    min_price = price_for_margin(payload.fixed_costs, payload.variable_rate, Decimal("0"))
    margin = margin_at_price(min_price, payload.fixed_costs, payload.variable_rate)
    assert abs(margin) < Decimal("0.05")


def test_preco_sugerido_atinge_margem_alvo():
    result = calculate_pricing(_base())
    assert result.suggested_price > result.min_price
    assert abs(result.estimated_margin_at_suggested_pct - Decimal("20")) < Decimal("0.2")


def test_sem_mercado_pede_teste():
    result = calculate_pricing(_base())
    assert result.verdict == Verdict.TEST
    assert any("concorrentes" in item.lower() or "Competitividade" in item for item in result.alerts + result.guidance)


def test_veredito_comprar_quando_mediana_cobre_alvo():
    result = calculate_pricing(
        _base(
            market=MarketSnapshot(
                min_price=Decimal("70"),
                median_price=Decimal("90"),
                max_price=Decimal("110"),
                sample_size=15,
            )
        )
    )
    assert result.verdict == Verdict.BUY
    assert result.estimated_margin_at_market_median_pct is not None
    assert result.estimated_margin_at_market_median_pct >= Decimal("20")


def test_veredito_descartar_quando_equilibrio_passa_da_mediana():
    result = calculate_pricing(
        _base(
            supplier_cost=Decimal("80"),
            shipping_cost=Decimal("25"),
            market=MarketSnapshot(median_price=Decimal("70"), sample_size=10),
        )
    )
    assert result.verdict == Verdict.DISCARD


def test_veredito_testar_quando_sugerido_fica_acima_da_mediana():
    # Mediana cobre o mínimo, mas o preço da margem alvo ainda fica acima dela.
    result = calculate_pricing(
        _base(
            market=MarketSnapshot(median_price=Decimal("62"), sample_size=8),
        )
    )
    assert result.verdict == Verdict.TEST
    assert result.suggested_price > Decimal("62")


def test_rejeita_taxas_impossiveis():
    with pytest.raises(ValidationError):
        _base(tax_pct=Decimal("60"), commission_pct=Decimal("40"))
