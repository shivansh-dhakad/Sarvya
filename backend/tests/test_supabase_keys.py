"""Supabase new API key support: publishable/secret keys and legacy fallbacks."""
from __future__ import annotations

from app import create_app
from app.config.settings import _supabase_key
from app.services import storage_service
from app.services.auth_providers import SupabaseAuthProvider
from app.utils.supabase_compat import is_legacy_jwt_key, supabase_headers

NEW_SECRET = "sb_secret_abc123"
NEW_PUBLISHABLE = "sb_publishable_xyz789"
LEGACY_JWT = "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.signature"


class _FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body or {}
        self.text = ""

    def json(self):
        return self._body


def test_header_helper_uses_apikey_only_for_new_keys():
    headers = supabase_headers(NEW_SECRET, content_type="application/json")
    assert headers == {"apikey": NEW_SECRET, "Content-Type": "application/json"}
    assert "Authorization" not in headers

    # A user access token still goes on the Authorization header.
    with_user = supabase_headers(NEW_PUBLISHABLE, bearer="user-jwt-token")
    assert with_user["apikey"] == NEW_PUBLISHABLE
    assert with_user["Authorization"] == "Bearer user-jwt-token"


def test_header_helper_supports_legacy_jwt_keys():
    assert is_legacy_jwt_key(LEGACY_JWT) is True
    assert is_legacy_jwt_key(NEW_SECRET) is False
    legacy_headers = supabase_headers(LEGACY_JWT)
    assert legacy_headers["apikey"] == LEGACY_JWT
    assert legacy_headers["Authorization"] == f"Bearer {LEGACY_JWT}"
    # A user token overrides the legacy bearer key.
    override = supabase_headers(LEGACY_JWT, bearer="user-jwt")
    assert override["Authorization"] == "Bearer user-jwt"


def test_settings_resolves_new_names_and_legacy_fallback(monkeypatch):
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", NEW_PUBLISHABLE)
    monkeypatch.setenv("SUPABASE_SECRET_KEY", NEW_SECRET)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "legacy-anon")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", LEGACY_JWT)
    assert _supabase_key("SUPABASE_PUBLISHABLE_KEY", "SUPABASE_ANON_KEY") == NEW_PUBLISHABLE
    assert _supabase_key("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY") == NEW_SECRET

    # New key empty -> fall back to the legacy env name.
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "")
    assert _supabase_key("SUPABASE_PUBLISHABLE_KEY", "SUPABASE_ANON_KEY") == "legacy-anon"
    assert _supabase_key("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY") == LEGACY_JWT

    # JSON object form (used by some Supabase environments) is accepted too.
    monkeypatch.setenv("SUPABASE_SECRET_KEY", '{"default": "sb_secret_from_json", "other": "x"}')
    assert _supabase_key("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY") == "sb_secret_from_json"


def test_auth_provider_sends_new_keys_on_apikey_header(monkeypatch):
    calls: list[dict] = []

    def fake_request(method, url, headers=None, json=None, params=None, timeout=None):
        calls.append({"method": method, "url": url, "headers": headers or {}, "json": json, "params": params})
        if url.endswith("/auth/v1/token"):
            return _FakeResponse(200, {"access_token": "access", "refresh_token": "refresh", "expires_in": 3600})
        if url.endswith("/auth/v1/admin/users"):
            return _FakeResponse(201, {"id": "user-1", "email": "a@example.com"})
        return _FakeResponse(204, {})

    monkeypatch.setattr("app.services.auth_providers.requests.request", fake_request)
    provider = SupabaseAuthProvider(url="https://demo.supabase.co", publishable_key=NEW_PUBLISHABLE, secret_key=NEW_SECRET)

    provider.sign_in("a@example.com", "secret-pass")
    signin_headers = calls[-1]["headers"]
    assert signin_headers["apikey"] == NEW_PUBLISHABLE
    assert "Authorization" not in signin_headers

    provider.create_identity("a@example.com", "secret-pass")
    admin_headers = calls[-1]["headers"]
    assert admin_headers["apikey"] == NEW_SECRET
    assert "Authorization" not in admin_headers

    provider.sign_out("user-access-token")
    logout_headers = calls[-1]["headers"]
    assert logout_headers["apikey"] == NEW_SECRET
    assert logout_headers["Authorization"] == "Bearer user-access-token"


def test_auth_provider_accepts_legacy_keys(monkeypatch):
    calls: list[dict] = []

    def fake_request(method, url, headers=None, json=None, params=None, timeout=None):
        calls.append({"headers": headers or {}})
        return _FakeResponse(200, {"access_token": "access", "refresh_token": "refresh", "expires_in": 3600})

    monkeypatch.setattr("app.services.auth_providers.requests.request", fake_request)
    provider = SupabaseAuthProvider(url="https://demo.supabase.co", anon_key=LEGACY_JWT, service_role_key=LEGACY_JWT)
    provider.sign_in("a@example.com", "secret-pass")
    assert calls[-1]["headers"]["apikey"] == LEGACY_JWT
    assert calls[-1]["headers"]["Authorization"] == f"Bearer {LEGACY_JWT}"


def test_storage_uses_secret_key_without_bearer_for_new_keys(monkeypatch):
    captured: list[dict] = []

    def fake_post(url, headers=None, data=None, timeout=None):
        captured.append({"url": url, "headers": headers or {}})
        return _FakeResponse(200, {})

    monkeypatch.setattr("app.services.storage_service.requests.post", fake_post)
    application = create_app(
        "testing",
        {
            "SUPABASE_URL": "https://demo.supabase.co",
            "SUPABASE_SECRET_KEY": NEW_SECRET,
            "SUPABASE_SERVICE_ROLE_KEY": "",
        },
    )
    with application.app_context():
        assert storage_service._uses_supabase() is True
        storage_service._upload_supabase("reports/x.jpg", b"data", "image/jpeg", application.config)
        headers = captured[-1]["headers"]
        assert headers["apikey"] == NEW_SECRET
        assert "Authorization" not in headers
        assert headers["x-upsert"] == "false"


def test_storage_still_supports_legacy_service_role_key(monkeypatch):
    captured: list[dict] = []

    def fake_post(url, headers=None, data=None, timeout=None):
        captured.append({"headers": headers or {}})
        return _FakeResponse(200, {})

    monkeypatch.setattr("app.services.storage_service.requests.post", fake_post)
    application = create_app(
        "testing",
        {
            "SUPABASE_URL": "https://demo.supabase.co",
            "SUPABASE_SECRET_KEY": "",
            "SUPABASE_SERVICE_ROLE_KEY": LEGACY_JWT,
        },
    )
    with application.app_context():
        assert storage_service._uses_supabase() is True
        storage_service._upload_supabase("reports/x.jpg", b"data", "image/jpeg", application.config)
        headers = captured[-1]["headers"]
        assert headers["apikey"] == LEGACY_JWT
        assert headers["Authorization"] == f"Bearer {LEGACY_JWT}"
