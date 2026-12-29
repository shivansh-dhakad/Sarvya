"""QA audit regression tests: private file access, jurisdiction listing and production hardening."""
from __future__ import annotations

import io
import uuid

from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.middleware import rate_limit as rate_limit_module
from app.models import ReportImage
from tests.conftest import auth_headers

PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def _report_with_image(client, headers, jurisdiction_id):
    data = {
        "description": "Pothole with photo for file access checks.",
        "damage_type": "D40",
        "latitude": "12.9716",
        "longitude": "77.5946",
        "jurisdiction_id": str(jurisdiction_id),
        "images": (io.BytesIO(PNG_BYTES), "proof.png"),
    }
    response = client.post("/api/v1/reports", headers=headers, data=data, content_type="multipart/form-data")
    assert response.status_code == 201, response.get_json()
    report = response.get_json()["data"]
    image = db.session.scalar(select(ReportImage).where(ReportImage.report_id == uuid.UUID(report["id"])))
    assert image is not None
    return report, image


def test_private_file_bearer_access_enforces_owner_and_jurisdiction(client, world):
    owner = auth_headers(client, "citizen@example.com")
    other_citizen = auth_headers(client, "citizen2@example.com")
    authority_a = auth_headers(client, "authority.a@example.com")
    authority_b = auth_headers(client, "authority.b@example.com")
    admin = auth_headers(client, "admin@example.com")

    report, image = _report_with_image(client, owner, world["jurisdiction_a"].id)
    original_path = f"/api/v1/files/{image.storage_path}"

    # Raw original: owner needs a signed URL, other citizens and foreign authority are denied.
    assert client.get(original_path, headers=other_citizen).status_code == 403
    assert client.get(original_path, headers=authority_b).status_code == 403
    assert client.get(original_path, headers=owner).status_code == 403
    assert client.get(original_path).status_code == 401
    assert client.get(original_path, headers=authority_a).status_code == 200
    assert client.get(original_path, headers=admin).status_code == 200

    # Signed URL still works without a bearer token (capability link from the API).
    signed = client.get(f"/api/v1/reports/{report['id']}", headers=owner).get_json()["data"]["images"][0]["url"]
    assert client.get(signed).status_code == 200

    # Redacted copy: only the owner citizen, own-jurisdiction authority and admin may read it.
    if image.redacted_storage_path:
        redacted_path = f"/api/v1/files/{image.redacted_storage_path}"
        assert client.get(redacted_path, headers=owner).status_code == 200
        assert client.get(redacted_path, headers=other_citizen).status_code == 403
        assert client.get(redacted_path, headers=authority_a).status_code == 200
        assert client.get(redacted_path, headers=authority_b).status_code == 403
        assert client.get(redacted_path, headers=admin).status_code == 200

    # Unknown stored path is denied for non-admin users.
    assert client.get("/api/v1/files/reports/not-a-real-file.png", headers=other_citizen).status_code == 403


def test_authority_jurisdiction_listing_is_scoped(client, world):
    authority_a = auth_headers(client, "authority.a@example.com")
    admin = auth_headers(client, "admin@example.com")

    own = client.get("/api/v1/jurisdictions", headers=authority_a)
    assert own.status_code == 200
    ids = [item["id"] for item in own.get_json()["data"]]
    assert ids == [str(world["jurisdiction_a"].id)]

    every = client.get("/api/v1/jurisdictions", headers=admin)
    assert every.status_code == 200
    assert len(every.get_json()["data"]) >= 2


def test_production_rejects_default_secret_key():
    try:
        create_app(
            "production",
            {
                "REDIS_URL": "redis://localhost:6379/0",
                "QUEUE_BACKEND": "rq",
                "SECRET_KEY": "dev-only-secret-change-me",
            },
        )
    except RuntimeError as exc:
        assert "SECRET_KEY" in str(exc)
    else:
        raise AssertionError("production must reject the development default SECRET_KEY")


def test_production_normalizes_auto_queue_backend(monkeypatch):
    monkeypatch.setattr(
        "app.services.auth_providers.create_auth_provider",
        lambda app: object(),
    )
    app = create_app(
        "production",
        {
            "REDIS_URL": "redis://localhost:6379/0",
            "QUEUE_BACKEND": "auto",
            "RATE_LIMIT_BACKEND": "redis",
            "SECRET_KEY": "a-very-long-production-secret-key-1234567890",
            "OUTBOX_RELAY_ENABLED": False,
        },
    )
    assert app.config["QUEUE_BACKEND"] == "rq"


