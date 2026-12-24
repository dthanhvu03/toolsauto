"""API trang «Threads — Kéo khách» (PLAN-158). Đăng nhập do middleware chung của app lo."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from toolsauto.core.database.core import get_db
from toolsauto.features.threads.growth import actions
from toolsauto.features.threads.growth import session as growth_session
from toolsauto.features.threads.growth.config import ACCOUNTS
from toolsauto.features.threads.growth.storage import STATUSES

router = APIRouter(prefix="/threads-growth/api", tags=["threads-growth"])


class ApproveBody(BaseModel):
    reply: Optional[str] = Field(default=None, max_length=500)


class SwitchBody(BaseModel):
    variant: Optional[str] = Field(default=None, pattern="^[AB]$")


class ToggleBody(BaseModel):
    enabled: bool


class LoginBody(BaseModel):
    account: str = growth_session.DEFAULT_ACCOUNT


class AccountBody(BaseModel):
    """Đổi vai một tài khoản (PLAN-167) — chỉ gửi trường cần đổi."""

    enabled: Optional[bool] = None
    bots: Optional[list[str]] = None
    max_per_day: Optional[int] = Field(default=None, ge=0, le=200)
    max_per_hour: Optional[int] = Field(default=None, ge=0, le=60)
    own_posts: Optional[bool] = None


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/overview")
def overview(db: Session = Depends(get_db)) -> dict:
    return actions.overview(db)


@router.get("/posts")
def posts(status: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict:
    if status and status not in STATUSES:
        raise HTTPException(status_code=400, detail="status không hợp lệ")
    storage = actions.runner().storage
    counts = storage.count_by_status()
    return {"items": storage.list_posts(status, limit=limit, offset=offset), "total": counts.get(status, 0) if status else sum(counts.values())}


@router.get("/own-posts")
def own_posts(limit: int = Query(30, ge=1, le=100)) -> dict:
    """Bài riêng bot tự đăng trên tài khoản (PLAN-159)."""
    return {"items": actions.runner().storage.list_own_posts(limit=limit)}


@router.get("/followups")
def followups(limit: int = Query(30, ge=1, le=100)) -> dict:
    """Người trả lời lại dưới reply của mình và bot đã trả lời / bỏ qua gì (PLAN-159)."""
    return {"items": actions.runner().storage.list_followups(limit=limit)}


@router.post("/posts/{post_id}/approve")
def approve(post_id: int, body: ApproveBody) -> dict:
    try:
        return {"post": actions.approve(post_id, body.reply)}
    except actions.ActionError as exc:
        raise _bad(exc)


@router.post("/posts/{post_id}/reject")
def reject(post_id: int) -> dict:
    try:
        return {"post": actions.reject(post_id)}
    except actions.ActionError as exc:
        raise _bad(exc)


@router.post("/posts/{post_id}/switch")
def switch(post_id: int, body: SwitchBody) -> dict:
    try:
        return {"post": actions.switch(post_id, body.variant)}
    except actions.ActionError as exc:
        raise _bad(exc)


@router.post("/toggle")
def toggle(body: ToggleBody, db: Session = Depends(get_db)) -> dict:
    try:
        return {"enabled": actions.set_enabled(db, body.enabled, by="web")}
    except actions.ActionError as exc:
        raise _bad(exc)


@router.post("/accounts/{key}")
def update_account(key: str, body: AccountBody) -> dict:
    try:
        return {"role": actions.update_account(key, body.model_dump(exclude_unset=True))}
    except actions.ActionError as exc:
        raise _bad(exc)


@router.post("/login")
def login(body: LoginBody = LoginBody(), db: Session = Depends(get_db)) -> dict:
    if body.account not in ACCOUNTS:
        raise HTTPException(status_code=404, detail=f"Không có tài khoản {body.account}")
    try:
        st = growth_session.start_login(db, account=body.account)
    except growth_session.SessionBusy as exc:
        raise _bad(exc)
    return {"login": {**st.__dict__, "ready": st.ready}}
