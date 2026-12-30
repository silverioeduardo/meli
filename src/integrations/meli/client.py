"""
Cliente HTTP do Mercado Livre.

A camada isola autenticação, retry e erros. Os caminhos abaixo são o ponto de
partida do MVP e devem ser conferidos na documentação oficial antes das
primeiras chamadas reais:

- POST /oauth/token
- GET  /users/me
- GET  /sites/{site_id}/search?q=...
- GET  /items/{item_id}
- GET  /items/bulk?ids=...          (substitui /items?ids=)
- GET  /sites/{site_id}/listing_prices

A busca pública por palavra-chave já exigiu token em alguns períodos e pode
devolver 403. Trate isso como premissa a validar, não como contrato fechado.
"""

from __future__ import annotations

import logging
import random
import time
from typing import Any, Self

import httpx

from config.logging import log_event
from config.settings import Settings
from integrations.meli.auth import MeliAuth
from integrations.meli.enrichment import CompositeEnricher, ListingEnricher, NoOpEnricher
from integrations.meli.errors import MeliAuthError, MeliHttpError, MeliRateLimitError
from integrations.meli.parser import NormalizedListing, parse_listing, parse_search_results

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class MeliClient:
    def __init__(
        self,
        settings: Settings,
        http: httpx.Client | None = None,
        enricher: ListingEnricher | None = None,
        auth: MeliAuth | None = None,
    ) -> None:
        self.settings = settings
        self._http = http or httpx.Client(timeout=settings.meli_http_timeout_seconds)
        self._owns_http = http is None
        self.auth = auth or MeliAuth(settings, http=self._http)
        self.enricher = CompositeEnricher([enricher or NoOpEnricher()])

    def close(self) -> None:
        self.auth.close()
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def get_me(self) -> dict[str, Any]:
        return self._request("GET", "/users/me", auth_required=True)

    def search_listings(
        self,
        query: str,
        *,
        limit: int | None = None,
        offset: int = 0,
        extra_params: dict[str, Any] | None = None,
    ) -> list[NormalizedListing]:
        """
        Busca anúncios ativos por texto.

        CONFERIR NA DOC:
        - se /sites/{site_id}/search?q= continua disponível para o seu app
        - limite máximo de `limit` e regras de offset vs scroll_id
        - se o endpoint exige Authorization Bearer
        """
        params: dict[str, Any] = {
            "q": query,
            "limit": limit or self.settings.meli_search_page_size,
            "offset": offset,
        }
        if extra_params:
            params.update(extra_params)
        payload = self._request(
            "GET",
            f"/sites/{self.settings.meli_site_id}/search",
            params=params,
            auth_required=True,
        )
        listings = parse_search_results(payload if isinstance(payload, dict) else {})
        return [self.enricher.enrich(item) for item in listings]

    def get_item(self, item_id: str) -> NormalizedListing:
        payload = self._request("GET", f"/items/{item_id}", auth_required=True)
        if not isinstance(payload, dict):
            raise MeliHttpError(500, "Resposta inesperada ao buscar item.")
        return self.enricher.enrich(parse_listing(payload, source="item"))

    def get_items_bulk(self, item_ids: list[str]) -> list[NormalizedListing]:
        """
        Consulta vários itens de uma vez.

        CONFERIR NA DOC: /items/bulk?ids= substitui /items?ids=.
        No bulk, o campo de status passou a se chamar status_code e atributos
        selecionados usam o prefixo body.
        """
        if not item_ids:
            return []
        payload = self._request(
            "GET",
            "/items/bulk",
            params={"ids": ",".join(item_ids)},
            auth_required=True,
        )
        listings: list[NormalizedListing] = []
        rows = payload if isinstance(payload, list) else []
        for row in rows:
            body = row.get("body") if isinstance(row, dict) else None
            status = row.get("status_code", row.get("code")) if isinstance(row, dict) else None
            if status not in (None, 200) or not isinstance(body, dict):
                continue
            listings.append(self.enricher.enrich(parse_listing(body, source="bulk")))
        return listings

    def get_listing_prices(
        self,
        *,
        price: float,
        category_id: str,
        listing_type_id: str | None = None,
        logistic_type: str | None = None,
        shipping_mode: str | None = None,
    ) -> Any:
        """
        Consulta taxas oficiais de venda.

        CONFERIR NA DOC: em MLB o percentage_fee pode variar por categoria e
        faixa de preço. Envie logistic_type e shipping_mode para o fixed_fee
        ficar mais próximo do cobrado.
        """
        params: dict[str, Any] = {
            "price": price,
            "category_id": category_id,
            "currency_id": "BRL",
            "listing_type_id": listing_type_id or self.settings.default_listing_type_id,
        }
        if logistic_type:
            params["logistic_type"] = logistic_type
        if shipping_mode:
            params["shipping_mode"] = shipping_mode
        return self._request(
            "GET",
            f"/sites/{self.settings.meli_site_id}/listing_prices",
            params=params,
            auth_required=True,
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        auth_required: bool = True,
        retried_auth: bool = False,
    ) -> Any:
        url = f"{self.settings.meli_api_base_url.rstrip('/')}{path}"
        headers = {"accept": "application/json"}
        if auth_required:
            headers["Authorization"] = f"Bearer {self.auth.get_valid_access_token()}"

        last_error: Exception | None = None
        for attempt in range(1, self.settings.meli_max_retries + 1):
            try:
                response = self._http.request(method, url, params=params, headers=headers)
            except httpx.TimeoutException as exc:
                last_error = exc
                self._sleep_backoff(attempt)
                continue
            except httpx.HTTPError as exc:
                last_error = exc
                self._sleep_backoff(attempt)
                continue

            if response.status_code == 401 and auth_required and not retried_auth:
                bundle = self.auth.current_bundle()
                if bundle and bundle.refresh_token:
                    self.auth.refresh(bundle.refresh_token)
                    return self._request(
                        method,
                        path,
                        params=params,
                        auth_required=auth_required,
                        retried_auth=True,
                    )
                raise MeliAuthError("Token inválido ou expirado (HTTP 401).")

            if response.status_code in {401, 403}:
                raise MeliAuthError(
                    f"Acesso negado em {path} (HTTP {response.status_code}). "
                    "Confira token, scopes e se o endpoint exige permissão extra."
                )

            if response.status_code == 429:
                log_event(logger, "rate_limit", path=path, attempt=attempt)
                if attempt >= self.settings.meli_max_retries:
                    raise MeliRateLimitError(f"Rate limit persistente em {path}.")
                self._sleep_backoff(attempt, retry_after=response.headers.get("Retry-After"))
                continue

            if response.status_code in RETRYABLE_STATUS:
                log_event(logger, "http_retry", path=path, status=response.status_code, attempt=attempt)
                if attempt >= self.settings.meli_max_retries:
                    raise MeliHttpError(response.status_code, "Falha temporária após retries.", _body(response))
                self._sleep_backoff(attempt)
                continue

            if response.status_code >= 400:
                raise MeliHttpError(response.status_code, f"Erro em {path}", _body(response))

            return _body(response)

        raise MeliHttpError(0, f"Falha de rede em {path}: {last_error}")

    def _sleep_backoff(self, attempt: int, retry_after: str | None = None) -> None:
        if retry_after:
            try:
                time.sleep(min(float(retry_after), 30))
                return
            except ValueError:
                pass
        delay = min(2 ** (attempt - 1), 16) + random.uniform(0, 0.4)
        time.sleep(delay)


def _body(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return {"raw": response.text[:500]}