class _FakeSharedRedis:
    """Shared fake Redis that implements the limiter Lua contract for two app instances."""

    def __init__(self):
        self.buckets: dict[str, list[tuple[int, str]]] = {}
        self.keys: list[str] = []
        self.calls = 0

    def eval(self, script, numkeys, key, now_ms, window_ms, limit, member):
        self.calls += 1
        self.keys.append(key)
        cutoff = int(now_ms) - int(window_ms)
        items = [(score, value) for score, value in self.buckets.get(key, []) if score > cutoff]
        if len(items) >= int(limit):
            oldest = min((score for score, _ in items), default=int(now_ms))
            return [0, max(0, oldest + int(window_ms) - int(now_ms))]
        items.append((int(now_ms), member))
        self.buckets[key] = items
        return [1, 0]

    def close(self):
        return None


class _BrokenRedis:
    def __init__(self):
        self.calls = 0

    def eval(self, *args, **kwargs):
        self.calls += 1
        raise ConnectionError("Redis unavailable")

    def close(self):
        return None


def _limiter_app(monkeypatch, client_obj):
    monkeypatch.setattr(rate_limit_module, "_get_redis_client", lambda config: client_obj)
    app = create_app("testing")
    app.config.update(
        ENABLE_RATE_LIMIT_IN_TESTS=True,
        ADMIN_RATE_LIMIT_PER_MINUTE=2,
        RATE_LIMIT_BACKEND="redis",
        RATE_LIMIT_REDIS_URL="redis://fake:6379/0",
        RATE_LIMIT_KEY_PREFIX="qa-limit",
    )
    return app


def test_redis_rate_limit_is_shared_across_app_instances(monkeypatch):
    rate_limit_module.reset_rate_limiter()
    fake = _FakeSharedRedis()
    try:
        apps = [_limiter_app(monkeypatch, fake), _limiter_app(monkeypatch, fake)]
        clients = [app.test_client() for app in apps]
        # Invalid login bodies still count before validation returns 422.
        assert clients[0].post("/api/v1/auth/login", json={}).status_code == 422
        assert clients[0].post("/api/v1/auth/login", json={}).status_code == 422
        limited = clients[1].post("/api/v1/auth/login", json={})
        assert limited.status_code == 429
        assert limited.get_json()["error"]["code"] == "RATE_LIMITED"
        assert fake.calls == 3
        assert all(key.startswith("qa-limit:auth_login:") for key in fake.keys)
    finally:
        rate_limit_module.reset_rate_limiter()


def test_redis_rate_limit_falls_back_when_redis_is_unavailable(monkeypatch):
    rate_limit_module.reset_rate_limiter()
    broken = _BrokenRedis()
    try:
        app = _limiter_app(monkeypatch, broken)
        client = app.test_client()
        assert client.post("/api/v1/auth/login", json={}).status_code == 422
        assert client.post("/api/v1/auth/login", json={}).status_code == 422
        assert client.post("/api/v1/auth/login", json={}).status_code == 429
        assert broken.calls == 3
    finally:
        rate_limit_module.reset_rate_limiter()


def test_redis_rate_limit_does_not_rerun_view_on_view_error(monkeypatch):
    rate_limit_module.reset_rate_limiter()
    fake = _FakeSharedRedis()
    monkeypatch.setattr(rate_limit_module, "_get_redis_client", lambda config: fake)
    app = create_app("testing")
    app.config.update(
        ENABLE_RATE_LIMIT_IN_TESTS=True,
        RATE_LIMIT_BACKEND="redis",
        RATE_LIMIT_REDIS_URL="redis://fake:6379/0",
        RATE_LIMIT_KEY_PREFIX="qa-limit",
    )
    calls = []

    @app.post("/api/v1/_qa_rate_limit_once")
    @rate_limit_module.rate_limit("qa_once", max_requests=5)
    def _failing_view():
        calls.append("ran")
        raise ValueError("view failed")

    try:
        client = app.test_client()
        assert client.post("/api/v1/_qa_rate_limit_once").status_code == 500
        assert calls == ["ran"]
        assert fake.calls == 1
    finally:
        rate_limit_module.reset_rate_limiter()


def test_production_requires_redis_rate_limit_backend():
    try:
        create_app(
            "production",
            {
                "REDIS_URL": "redis://localhost:6379/0",
                "QUEUE_BACKEND": "rq",
                "SECRET_KEY": "a-very-long-production-secret-key-1234567890",
                "RATE_LIMIT_BACKEND": "memory",
                "OUTBOX_RELAY_ENABLED": False,
            },
        )
    except RuntimeError as exc:
        assert "RATE_LIMIT_BACKEND" in str(exc)
    else:
        raise AssertionError("production must require the Redis rate limiter")
