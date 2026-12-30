"""Erros explícitos da integração com o Mercado Livre."""


class MeliError(Exception):
    """Erro genérico da API ou da autenticação."""


class MeliAuthError(MeliError):
    """Falha de token, refresh ou permissão."""


class MeliRateLimitError(MeliError):
    """A API devolveu 429 depois das tentativas configuradas."""


class MeliHttpError(MeliError):
    def __init__(self, status_code: int, message: str, payload: object | None = None) -> None:
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code
        self.payload = payload
