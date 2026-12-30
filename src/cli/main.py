"""CLI do copiloto. O smoke test local não depende da API."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from config.logging import setup_logging
from config.settings import get_settings
from integrations.meli.client import MeliClient
from integrations.meli.errors import MeliError
from intelligence.snapshots import build_snapshot
from pricing.calculator import calculate_pricing
from pricing.models import MarketSnapshot, PricingInput
from storage.sqlite import SnapshotStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copiloto de decisão de SKU — Mercado Livre")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("smoke", help="Roda calculadora + leitura da watchlist, sem chamar a API.")

    price = sub.add_parser("price", help="Calcula preço mínimo, sugerido e veredito.")
    price.add_argument("--sku", required=True)
    price.add_argument("--custo", required=True, type=Decimal)
    price.add_argument("--imposto", type=Decimal, default=None)
    price.add_argument("--comissao", type=Decimal, default=None)
    price.add_argument("--frete", required=True, type=Decimal)
    price.add_argument("--taxa-fixa", dest="taxa_fixa", type=Decimal, default=None)
    price.add_argument("--custo-extra", dest="custo_extra", type=Decimal, default=Decimal("0"))
    price.add_argument("--margem-alvo", dest="margem_alvo", type=Decimal, default=None)
    price.add_argument("--mediana-mercado", dest="mediana_mercado", type=Decimal, default=None)

    search = sub.add_parser("search", help="Busca anúncios na API oficial. Exige token válido.")
    search.add_argument("--q", required=True)
    search.add_argument("--limit", type=int, default=None)
    search.add_argument("--salvar", action="store_true", help="Grava snapshot no SQLite local.")

    args = parser.parse_args(argv)
    settings = get_settings()
    setup_logging(settings)

    if args.command == "smoke":
        return run_smoke(settings)
    if args.command == "price":
        return run_price(settings, args)
    if args.command == "search":
        return run_search(settings, args)
    return 1


def run_smoke(settings) -> int:
    watchlist = json.loads(Path(settings.watchlist_path).read_text(encoding="utf-8"))
    items = watchlist.get("items", [])
    if len(items) != 10:
        print(f"Watchlist inesperada: {len(items)} item(ns).")
        return 1

    sample = items[0]
    result = calculate_pricing(
        PricingInput(
            sku_name=sample["query"],
            supplier_cost=Decimal("42.00"),
            tax_pct=Decimal(str(settings.default_tax_pct)),
            commission_pct=Decimal(str(settings.default_commission_pct)),
            shipping_cost=Decimal("18.90"),
            fixed_fee=Decimal(str(settings.default_fixed_fee)),
            target_margin_pct=Decimal(str(settings.default_target_margin_pct)),
            min_margin_pct=Decimal(str(settings.default_min_margin_pct)),
            market=MarketSnapshot(
                min_price=Decimal("89.90"),
                median_price=Decimal("119.90"),
                max_price=Decimal("159.90"),
                sample_size=12,
            ),
        )
    )

    store = SnapshotStore(settings.database_path)
    print("Smoke test local")
    print(f"- watchlist: {len(items)} itens em {settings.watchlist_path}")
    print(f"- sqlite: {store.db_path}")
    print(f"- sku exemplo: {result.sku_name}")
    print(f"- preço mínimo: R$ {result.min_price}")
    print(f"- preço sugerido: R$ {result.suggested_price}")
    print(f"- veredito: {result.verdict}")
    print("- API: não chamada neste smoke. Use `meli-copilot search --q \"...\"` depois de conferir a doc.")
    return 0


def run_price(settings, args: argparse.Namespace) -> int:
    market = None
    if args.mediana_mercado is not None:
        market = MarketSnapshot(median_price=args.mediana_mercado, sample_size=1)
    result = calculate_pricing(
        PricingInput(
            sku_name=args.sku,
            supplier_cost=args.custo,
            tax_pct=args.imposto if args.imposto is not None else Decimal(str(settings.default_tax_pct)),
            commission_pct=args.comissao if args.comissao is not None else Decimal(str(settings.default_commission_pct)),
            shipping_cost=args.frete,
            extra_cost=args.custo_extra,
            fixed_fee=args.taxa_fixa if args.taxa_fixa is not None else Decimal(str(settings.default_fixed_fee)),
            target_margin_pct=(
                args.margem_alvo
                if args.margem_alvo is not None
                else Decimal(str(settings.default_target_margin_pct))
            ),
            min_margin_pct=Decimal(str(settings.default_min_margin_pct)),
            market=market,
        )
    )
    print(result.model_dump_json(indent=2, ensure_ascii=False))
    return 0


def run_search(settings, args: argparse.Namespace) -> int:
    try:
        with MeliClient(settings) as client:
            listings = client.search_listings(args.q, limit=args.limit)
    except MeliError as exc:
        print(f"Falha na API: {exc}")
        return 1

    snapshot = build_snapshot(args.q, listings)
    if args.salvar:
        snapshot_id = SnapshotStore(settings.database_path).save_snapshot(snapshot)
        snapshot["snapshot_id"] = snapshot_id
    printable = {k: v for k, v in snapshot.items() if k != "listings"}
    printable["listings_preview"] = [
        {"id": item.item_id, "title": item.title, "price": str(item.price)}
        for item in listings[:5]
    ]
    print(json.dumps(printable, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
