"""Environment configuration for the portal."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    database_url: str
    oidc_issuer: str  # Authentik application base, e.g. https://auth.farh.net/application/o/<slug>/
    oidc_client_id: str
    oidc_client_secret: str
    oidc_redirect_url: str  # https://<host>/auth/callback
    session_secret: str
    admin_group: str
    intervals_api_base: str
    oidc_scopes: str
    root_path: str  # public path prefix when served behind a gateway (e.g. "/portal")
    mcp_url: str  # the MCP connector URL to show users


def load_config() -> Config:
    return Config(
        database_url=os.environ["DATABASE_URL"],
        oidc_issuer=os.environ["OIDC_ISSUER"].rstrip("/") + "/",
        oidc_client_id=os.environ["OIDC_CLIENT_ID"],
        oidc_client_secret=os.environ["OIDC_CLIENT_SECRET"],
        oidc_redirect_url=os.environ["OIDC_REDIRECT_URL"],
        session_secret=os.environ["SESSION_SECRET"],
        admin_group=os.environ.get("ADMIN_GROUP", "intervalsicu-mcp-admins"),
        intervals_api_base=os.environ.get("INTERVALS_API_BASE_URL", "https://intervals.icu/api/v1"),
        oidc_scopes=os.environ.get("OIDC_SCOPES", "openid email profile groups"),
        root_path=os.environ.get("ROOT_PATH", "").rstrip("/"),
        mcp_url=os.environ.get("MCP_URL", "https://intervalsicu.farhoodlabs.com/mcp"),
    )
