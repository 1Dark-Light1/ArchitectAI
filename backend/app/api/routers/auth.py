"""Authentication endpoints: register, login, refresh, logout, me.

Browser sessions use a short-lived access token (kept in frontend memory) and a
rotating refresh token in an HttpOnly cookie. Cookie-authenticated refresh and
logout additionally require a signed double-submit CSRF token and an allowed
Origin (mandatory in production).
"""

from __future__ import annotations

import ipaddress

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse

from ... import config
from ...core import login_throttle
from ...core.errors import ApiError, error_payload
from ...core.security import (
    constant_time_equal,
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_csrf_token,
    new_refresh_token,
    refresh_expiry,
    verify_csrf_token,
    verify_password,
)
from ...db.repositories import auth as auth_repo
from ..dependencies import CurrentUser, DbSession
from ..schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_response(session, user) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        first_name=user.first_name,
        last_name=user.last_name,
        is_active=user.is_active,
        is_verified=user.is_verified,
        roles=auth_repo.get_role_names(session, user.id),
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


def _client_meta(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    if ip:
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            ip = None
    agent = request.headers.get("user-agent")
    return ip, (agent[:500] if agent else None)


def _set_auth_cookies(
    response: Response, refresh_token: str, csrf_token: str
) -> None:
    settings = config.get_settings()
    max_age = settings.refresh_token_ttl_days * 24 * 60 * 60
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=refresh_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=settings.auth_cookie_path,
        domain=settings.auth_cookie_domain,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=settings.csrf_cookie_path,
        domain=settings.csrf_cookie_domain,
    )


def _clear_auth_cookies(response: Response) -> None:
    settings = config.get_settings()
    response.delete_cookie(
        key=settings.auth_cookie_name,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=settings.auth_cookie_path,
        domain=settings.auth_cookie_domain,
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=settings.csrf_cookie_path,
        domain=settings.csrf_cookie_domain,
    )


def _cleared_error(
    status_code: int, code: str, message: str
) -> JSONResponse:
    response = JSONResponse(
        status_code=status_code,
        content=error_payload(code, message),
    )
    _clear_auth_cookies(response)
    return response


def _verify_origin(request: Request) -> None:
    settings = config.get_settings()
    origin = request.headers.get("origin")
    if origin is None:
        if settings.require_origin:
            raise ApiError(
                403,
                "csrf_failed",
                "Origin header is required for this request.",
            )
        return
    if origin not in settings.cors_origin_list:
        raise ApiError(403, "csrf_failed", "Origin is not allowed.")


def _verify_csrf(request: Request) -> None:
    _verify_origin(request)
    settings = config.get_settings()
    cookie_token = request.cookies.get(settings.csrf_cookie_name)
    header_token = request.headers.get(settings.csrf_header_name)
    if (
        not cookie_token
        or not header_token
        or not constant_time_equal(cookie_token, header_token)
        or not verify_csrf_token(cookie_token)
    ):
        raise ApiError(403, "csrf_failed", "CSRF validation failed.")


def _issue_tokens(
    session,
    user,
    request: Request,
) -> tuple[TokenResponse, str, str]:
    settings = config.get_settings()
    roles = auth_repo.get_role_names(session, user.id)
    role = auth_repo.highest_role(roles)
    access_token, expires_in = create_access_token(user.id, role)
    raw_refresh, refresh_hash = new_refresh_token()
    ip, agent = _client_meta(request)
    auth_repo.create_session(
        session,
        user_id=user.id,
        token_hash=refresh_hash,
        expires_at=refresh_expiry(),
        ip_address=ip,
        user_agent=agent,
    )
    tokens = TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh if settings.return_refresh_token else None,
        expires_in=expires_in,
    )
    return tokens, raw_refresh, new_csrf_token()


