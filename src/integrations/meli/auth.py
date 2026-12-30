"""
Gestão de token OAuth do Mercado Livre.

Pontos para conferir na documentação oficial antes de usar em produção:
- https://developers.mercadolivre.com.br/pt_br/autenticacao-e-autorizacao
- access_token costuma expirar em 6 horas (expires_in=21600)
- refresh_token é de uso único: cada renovação devolve um refresh novo
- se o app tiver PKCE habilitado, code_challenge/code_verifier passam a ser obrigatórios
- o usuário que autoriza precisa ser administrador da conta
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from config.logging import log_event
from config.settings import Settings
from integrations.meli.errors import MeliAuthError

logger = logging.getLogger(__name__)

# Folga para renovar antes do vencimento real.
EXPIRY_SKEW_SECONDS = 120


@dataclass
class TokenBundle:
    access_token: str
    refresh_token: str
    expires_at: float
    token_type: str = "bearer"
    user_id: int | None = None

    @property
    def is_expired(self) -> bool:
        return time.time() >= (self.expires_at - EXPIRY_SKEW_SECONDS)


class TokenStore:
    """Persiste tokens em arquivo local, fora do git."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> TokenBundle | None:
        if not self.path.exists():
            return None
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        return TokenBundle(
            access_token=raw["access_token"],
            refresh_token=raw.get("refresh_token", ""),
            expires_at=float(raw["expires_at"]),
            token_type=raw.get("token_type", "bearer"),
            user_id=raw.get("user_id"),
        )

    def save(self, bundle: TokenBundle) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(asdict(bundle), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.path.chmod(0o600)


class MeliAuth:
    def __init__(self, settings: Settings, http: httpx.Client | None = None) -> None:
        self.settings = settings
        self.store = TokenStore(settings.meli_token_store_path)
        self._http = http
        self._owns_http = http is None

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=self.settings.meli_http_timeout_seconds)
        return self._http

    def close(self) -> None:
        if self._owns_http and self._http is not None:
            self._http.close()
            self._http = None

    def authorization_url(self, state: str, code_challenge: str | None = None) -> str:
        """
        URL para o sócio autorizar o app no navegador.

        CONFERIR NA DOC: se PKCE estiver ligado no app, envie code_challenge
        e guarde o code_verifier para a troca do code.
        """
        params: dict[str, str] = {
            "response_type": "code",
            "client_id": self.settings.meli_client_id,
            "redirect_uri": self.settings.meli_redirect_uri,
            "state": state,
        }
        if code_challenge:
            params["code_challenge"] = code_challenge
            params["code_challenge_method"] = "S256"
        return f"{self.settings.meli_auth_base_url}/authorization?{urlencode(params)}"

    def current_bundle(self) -> TokenBundle | None:
        stored = self.store.load()
        if stored:
            return stored
        if self.settings.meli_access_token:
            # Sem expires_at no .env, tratamos como potencialmente vencido
            # e deixamos o refresh decidir na primeira chamada autenticada.
            return TokenBundle(
                access_token=self.settings.meli_access_token,
                refresh_token=self.settings.meli_refresh_token,
                expires_at=0,
            )
        return None

    def get_valid_access_token(self) -> str:
        bundle = self.current_bundle()
        if bundle is None:
            raise MeliAuthError(
                "Nenhum token encontrado. Autorize o app e preencha MELI_ACCESS_TOKEN/"
                "MELI_REFRESH_TOKEN no .env, ou rode o fluxo OAuth."
            )
        if bundle.access_token and not bundle.is_expired:
            return bundle.access_token
        if not bundle.refresh_token:
            raise MeliAuthError("Access token vencido e não há refresh token para renovar.")
        refreshed = self.refresh(bundle.refresh_token)
        return refreshed.access_token

    def exchange_code(self, code: str, code_verifier: str | None = None) -> TokenBundle:
        """Troca o authorization_code por tokens. CONFERIR PKCE na doc."""
        payload = {
            "grant_type": "authorization_code",
            "client_id": self.settings.meli_client_id,
            "client_secret": self.settings.meli_client_secret,
            "code": code,
            "redirect_uri": self.settings.meli_redirect_uri,
        }
        if code_verifier:
            payload["code_verifier"] = code_verifier
        return self._token_request(payload)

    def refresh(self, refresh_token: str) -> TokenBundle:
        payload = {
            "grant_type": "refresh_token",
            "client_id": self.settings.meli_client_id,
            "client_secret": self.settings.meli_client_secret,
            "refresh_token": refresh_token,
        }
        return self._token_request(payload)

    def _token_request(self, payload: dict[str, str]) -> TokenBundle:
        if not self.settings.meli_client_id or not self.settings.meli_client_secret:
            raise MeliAuthError("MELI_CLIENT_ID e MELI_CLIENT_SECRET precisam estar no .env.")

        url = f"{self.settings.meli_api_base_url.rstrip('/')}/oauth/token"
        response = self._client().post(
            url,
            data=payload,
            headers={
                "accept": "application/json",
                "content-type": "application/x-www-form-urlencoded",
            },
        )
        data = _safe_json(response)
        if response.status_code >= 400:
            raise MeliAuthError(
                f"Falha ao obter token ({response.status_code}): {data.get('error', data)}"
            )

        bundle = TokenBundle(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", payload.get("refresh_token", "")),
            expires_at=time.time() + int(data.get("expires_in", 21600)),
            token_type=data.get("token_type", "bearer"),
            user_id=data.get("user_id"),
        )
        # O refresh antigo deixa de valer. Sempre persistir o par novo.
        self.store.save(bundle)
        log_event(
            logger,
            "token_renovado",
            user_id=bundle.user_id,
            expires_in=data.get("expires_in"),
        )
        return bundle


def _safe_json(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {"error": response.text[:300]}
    return data if isinstance(data, dict) else {"error": data}
