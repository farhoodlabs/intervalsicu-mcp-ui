"""
Intervals.icu MCP portal.

- OIDC login via Authentik (Authlib).
- First login creates a *disabled* user record (admin approval required).
- Users set/replace their Intervals.icu athlete ID + API key; the key is
  validated against Intervals.icu and stored encrypted.
- Admins (members of the configured group) approve / disable / delete users.
"""

from __future__ import annotations

from pathlib import Path

from authlib.integrations.starlette_client import OAuth
from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from intervalsicu_mcp_ui import db
from intervalsicu_mcp_ui.config import Config, load_config
from intervalsicu_mcp_ui.intervals import validate_credentials

_TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def current_user(request: Request) -> dict | None:
    """Session user dict ({sub,email,name,email_verified,is_admin}) or None.

    `is_admin` is re-evaluated on every request from the current allowlist and the
    *verified* email — never trusted from the cookie. So removing someone from
    ADMIN_EMAILS drops their admin rights immediately, and an unverified email can
    never satisfy the admin check. Overridable in tests."""
    user = request.session.get("user")
    if not user:
        return None
    cfg = request.app.state.cfg
    email = (user.get("email") or "").lower()
    is_admin = user.get("email_verified") is True and email in cfg.admin_emails
    return {**user, "is_admin": is_admin}


def create_app(config: Config | None = None) -> FastAPI:
    cfg = config or load_config()
    db.configure(cfg.database_url, pool_pre_ping=True)

    oauth = OAuth()
    oauth.register(
        name="oidc",
        server_metadata_url=f"{cfg.oidc_issuer}.well-known/openid-configuration",
        client_id=cfg.oidc_client_id,
        # Public client: no secret, PKCE instead (Better Auth hashes confidential
        # secrets, so the portal is registered as a public + PKCE client).
        client_secret=cfg.oidc_client_secret or None,
        client_kwargs={
            "scope": cfg.oidc_scopes,
            "code_challenge_method": "S256",
            "token_endpoint_auth_method": "none",
        },
    )

    app = FastAPI(title="Intervals.icu MCP portal", root_path=cfg.root_path)
    app.add_middleware(
        SessionMiddleware,
        secret_key=cfg.session_secret,
        https_only=True,
        same_site="lax",
        # Bound how long a leaked/stale signed cookie stays valid (default is 14d).
        max_age=8 * 60 * 60,
    )
    app.state.cfg = cfg
    app.state.oauth = oauth

    def render(request, name, **ctx):
        return _TEMPLATES.TemplateResponse(
            request,
            name,
            {"user": current_user(request), "base": cfg.root_path, "mcp_url": cfg.mcp_url, **ctx},
        )

    def redirect(path: str, status_code: int = 307):
        return RedirectResponse(f"{cfg.root_path}{path}", status_code=status_code)

    # ----- auth ----------------------------------------------------------- #
    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request, user: dict | None = Depends(current_user)):
        return redirect("/account" if user else "/login")

    @app.get("/login", response_class=HTMLResponse)
    async def login(request: Request):
        return render(request, "login.html")

    @app.get("/auth/login")
    async def auth_login(request: Request):  # pragma: no cover - OIDC redirect (integration)
        return await oauth.oidc.authorize_redirect(request, cfg.oidc_redirect_url)

    @app.get("/auth/callback")
    async def auth_callback(request: Request):  # pragma: no cover - OIDC callback (integration)
        token = await oauth.oidc.authorize_access_token(request)
        claims = dict(token.get("userinfo") or {})
        sub = claims.get("sub")
        if not sub:
            return redirect("/login")
        email = claims.get("email", "")
        name = claims.get("name")
        async with db.sessionmaker()() as session:
            await db.upsert_login(session, sub, email, name)
        request.session["user"] = {
            "sub": sub,
            "email": email,
            "name": name,
            # Store whether the IdP verified this email; admin (email allowlist,
            # since Better Auth has no group claims) is gated on it per request in
            # current_user. Google always sets email_verified for its accounts.
            "email_verified": claims.get("email_verified") is True,
        }
        return redirect("/account")

    @app.get("/logout")
    async def logout(request: Request):
        request.session.clear()
        return redirect("/login")

    # ----- account -------------------------------------------------------- #
    @app.get("/account", response_class=HTMLResponse)
    async def account(request: Request, user: dict | None = Depends(current_user)):
        if not user:
            return redirect("/login")
        async with db.sessionmaker()() as session:
            record = await db.get_user(session, user["sub"])
        return render(request, "account.html", record=record)

    @app.post("/account", response_class=HTMLResponse)
    async def save_account(
        request: Request,
        athlete_id: str = Form(...),
        api_key: str = Form(...),
        user: dict | None = Depends(current_user),
    ):
        if not user:
            return redirect("/login")
        ok, message = await validate_credentials(cfg.intervals_api_base, athlete_id, api_key)
        async with db.sessionmaker()() as session:
            if ok:
                await db.set_credentials(session, user["sub"], athlete_id.strip(), api_key.strip())
            record = await db.get_user(session, user["sub"])
        return render(
            request, "account.html", record=record,
            flash=message, flash_ok=ok,
        )

    # ----- admin ---------------------------------------------------------- #
    def require_admin(user: dict | None = Depends(current_user)) -> dict | None:
        return user if (user and user.get("is_admin")) else None

    @app.get("/admin", response_class=HTMLResponse)
    async def admin(request: Request, admin_user: dict | None = Depends(require_admin)):
        if not admin_user:
            return redirect("/account")
        async with db.sessionmaker()() as session:
            users = await db.list_users(session)
        return render(request, "admin.html", users=users)

    @app.post("/admin/{sub}/{action}")
    async def admin_action(
        request: Request, sub: str, action: str,
        admin_user: dict | None = Depends(require_admin),
    ):
        if not admin_user:
            return redirect("/account")
        async with db.sessionmaker()() as session:
            if action == "enable":
                await db.set_enabled(session, sub, True)
            elif action == "disable":
                await db.set_enabled(session, sub, False)
            elif action == "delete":
                await db.delete_user(session, sub)
        return redirect("/admin", status_code=303)

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    return app