def _refresh_token_from_request(
    request: Request,
    payload: RefreshRequest | LogoutRequest | None,
    *,
    cookie_only_in_production: bool = True,
) -> tuple[str | None, bool]:
    """Return (token, used_cookie). Enforces dev/test-only body tokens."""
    settings = config.get_settings()
    body_token = payload.refresh_token if payload is not None else None
    if (
        cookie_only_in_production
        and body_token
        and settings.env.lower() == "production"
    ):
        raise ApiError(
            400,
            "legacy_refresh_disabled",
            "Refresh tokens are accepted only through the secure cookie.",
        )
    cookie_token = request.cookies.get(settings.auth_cookie_name)
    # Explicit body tokens are a development/test compatibility path. When they
    # are supplied they take precedence, so existing API clients keep working
    # without CSRF. Production rejects them above.
    if body_token:
        return body_token, False
    if cookie_token:
        return cookie_token, True
    return None, False


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=UserResponse,
)
def register(
    payload: RegisterRequest,
    session: DbSession,
) -> UserResponse:
    if auth_repo.get_user_by_email(session, payload.email) is not None:
        raise ApiError(409, "email_exists", "An account with this email already exists.")
    user = auth_repo.create_user(
        session,
        email=payload.email,
        password_hash=hash_password(payload.password),
        first_name=payload.first_name,
        last_name=payload.last_name,
    )
    auth_repo.assign_role(session, user, "USER")
    session.commit()
    return _user_response(session, user)


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> TokenResponse:
    settings = config.get_settings()
    window = settings.login_failure_window_seconds
    wait = login_throttle.retry_after(
        payload.email, settings.login_max_failures, window
    )
    if wait:
        raise ApiError(
            429,
            "too_many_attempts",
            "Too many failed sign-in attempts. Try again later.",
            {"retry_after_seconds": wait},
        )
    user = auth_repo.get_user_by_email(session, payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        login_throttle.record_failure(payload.email, window)
        raise ApiError(
            401,
            "invalid_credentials",
            "Invalid email or password.",
        )
    if not user.is_active:
        raise ApiError(403, "account_disabled", "This account is disabled.")

    login_throttle.reset(payload.email)
    tokens, refresh_token, csrf_token = _issue_tokens(session, user, request)
    auth_repo.update_last_login(session, user)
    session.commit()
    _set_auth_cookies(response, refresh_token, csrf_token)
    return tokens


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    session: DbSession,
    payload: RefreshRequest | None = None,
) -> TokenResponse | Response:
    settings = config.get_settings()
    raw_token, used_cookie = _refresh_token_from_request(request, payload)
    if raw_token is None:
        raise ApiError(
            401,
            "invalid_refresh_token",
            "Refresh token is missing.",
        )
    if used_cookie:
        _verify_csrf(request)

    session_row = auth_repo.get_active_session_by_hash(
        session, hash_refresh_token(raw_token)
    )
    if session_row is None:
        # A rotated/revoked token presented again means it may have been
        # copied: end every session of that user (grace period for tab races).
        auth_repo.revoke_user_sessions_on_reuse(
            session, hash_refresh_token(raw_token), settings.refresh_reuse_grace_seconds
        )
        session.commit()
        return _cleared_error(
            401,
            "invalid_refresh_token",
            "Refresh token is invalid or expired.",
        )
    user = auth_repo.get_user(session, session_row.user_id)
    if user is None or not user.is_active:
        return _cleared_error(
            401,
            "invalid_refresh_token",
            "Refresh token is invalid or expired.",
        )

    # Rotation: the presented token is revoked before a new session is issued.
    auth_repo.revoke_session(session, session_row)
    tokens, refresh_token, csrf_token = _issue_tokens(session, user, request)
    session.commit()
    _set_auth_cookies(response, refresh_token, csrf_token)
    if not settings.return_refresh_token:
        tokens.refresh_token = None
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    session: DbSession,
    payload: LogoutRequest | None = None,
) -> Response:
    raw_token, used_cookie = _refresh_token_from_request(request, payload)
    if used_cookie:
        _verify_csrf(request)

    if raw_token:
        session_row = auth_repo.get_active_session_by_hash(
            session, hash_refresh_token(raw_token)
        )
        if session_row is not None:
            auth_repo.revoke_session(session, session_row)
            session.commit()

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_auth_cookies(response)
    return response


@router.get("/me", response_model=UserResponse)
def me(user: CurrentUser, session: DbSession) -> UserResponse:
    return _user_response(session, user)
