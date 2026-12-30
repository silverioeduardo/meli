import json
from pathlib import Path


def test_watchlist_tem_os_10_itens_iniciais():
    path = Path("data/seed/watchlist_example.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = payload["items"]
    assert len(items) == 10
    queries = [item["query"] for item in items]
    assert "Cadeira dobrável para pescaria com apoio" in queries
    assert "Cooler térmico / bolsa térmica 20L" in queries
