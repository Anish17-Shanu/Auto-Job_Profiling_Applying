from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import client_meta, get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import auth_limit, signup_limit
from app.models.entities import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    TokenResponse,
    UserRead,
)
from app.schemas.common import MessageResponse
from app.services import auth_service

router = APIRouter()

REFRESH_COOKIE = "autojob_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.secure_cookie,
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
        domain=settings.cookie_domain or None,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        domain=settings.cookie_domain or None,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(signup_limit)])
def register(payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> TokenResponse:
    bundle = auth_service.register(db, payload, **client_meta(request))
    _set_refresh_cookie(response, bundle.refresh_token)
    return TokenResponse(access_token=bundle.access_token, expires_in=bundle.expires_in)


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(auth_limit)])
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> TokenResponse:
    bundle = auth_service.authenticate(db, str(payload.email), payload.password, **client_meta(request))
    _set_refresh_cookie(response, bundle.refresh_token)
    return TokenResponse(access_token=bundle.access_token, expires_in=bundle.expires_in)


@router.post("/refresh", response_model=TokenResponse, dependencies=[Depends(auth_limit)])
def refresh(request: Request, response: Response, db: Session = Depends(get_db)) -> TokenResponse:
    raw = request.cookies.get(REFRESH_COOKIE, "")
    bundle = auth_service.rotate_refresh(db, raw, **client_meta(request))
    _set_refresh_cookie(response, bundle.refresh_token)
    return TokenResponse(access_token=bundle.access_token, expires_in=bundle.expires_in)


@router.post("/logout", response_model=MessageResponse)
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> MessageResponse:
    auth_service.revoke_refresh(db, request.cookies.get(REFRESH_COOKIE, ""))
    _clear_refresh_cookie(response)
    return MessageResponse(message="Signed out.")


@router.get("/me", response_model=UserRead)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.patch("/profile", response_model=UserRead)
def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    auth_service.update_profile(
        db,
        user,
        full_name=payload.full_name,
        organization_name=payload.organization_name,
        industry=payload.industry,
    )
    db.refresh(user)
    return user


@router.post("/password", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    auth_service.change_password(db, user, payload.current_password, payload.new_password)
    _clear_refresh_cookie(response)
    return MessageResponse(message="Password updated. Sign in again with your new password.")
