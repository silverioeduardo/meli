"""
Calculadora unificada de margem.

Premissas do MVP (validar com o sócio):
- imposto e comissão incidem sobre o preço de venda;
- frete, custo do fornecedor, custo extra e taxa fixa são valores absolutos;
- margem = lucro líquido / preço de venda;
- preço mínimo = ponto de equilíbrio (lucro zero);
- preço sugerido = preço que atinge a margem alvo.

A API oficial de taxas (`/sites/{site}/listing_prices`) pode substituir a
comissão percentual informada manualmente. Essa troca fica fora deste módulo.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from pricing.models import PricingInput, PricingResult, Verdict

TWOPLACES = Decimal("0.01")
HUNDRED = Decimal("100")


def _money(value: Decimal) -> Decimal:
    return value.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def _pct(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def price_for_margin(fixed_costs: Decimal, variable_rate: Decimal, margin_pct: Decimal) -> Decimal:
    """Resolve o preço de venda para uma margem desejada.

    lucro = preço * (1 - taxa_variavel) - custos_fixos
    margem = lucro / preço
    """
    margin_rate = margin_pct / HUNDRED
    denominator = Decimal("1") - variable_rate - margin_rate
    if denominator <= 0:
        raise ValueError("As taxas e a margem alvo inviabilizam o cálculo do preço.")
    return _money(fixed_costs / denominator)


def margin_at_price(price: Decimal, fixed_costs: Decimal, variable_rate: Decimal) -> Decimal:
    if price <= 0:
        raise ValueError("O preço precisa ser maior que zero.")
    profit = price * (Decimal("1") - variable_rate) - fixed_costs
    return (profit / price) * HUNDRED


def profit_at_price(price: Decimal, fixed_costs: Decimal, variable_rate: Decimal) -> Decimal:
    return _money(price * (Decimal("1") - variable_rate) - fixed_costs)


def _decide_verdict(
    payload: PricingInput,
    min_price: Decimal,
    suggested_price: Decimal,
) -> tuple[Verdict, list[str], list[str], Decimal | None]:
    alerts: list[str] = []
    guidance: list[str] = []
    market = payload.market
    median_margin: Decimal | None = None

    if market is None or market.median_price is None:
        guidance.append(
            "Sem faixa de concorrentes: use o preço sugerido só como ponto de partida e colete um snapshot."
        )
        alerts.append("Competitividade ainda não medida.")
        return Verdict.TEST, alerts, guidance, None

    median_price = market.median_price
    median_margin = _pct(margin_at_price(median_price, payload.fixed_costs, payload.variable_rate))
    guidance.append(
        f"Mediana dos concorrentes: R$ {_money(median_price)} "
        f"(amostra de {market.sample_size} anúncio(s))."
    )
    if market.min_price is not None and market.max_price is not None:
        guidance.append(
            f"Faixa observada: R$ {_money(market.min_price)} a R$ {_money(market.max_price)}."
        )

    if min_price > median_price:
        alerts.append("O preço de equilíbrio já fica acima da mediana do mercado.")
        guidance.append("Reveja custo do fornecedor, frete ou descarte o SKU neste momento.")
        return Verdict.DISCARD, alerts, guidance, median_margin

    if median_margin < payload.min_margin_pct:
        alerts.append("Na mediana do mercado a margem fica abaixo do mínimo aceitável.")
        return Verdict.DISCARD, alerts, guidance, median_margin

    if suggested_price <= median_price and median_margin >= payload.target_margin_pct:
        guidance.append("Há espaço para vender perto da mediana e ainda atingir a margem alvo.")
        return Verdict.BUY, alerts, guidance, median_margin

    if suggested_price > median_price:
        alerts.append("O preço sugerido para a margem alvo fica acima da mediana dos concorrentes.")
        guidance.append("Dá para testar um lote pequeno se o anúncio se diferenciar em kit, prazo ou reputação.")
        return Verdict.TEST, alerts, guidance, median_margin

    alerts.append("A margem na mediana cobre o mínimo, mas ainda não chega no alvo.")
    guidance.append("Vale testar com estoque baixo e acompanhar conversão e reclamações.")
    return Verdict.TEST, alerts, guidance, median_margin


def calculate_pricing(payload: PricingInput) -> PricingResult:
    min_price = price_for_margin(payload.fixed_costs, payload.variable_rate, Decimal("0"))
    suggested_price = price_for_margin(
        payload.fixed_costs,
        payload.variable_rate,
        payload.target_margin_pct,
    )
    profit = profit_at_price(suggested_price, payload.fixed_costs, payload.variable_rate)
    margin = _pct(margin_at_price(suggested_price, payload.fixed_costs, payload.variable_rate))
    verdict, alerts, guidance, median_margin = _decide_verdict(
        payload, min_price, suggested_price
    )

    tight_band = payload.target_margin_pct - payload.min_margin_pct
    if median_margin is not None and Decimal("0") < (payload.target_margin_pct - median_margin) <= tight_band:
        alerts.append("Margem apertada: qualquer aumento de frete ou comissão muda o veredito.")

    return PricingResult(
        sku_name=payload.sku_name,
        fixed_costs=_money(payload.fixed_costs),
        variable_rate_pct=_pct(payload.tax_pct + payload.commission_pct),
        min_price=min_price,
        suggested_price=suggested_price,
        target_margin_pct=payload.target_margin_pct,
        estimated_profit_at_suggested=profit,
        estimated_margin_at_suggested_pct=margin,
        estimated_margin_at_market_median_pct=median_margin,
        verdict=verdict,
        alerts=alerts,
        guidance=guidance,
    )
