"""Supabase API key compatibility helpers.

Supabase now issues short API keys instead of JWT-based keys:

* publishable key (`sb_publishable_...`) replaces the legacy `anon` key
* secret key (`sb_secret_...`) replaces the legacy `service_role` key

The new keys are NOT JWTs. They must be sent only in the `apikey` header.
Sending them as `Authorization: Bearer <key>` makes Supabase reject the
request. The `Authorization` header is reserved for a signed-in user's JWT.

Legacy keys (`eyJ...` JWTs) still work on both headers, so this module
supports both key styles while keeping every call site unchanged.
"""
from __future__ import annotations


def is_legacy_jwt_key(key: str | None) -> bool:
    """True when the key is an old JWT-based anon/service_role key."""
    if not key:
        return False
    stripped = key.strip()
    return stripped.startswith("eyJ") and stripped.count(".") == 2


def supabase_headers(
    api_key: str,
    *,
    bearer: str | None = None,
    content_type: str | None = None,
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build request headers that work with new and legacy Supabase keys."""
    headers: dict[str, str] = {"apikey": api_key}
    token = bearer or (api_key if is_legacy_jwt_key(api_key) else None)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if content_type:
        headers["Content-Type"] = content_type
    if extra:
        headers.update(extra)
    return headers
