"""
The gateway's own plumbing: the read-only proxies to the backend services,
the bootstrap admin, and the fallback that hands deep links to the SPA.
"""

import httpx
import pytest
from app import config, main, security
from app.models import User
from app.routers import proxy
from conftest import make_user
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select


@pytest.fixture
def auth(client, db_session) -> dict[str, str]:
    make_user(db_session, username="alice", password="correct-horse-1")
    login = client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture
def upstream(monkeypatch):
    """The backend services behind the proxies, recording what reached them."""
    backend = {"up": True, "requests": []}

    def handle(request: httpx.Request) -> httpx.Response:
        if not backend["up"]:
            raise httpx.ConnectError("connection refused", request=request)
        backend["requests"].append(request)
        return httpx.Response(404, json={"error": {"code": "not_found"}})

    real = httpx.AsyncClient
    monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    return backend


def test_a_get_reaches_its_service_with_the_query_and_comes_back_as_is(client, auth, upstream):
    resp = client.get("/api/judge/verdicts", params={"limit": 1}, headers=auth)
    client.get("/api/data/hosts", headers=auth)

    judge, data = upstream["requests"]
    assert str(judge.url) == f"{config.JUDGE_URL}/verdicts?limit=1"
    assert str(data.url) == f"{config.DATA_URL}/hosts"
    assert resp.status_code == 404 and resp.json() == {"error": {"code": "not_found"}}
    assert resp.headers["content-type"] == "application/json"


def test_a_service_that_is_down_is_a_503(client, auth, upstream):
    upstream["up"] = False

    resp = client.get("/api/data/hosts", headers=auth)

    assert resp.status_code == 503 and resp.json()["detail"] == "Data service unavailable"


def test_the_proxies_are_closed_to_anonymous_callers(client, upstream):
    assert client.get("/api/judge/verdicts").status_code == 401
    assert upstream["requests"] == []


def test_the_bootstrap_admin_is_seeded_on_an_empty_table_and_never_overwritten(monkeypatch, db_session):
    monkeypatch.setattr(config, "BOOTSTRAP_ADMIN_USER", "boot")
    monkeypatch.setattr(config, "BOOTSTRAP_ADMIN_PASSWORD", "first-password-1")
    main._seed_bootstrap_admin()

    monkeypatch.setattr(config, "BOOTSTRAP_ADMIN_PASSWORD", "changed-in-compose-2")
    main._seed_bootstrap_admin()

    (admin,) = db_session.scalars(select(User)).all()
    assert admin.username == "boot" and admin.role == "admin"
    assert security.verify_password("first-password-1", admin.password_hash)


def test_without_bootstrap_settings_nobody_is_seeded(monkeypatch, db_session):
    monkeypatch.setattr(config, "BOOTSTRAP_ADMIN_USER", None)

    main._seed_bootstrap_admin()

    assert db_session.scalars(select(User)).all() == []


def test_a_deep_link_gets_the_app_shell(client, monkeypatch, tmp_path):
    (tmp_path / "index.html").write_text("<div id='root'></div>")
    monkeypatch.setattr(main, "DIST_DIR", tmp_path)

    resp = client.get("/judge")

    assert resp.status_code == 200 and "<div id='root'></div>" in resp.text


def test_the_app_shell_is_always_revalidated(client, monkeypatch, tmp_path):
    (tmp_path / "index.html").write_text("<div id='root'></div>")
    monkeypatch.setattr(main, "DIST_DIR", tmp_path)

    # Root, deep link and an explicit index.html all hand out the same shell.
    for path in ("/", "/judge", "/index.html"):
        assert client.get(path).headers["cache-control"] == "no-cache", path


def test_hashed_assets_are_cached_forever(tmp_path):
    (tmp_path / "index-abc123.js").write_text("console.log(1)")
    assets = FastAPI()
    assets.mount("/assets", main.HashedAssets(directory=tmp_path))

    resp = TestClient(assets).get("/assets/index-abc123.js")

    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_files_at_the_build_root_are_served_as_themselves(client, monkeypatch, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<div id='root'></div>")
    (dist / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("outside dist")
    monkeypatch.setattr(main, "DIST_DIR", dist)

    icon = client.get("/favicon.svg")
    assert icon.status_code == 200 and icon.text == "<svg/>" and icon.headers["content-type"].startswith("image/svg")
    # A path that climbs out of dist gets the app shell, never the file.
    assert "secret" not in client.get("/..%2Fsecret.txt").text
    assert client.get("/dashboard").text == "<div id='root'></div>"


def test_health_is_open(client):
    assert client.get("/health").json() == {"status": "ok"}
