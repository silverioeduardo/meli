"""
Ponto de extensão para enriquecimento pontual.

O core usa a API oficial. Qualquer leitura assistida, consulta sob demanda ou
fonte extra entra por esta interface, sem misturar coleta externa com a regra
de preço.
"""

from __future__ import annotations

from typing import Protocol

from integrations.meli.parser import NormalizedListing


class ListingEnricher(Protocol):
    def enrich(self, listing: NormalizedListing) -> NormalizedListing:
        """Devolve o anúncio com campos extras, quando a fonte estiver disponível."""


class NoOpEnricher:
    """Fallback padrão: não altera o anúncio e não faz scraping."""

    def enrich(self, listing: NormalizedListing) -> NormalizedListing:
        return listing


class CompositeEnricher:
    def __init__(self, enrichers: list[ListingEnricher] | None = None) -> None:
        self.enrichers = enrichers or [NoOpEnricher()]

    def enrich(self, listing: NormalizedListing) -> NormalizedListing:
        current = listing
        for enricher in self.enrichers:
            current = enricher.enrich(current)
        return current
