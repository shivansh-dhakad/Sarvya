"""Authentication providers.

Two interchangeable providers implement the same session contract:

* `SupabaseAuthProvider` - production. Accounts live in Supabase Auth; the
  backend calls the Supabase Auth REST API with the service-role key (server
  side only) and verifies access tokens with the project JWT secret (HS256)
  or the project JWKS endpoint (asymmetric keys).
* `LocalAuthProvider` - development and tests only. Passwords are hashed with
  Werkzeug and the backend signs its own HS256 JWTs.

The application only talks to `AuthProvider.verify_access_token` and the
`AuthService`, so upper layers do not depend on the provider.
"""
from __future__ import annotations

import logging
import time
import uuid

import jwt
import requests

from app.utils.errors import (
    ApiError,
    AuthenticationError,
    ConflictError,
    ExternalServiceError,
    ValidationError,
)
from app.utils.security import role_value
from app.utils.supabase_compat import supabase_headers

logger = logging.getLogger("pavexa.auth")


class LocalAuthProvider:
    """Backend-managed passwords and JWTs for development and tests."""

    name = "local"
    is_external = False

    def __init__(self, *, secret: str, access_ttl_minutes: int = 60, refresh_ttl_days: int = 7,
                 audience: str = "authenticated", issuer: str = "pavexa-local"):
        self.secret = secret
        self.access_ttl_minutes = access_ttl_minutes
        self.refresh_ttl_days = refresh_ttl_days
        self.audience = audience
        self.issuer = issuer

    def _encode(self, payload: dict) -> str:
        return jwt.encode(payload, self.secret, algorithm="HS256")

    def issue_tokens(self, user) -> dict:
        now = int(time.time())
        base = {
            "sub": str(user.id),
            "email": user.email,
            "role": role_value(user.role),
            "aud": self.audience,
            "iss": self.issuer,
            "iat": now,
            "jti": uuid.uuid4().hex,
        }
        access = self._encode({**base, "type": "access", "exp": now + self.access_ttl_minutes * 60})
        refresh = self._encode({**base, "type": "refresh", "exp": now + self.refresh_ttl_days * 86400})
        return {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "bearer",
            "expires_in": self.access_ttl_minutes * 60,
        }

    def _decode(self, token: str, expected_type: str) -> dict:
        try:
            claims = jwt.decode(
                token,
                self.secret,
                algorithms=["HS256"],
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "sub", "type"]},
            )
        except jwt.ExpiredSignatureError:
            raise AuthenticationError("Your session has expired. Please sign in again.", code="session_expired")
        except jwt.InvalidTokenError:
            raise AuthenticationError("Invalid or expired session token.")
        if claims.get("type") != expected_type:
            raise AuthenticationError("Invalid session token.")
        return claims

    def verify_access_token(self, token: str) -> dict:
        return self._decode(token, "access")

    def decode_refresh_token(self, token: str) -> dict:
        return self._decode(token, "refresh")


