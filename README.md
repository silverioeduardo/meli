# Copiloto de SKU — Mercado Livre

MVP em Python para apoiar decisão de compra e precificação. O foco é substituir a planilha de margem e organizar snapshots simples de anúncios, usando a API oficial como fonte principal.

## Árvore

```text
.
├── .env.example
├── .gitignore
├── pyproject.toml
├── data/
│   ├── seed/watchlist_example.json
│   └── local/                  # tokens, sqlite e artefatos (gitignored)
├── src/
│   ├── config/                 # settings e logging
│   ├── integrations/meli/      # cliente oficial, parser e gancho de enriquecimento
│   ├── pricing/                # calculadora de margem (regra de negócio)
│   ├── intelligence/           # snapshot e termos de título
│   ├── storage/                # SQLite local
│   └── cli/                    # comandos de smoke, preço e busca
└── tests/
```

## Premissas desta primeira versão

- Site `MLB` e moeda `BRL`.
- Imposto, comissão e taxa fixa entram como parâmetros. Os valores do `.env.example` são só ponto de partida para o sócio validar.
- Margem = lucro líquido / preço de venda.
- Sem scraping no core. Enriquecimento extra entra pela interface `ListingEnricher`.
- Endpoints e campos da API estão marcados no código como pontos a conferir na documentação oficial.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

## Smoke test local

Não chama a API. Valida watchlist, calculadora e SQLite:

```bash
meli-copilot smoke
```

Testes:

```bash
pytest
```

## Checklist curto da doc oficial

Antes de qualquer chamada real, conferir em [developers.mercadolivre.com.br](https://developers.mercadolivre.com.br/pt_br/autenticacao-e-autorizacao):

1. Fluxo OAuth do app: se PKCE está ligado, `redirect_uri` exato e scopes de leitura.
2. Troca e refresh de token: `expires_in`, refresh de uso único e persistência do refresh novo.
3. Se `/sites/MLB/search?q=` está disponível para o app e se exige Bearer.
4. Detalhe de item e consulta múltipla: usar `/items/bulk?ids=` no lugar de `/items?ids=`.
5. Taxas: `/sites/MLB/listing_prices` com `listing_type_id`, `logistic_type` e `shipping_mode`.
6. Rate limit / 429: limite por Client ID, backoff e paginação (`offset`/`limit` sem misturar com `scroll_id`).
7. Campos reais de preço, `original_price`, shipping, seller e reputação na resposta autenticada.
8. Reputação e quantidade: `available_quantity` público é referencial, não estoque exato.

Depois disso, com token válido:

```bash
meli-copilot search --q "garrafa termica inox 1L" --salvar
```
