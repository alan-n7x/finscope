"""Política de cache do frontend estático servido pelo backend.

Os assets do Vite carregam hash no nome, então são imutáveis; o index.html
precisa ser revalidado a cada deploy para apontar para os hashes novos.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import FRONTEND_DIST, app

pytestmark = pytest.mark.skipif(
    not FRONTEND_DIST.exists(),
    reason="frontend/dist não construído; rode `npm run build` em frontend/",
)


def test_index_html_is_revalidated():
    with TestClient(app) as client:
        response = client.get("/extrato")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_index_html_returns_304_when_etag_matches():
    with TestClient(app) as client:
        first = client.get("/extrato")
        etag = first.headers["etag"]
        revalidated = client.get("/extrato", headers={"If-None-Match": etag})

    assert revalidated.status_code == 304
    assert not revalidated.content
    assert revalidated.headers["cache-control"] == "no-cache"


def test_index_html_returns_200_when_etag_is_stale():
    with TestClient(app) as client:
        response = client.get("/extrato", headers={"If-None-Match": '"etag-antigo"'})

    assert response.status_code == 200


def test_hashed_assets_are_immutable():
    asset = next((FRONTEND_DIST / "assets").glob("index-*.css"))

    with TestClient(app) as client:
        response = client.get(f"/assets/{asset.name}")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_missing_asset_is_not_cached():
    with TestClient(app) as client:
        response = client.get("/assets/nao-existe.css")

    assert response.status_code == 404
    assert "cache-control" not in response.headers