class SupabaseAuthProvider:
    """Supabase Auth via its REST API (GoTrue)."""

    name = "supabase"
    is_external = True
    TIMEOUT_SECONDS = 15

    def __init__(self, *, url: str, publishable_key: str = "", secret_key: str = "", jwt_secret: str = "",
                 audience: str = "authenticated", anon_key: str = "", service_role_key: str = ""):
        # Accept the legacy keyword names too so old callers keep working.
        publishable = (publishable_key or anon_key or "").strip()
        secret = (secret_key or service_role_key or "").strip()
        if not url or not secret:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_SECRET_KEY are required for the Supabase auth provider "
                "(the legacy SUPABASE_SERVICE_ROLE_KEY name is also accepted)."
            )
        self.url = url.rstrip("/")
        self.publishable_key = publishable
        self.secret_key = secret
        self.jwt_secret = jwt_secret
        self.audience = audience or "authenticated"
        self._jwk_client = None

    # -- HTTP helpers --------------------------------------------------------
    def _request(self, method: str, path: str, *, api_key: str, body: dict | None = None,
                 bearer: str | None = None, params: dict | None = None) -> requests.Response:
        # New sb_publishable_/sb_secret_ keys go on `apikey` only. Legacy JWT keys
        # also go on Authorization; user tokens always use the bearer header.
        headers = supabase_headers(api_key, bearer=bearer, content_type="application/json")
        try:
            return requests.request(
                method, f"{self.url}/auth/v1{path}", headers=headers, json=body, params=params,
                timeout=self.TIMEOUT_SECONDS,
            )
        except requests.RequestException as exc:
            logger.error("Supabase Auth request failed: %s", exc)
            raise ExternalServiceError(
                "The authentication service is unavailable. Please try again.", code="auth_service_unavailable",
                status_code=503,
            )

    @staticmethod
    def _message(response: requests.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            return "Authentication request failed."
        if isinstance(body, dict):
            return str(
                body.get("msg") or body.get("error_description") or body.get("message") or body.get("error")
                or "Authentication request failed."
            )
        return "Authentication request failed."

    @staticmethod
    def _token_pair(body: dict) -> dict:
        return {
            "access_token": body["access_token"],
            "refresh_token": body.get("refresh_token"),
            "token_type": "bearer",
            "expires_in": body.get("expires_in", 3600),
        }

    # -- account lifecycle ---------------------------------------------------
    def create_identity(self, email: str, password: str, metadata: dict | None = None) -> dict:
        """Create a confirmed Supabase Auth user with the admin API."""
        response = self._request(
            "POST",
            "/admin/users",
            api_key=self.secret_key,
            body={"email": email, "password": password, "email_confirm": True, "user_metadata": metadata or {}},
        )
        if response.status_code in (200, 201):
            body = response.json()
            return {"id": body["id"], "email": body.get("email", email)}
        message = self._message(response)
        lowered = message.lower()
        if response.status_code in (409, 422):
            if "already" in lowered or "exists" in lowered or "registered" in lowered:
                raise ConflictError("An account with this email already exists.", code="email_taken")
            raise ValidationError(message)
        logger.error("Supabase admin user creation failed (%s): %s", response.status_code, message)
        raise ExternalServiceError("Could not create the account. Please try again.")

    def sign_in(self, email: str, password: str) -> dict:
        response = self._request(
            "POST",
            "/token",
            api_key=self.publishable_key or self.secret_key,
            params={"grant_type": "password"},
            body={"email": email, "password": password},
        )
        if response.status_code == 200:
            return self._token_pair(response.json())
        if response.status_code in (400, 401, 422):
            raise AuthenticationError("Invalid email or password.")
        logger.error("Supabase sign-in failed (%s): %s", response.status_code, self._message(response))
        raise ExternalServiceError("The authentication service is unavailable. Please try again.", status_code=503)

    def refresh(self, refresh_token: str) -> dict:
        response = self._request(
            "POST",
            "/token",
            api_key=self.publishable_key or self.secret_key,
            params={"grant_type": "refresh_token"},
            body={"refresh_token": refresh_token},
        )
        if response.status_code == 200:
            return self._token_pair(response.json())
        if response.status_code in (400, 401, 422):
            raise AuthenticationError("Your session has expired. Please sign in again.", code="session_expired")
        raise ExternalServiceError("The authentication service is unavailable. Please try again.", status_code=503)

    def sign_out(self, access_token: str) -> None:
        try:
            response = self._request(
                "POST", "/logout", api_key=self.secret_key, bearer=access_token,
            )
            if response.status_code >= 400:
                logger.warning("Supabase sign-out returned %s", response.status_code)
        except ApiError as exc:
            logger.warning("Supabase sign-out failed: %s", exc.message)

    # -- token verification --------------------------------------------------
    def _get_jwk_client(self):
        if self._jwk_client is None:
            self._jwk_client = jwt.PyJWKClient(f"{self.url}/auth/v1/.well-known/jwks.json", cache_keys=True)
        return self._jwk_client

    def verify_access_token(self, token: str) -> dict:
        options = {"require": ["exp", "sub"]}
        if self.jwt_secret:
            try:
                claims = jwt.decode(
                    token, self.jwt_secret, algorithms=["HS256"], audience=self.audience, options=options
                )
                return self._check_audience(claims)
            except jwt.ExpiredSignatureError:
                raise AuthenticationError("Your session has expired. Please sign in again.", code="session_expired")
            except jwt.InvalidTokenError:
                # Token may be signed with an asymmetric key (newer Supabase projects): try JWKS.
                pass
        try:
            signing_key = self._get_jwk_client().get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token, signing_key.key, algorithms=["ES256", "RS256"], audience=self.audience, options=options
            )
            return self._check_audience(claims)
        except jwt.ExpiredSignatureError:
            raise AuthenticationError("Your session has expired. Please sign in again.", code="session_expired")
        except jwt.InvalidTokenError:
            raise AuthenticationError("Invalid or expired session token.")
        except Exception as exc:  # JWKS fetch or key errors
            logger.error("Supabase token verification failed: %s", exc)
            raise AuthenticationError("Invalid or expired session token.")

    @staticmethod
    def _check_audience(claims: dict) -> dict:
        if "sub" not in claims:
            raise AuthenticationError("Invalid session token.")
        return claims


def create_auth_provider(app):
    """Build the configured auth provider for an application instance."""
    config = app.config
    requested = (config.get("AUTH_PROVIDER") or "auto").lower()
    environment = config.get("ENVIRONMENT", "development")

    supabase_url = (config.get("SUPABASE_URL") or "").strip()
    secret_key = (config.get("SUPABASE_SECRET_KEY") or config.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    publishable_key = (
        config.get("SUPABASE_PUBLISHABLE_KEY") or config.get("SUPABASE_ANON_KEY") or ""
    ).strip()

    if requested == "auto":
        is_configured = bool(supabase_url and secret_key and "<project-ref>" not in supabase_url)
        requested = "supabase" if is_configured else "local"

    if requested == "supabase":
        if not supabase_url:
            raise RuntimeError("Supabase auth provider requires: SUPABASE_URL")
        if not secret_key:
            raise RuntimeError(
                "Supabase auth provider requires: SUPABASE_SECRET_KEY "
                "(legacy SUPABASE_SERVICE_ROLE_KEY is also accepted)"
            )
        return SupabaseAuthProvider(
            url=supabase_url,
            publishable_key=publishable_key,
            secret_key=secret_key,
            jwt_secret=config.get("SUPABASE_JWT_SECRET", ""),
            audience=config.get("SUPABASE_JWT_AUDIENCE", "authenticated"),
        )

    if requested == "local":
        if environment == "production":
            raise RuntimeError("The local auth provider is not allowed in production. Configure Supabase Auth.")
        return LocalAuthProvider(
            secret=config["SECRET_KEY"],
            access_ttl_minutes=config.get("JWT_ACCESS_TOKEN_TTL_MINUTES", 60),
            refresh_ttl_days=config.get("JWT_REFRESH_TOKEN_TTL_DAYS", 7),
            audience=config.get("SUPABASE_JWT_AUDIENCE", "authenticated"),
            issuer=config.get("JWT_ISSUER", "pavexa-local"),
        )

    raise RuntimeError(f"Unknown AUTH_PROVIDER '{requested}'. Use auto, supabase or local.")
