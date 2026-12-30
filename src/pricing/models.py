"""Contratos de entrada e saída da calculadora de margem."""

from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator


class Verdict(StrEnum):
    BUY = "Comprar"
    TEST = "Testar"
    DISCARD = "Descartar"


class MarketSnapshot(BaseModel):
    """Faixa de preço observada nos anúncios concorrentes, quando houver."""

    min_price: Decimal | None = None
    median_price: Decimal | None = None
    max_price: Decimal | None = None
    sample_size: int = 0


class PricingInput(BaseModel):
    sku_name: str
    supplier_cost: Decimal = Field(gt=0)
    tax_pct: Decimal = Field(ge=0, lt=100)
    commission_pct: Decimal = Field(ge=0, lt=100)
    shipping_cost: Decimal = Field(ge=0)
    extra_cost: Decimal = Field(default=Decimal("0"), ge=0)
    fixed_fee: Decimal = Field(default=Decimal("0"), ge=0)
    target_margin_pct: Decimal = Field(gt=0, lt=100)
    min_margin_pct: Decimal = Field(default=Decimal("8"), ge=0, lt=100)
    market: MarketSnapshot | None = None

    @field_validator(
        "supplier_cost",
        "tax_pct",
        "commission_pct",
        "shipping_cost",
        "extra_cost",
        "fixed_fee",
        "target_margin_pct",
        "min_margin_pct",
        mode="before",
    )
    @classmethod
    def _to_decimal(cls, value: object) -> Decimal:
        return Decimal(str(value))

    @model_validator(mode="after")
    def _validate_rates(self) -> "PricingInput":
        variable = self.tax_pct + self.commission_pct
        if variable >= Decimal("100"):
            raise ValueError("Imposto + comissão precisam somar menos de 100%.")
        if self.min_margin_pct > self.target_margin_pct:
            raise ValueError("A margem mínima não pode ser maior que a margem alvo.")
        if variable + self.target_margin_pct >= Decimal("100"):
            raise ValueError(
                "Imposto + comissão + margem alvo precisam somar menos de 100%."
            )
        return self

    @property
    def fixed_costs(self) -> Decimal:
        return self.supplier_cost + self.shipping_cost + self.extra_cost + self.fixed_fee

    @property
    def variable_rate(self) -> Decimal:
        return (self.tax_pct + self.commission_pct) / Decimal("100")


class PricingResult(BaseModel):
    sku_name: str
    fixed_costs: Decimal
    variable_rate_pct: Decimal
    min_price: Decimal
    suggested_price: Decimal
    target_margin_pct: Decimal
    estimated_profit_at_suggested: Decimal
    estimated_margin_at_suggested_pct: Decimal
    estimated_margin_at_market_median_pct: Decimal | None = None
    verdict: Verdict
    alerts: list[str]
    guidance: list[str]
