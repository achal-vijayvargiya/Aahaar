"""Doctor-scoped access helpers for client data."""
from __future__ import annotations

import json
from typing import Any, Callable, Optional
from uuid import UUID

from fastapi import HTTPException, Request, status
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.database import get_db
from app.platform.api.auth.auth import get_current_user
from app.platform.data.models.platform_assessment import PlatformAssessment
from app.platform.data.models.platform_client import PlatformClient
from app.platform.data.models.platform_diet_plan import PlatformDietPlan
from app.platform.data.models.platform_intake import PlatformIntake
from app.platform.data.models.platform_monitoring_record import PlatformMonitoringRecord
from app.platform.data.models.platform_user import PlatformUser


def user_can_access_client(user: PlatformUser, client: Optional[PlatformClient]) -> bool:
    if client is None:
        return False
    if user.is_superuser:
        return True
    return client.doctor_id is not None and client.doctor_id == user.id


def require_owned_client(db: Session, user: PlatformUser, client_id: UUID) -> PlatformClient:
    client = db.query(PlatformClient).filter(PlatformClient.id == client_id).first()
    if not user_can_access_client(user, client):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    return client


def _parse_uuid(value: Any) -> Optional[UUID]:
    if value is None or value == "":
        return None
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        return None


def _open_db(request: Request):
    factory = request.app.dependency_overrides.get(get_db, get_db)
    generator = factory()
    db = next(generator)
    return db, generator


def _close_db(generator) -> None:
    try:
        next(generator)
    except StopIteration:
        pass


def _current_user_from_request(request: Request, db: Session) -> PlatformUser:
    auth_header = request.headers.get("Authorization") or ""
    if not auth_header.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = auth_header.split(" ", 1)[1].strip()
    user = get_current_user(token=token, db=db)
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return user


async def _json_body(request: Request) -> dict:
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" not in content_type:
        return {}
    raw = await request.body()
    if not raw:
        return {}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _collect_ids(request: Request, body: dict) -> dict[str, UUID]:
    ids: dict[str, UUID] = {}
    sources = {**request.path_params, **body}
    for key in ("client_id", "assessment_id", "plan_id", "intake_id", "record_id"):
        parsed = _parse_uuid(sources.get(key))
        if parsed:
            ids[key] = parsed
    return ids


def enforce_request_scope(request: Request, db: Session, user: PlatformUser, body: dict) -> None:
    ids = _collect_ids(request, body)

    if "client_id" in ids:
        require_owned_client(db, user, ids["client_id"])

    if "assessment_id" in ids:
        assessment = db.query(PlatformAssessment).filter(PlatformAssessment.id == ids["assessment_id"]).first()
        if assessment is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found")
        require_owned_client(db, user, assessment.client_id)

    if "intake_id" in ids:
        intake = db.query(PlatformIntake).filter(PlatformIntake.id == ids["intake_id"]).first()
        if intake is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intake not found")
        require_owned_client(db, user, intake.client_id)

    if "plan_id" in ids:
        plan = db.query(PlatformDietPlan).filter(PlatformDietPlan.id == ids["plan_id"]).first()
        if plan is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found")
        require_owned_client(db, user, plan.client_id)

    if "record_id" in ids:
        record = db.query(PlatformMonitoringRecord).filter(PlatformMonitoringRecord.id == ids["record_id"]).first()
        if record is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")
        require_owned_client(db, user, record.client_id)


class DoctorScopedRoute(APIRoute):
    """Require a logged-in doctor and hide other doctors' client records."""

    def get_route_handler(self) -> Callable:
        original_handler = super().get_route_handler()

        async def scoped_handler(request: Request) -> Response:
            db, generator = _open_db(request)
            try:
                user = _current_user_from_request(request, db)
                body = await _json_body(request)
                enforce_request_scope(request, db, user, body)
            finally:
                _close_db(generator)
            return await original_handler(request)

        return scoped_handler
