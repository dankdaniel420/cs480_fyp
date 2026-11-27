"""
Proxies to the backend services, so the browser reaches them through the
gateway's single origin and the gateway's auth, and never needs a service
address or CORS.

Reads are one GET pass-through per service. Writes are never passed through:
each is a route declared here with its own permission, so a new backend endpoint
is never exposed by accident. A write forwards the caller's own bearer token,
so the service (the judge, or monitoring) verifies the user again and takes the
actor from the signed claims, and every outcome lands in the audit log.
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import audit, config, security
from app.db import get_db
from app.models import Notification, User
from app.permissions import ROLE_PERMISSIONS, permissions_for

logger = logging.getLogger(__name__)


def _unavailable(tag: str) -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"{tag.title()} service unavailable")


def proxy_router(*, prefix: str, base_url: str, tag: str, permission: str = "monitoring:read") -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag], dependencies=[Depends(security.require_permission(permission))])

    # ponytail: one pass-through for every GET the service already defines,
    # rather than each endpoint restated here.
    @router.get("/{path:path}")
    async def proxy(path: str, request: Request) -> Response:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                upstream = await client.get(f"{base_url.rstrip('/')}/{path}", params=request.query_params)
        except httpx.HTTPError as exc:
            raise _unavailable(tag) from exc
        return Response(
            content=upstream.content,
            status_code=upstream.status_code,
            media_type=upstream.headers.get("content-type"),
        )

    return router


judge_router = proxy_router(prefix="/api/judge", base_url=config.JUDGE_URL, tag="judge")
data_router = proxy_router(prefix="/api/data", base_url=config.DATA_URL, tag="data")
rca_router = proxy_router(prefix="/api/rca", base_url=config.RCA_URL, tag="rca")
monitoring_router = proxy_router(
    prefix="/api/monitoring", base_url=config.MONITORING_URL, tag="monitoring", permission="models:view"
)


async def _forward(
    request: Request,
    db: Session,
    claims: dict,
    *,
    method: str,
    path: str,
    action: str,
    target_type: str,
    target_id: str,
    detail: dict | None = None,
    base_url: str = config.JUDGE_URL,
    tag: str = "judge",
    content: bytes | None = None,
) -> Response:
    """Send one write to the service (the judge unless said otherwise) as the caller, then audit how it went."""
    headers = {
        "Authorization": request.headers["Authorization"],
        audit.REQUEST_ID_HEADER: audit.request_id(request),
    }
    # `content`: a body the route built itself, instead of the browser's.
    body = await request.body() if content is None else content
    if body:
        headers["Content-Type"] = "application/json"
    upstream = None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            upstream = await client.request(method, f"{base_url.rstrip('/')}{path}", content=body, headers=headers)
    except httpx.HTTPError as exc:
        logger.warning("%s unreachable for %s: %s", tag.title(), action, exc)
    status_code = upstream.status_code if upstream is not None else 503
    outcome = "success" if 200 <= status_code < 300 else "denied" if status_code in (401, 403) else "failed"

    try:
        audit.record(
            db,
            request,
            action=action,
            outcome=outcome,
            actor=claims,
            target_type=target_type,
            target_id=target_id,
            detail={**(detail or {}), "status": status_code},
        )
    except Exception:
        # The service stamps the actor on its own records, so the action stays
        # attributable; a lost audit row must not fail the user's action.
        db.rollback()
        logger.exception("Audit insert failed for %s on %s %s", action, target_type, target_id)

    if upstream is None:
        raise _unavailable(tag)
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type"),
    )


# Demo incident injector. Two explicit routes, never a pass-through: the
# incoming service also serves ingestion paths that must not be reachable from
# the browser. Mounted in main.py only when DEMO_MODE is on.
demo_router = APIRouter(prefix="/api/demo", tags=["demo"])
# Any signed-in user may inject: every role holds monitoring:read.
demo_access = security.require_permission("monitoring:read")


@demo_router.post("/inject")
async def inject_incident(request: Request, claims: dict = Depends(demo_access), db: Session = Depends(get_db)) -> Response:
    body = await _json_body(request)
    return await _forward(
        request,
        db,
        claims,
        method="POST",
        path="/inject",
        action="demo.inject",
        target_type="host",
        target_id=str(body.get("host") or "unknown"),
        detail={"scenario": body.get("scenario")},
        base_url=config.INCOMING_URL,
        tag="incoming",
    )


@demo_router.get("/injections", dependencies=[Depends(demo_access)])
async def list_injections() -> Response:
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            upstream = await client.get(f"{config.INCOMING_URL.rstrip('/')}/injections")
    except httpx.HTTPError as exc:
        raise _unavailable("incoming") from exc
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type"),
    )


@demo_router.get("/scores/{host}", dependencies=[Depends(demo_access)])
async def host_scores(host: str, since: str | None = None, until: str | None = None) -> Response:
    # ponytail: one bounded GET, not a pass-through: only the window reaches detection.
    params = {key: value for key, value in (("since", since), ("until", until)) if value is not None}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            upstream = await client.get(f"{config.DETECTION_URL.rstrip('/')}/scores/{quote(host, safe='')}", params=params)
    except httpx.HTTPError as exc:
        raise _unavailable("detection") from exc
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type"),
    )


async def _relay(method: str, url: str, tag: str, timeout: float = 10.0) -> Response:
    """One call to a demo backend, its reply passed through; 503 when it can't be reached."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            upstream = await client.request(method, url)
    except httpx.HTTPError as exc:
        raise _unavailable(tag) from exc
    return Response(content=upstream.content, status_code=upstream.status_code, media_type=upstream.headers.get("content-type"))


@demo_router.get("/scenarios", dependencies=[Depends(demo_access)])
async def list_scenarios() -> Response:
    """Real breaches the forecast predicted hours ahead, and where the replay is."""
    return await _relay("GET", f"{config.INCOMING_URL.rstrip('/')}/demo/scenarios", "incoming")


@demo_router.post("/scenarios/{scenario_id}/start")
async def start_scenario(
    scenario_id: str, request: Request, claims: dict = Depends(demo_access), db: Session = Depends(get_db)
) -> Response:
    return await _forward(
        request,
        db,
        claims,
        method="POST",
        path=f"/demo/scenarios/{quote(scenario_id, safe='')}/start",
        action="demo.scenario",
        target_type="scenario",
        target_id=scenario_id,
        base_url=config.INCOMING_URL,
        tag="incoming",
    )


@demo_router.post("/advance", dependencies=[Depends(demo_access)])
async def advance_replay() -> Response:
    """
    Pull the next replay slice through ingestion now. The scenario page calls this
    every 30 s, so a run-up plays in minutes even where the scheduled pull is slow
    (Azure's job runs every 5 min). Not audited: it changes nothing a schedule wouldn't.
    """
    return await _relay("POST", f"{config.INGESTION_URL.rstrip('/')}/ingest", "ingestion", timeout=120.0)


async def _reset_store(client: httpx.AsyncClient, url: str, headers: dict, body: dict | None = None) -> dict:
    """One store's reset: its reply, or {"error": ...} so the others still run."""
    try:
        resp = await client.post(f"{url.rstrip('/')}/demo/reset", headers=headers, json=body or {})
    except httpx.HTTPError as exc:
        return {"error": str(exc) or type(exc).__name__}
    if resp.status_code != 200:
        return {"error": str(resp.status_code)}
    try:
        return resp.json()
    except ValueError:
        return {"error": "invalid response"}


@demo_router.post("/reset")
async def reset_demo(request: Request, claims: dict = Depends(demo_access), db: Session = Depends(get_db)) -> dict:
    """Hide what the injector produced, store by store. Never deletes; idempotent, so run it again after a failure."""
    headers = {"Authorization": request.headers["Authorization"], audit.REQUEST_ID_HEADER: audit.request_id(request)}
    stores: dict[str, dict] = {}
    async with httpx.AsyncClient(timeout=30.0) as client:
        for name, url in (
            ("incoming", config.INCOMING_URL),
            ("ingestion", config.INGESTION_URL),
            ("data", config.DATA_URL),
            ("detection", config.DETECTION_URL),
            ("forecasting", config.FORECASTING_URL),
            ("judge", config.JUDGE_URL),
        ):
            stores[name] = await _reset_store(client, url, headers)
        verdict_ids = [str(v) for v in stores["judge"].get("verdict_ids") or []]
        stores["rca"] = (
            await _reset_store(client, config.RCA_URL, headers, {"alert_ids": verdict_ids}) if verdict_ids else {"hidden": 0}
        )

    hidden = 0
    if verdict_ids:
        hidden = db.execute(
            update(Notification)
            .where(Notification.subject_id.in_(verdict_ids), Notification.hidden_at.is_(None))
            .values(hidden_at=datetime.now(timezone.utc))
        ).rowcount
        db.commit()
    stores["notifications"] = {"hidden": hidden}

    failed = any("error" in s for s in stores.values())
    audit.record(
        db,
        request,
        action="demo.reset",
        outcome="failed" if failed else "success",
        actor=claims,
        target_type="demo",
        target_id="all",
        detail=stores,
    )
    return {"status": "failed" if failed else "done", "stores": stores}


judge_writes = APIRouter(prefix="/api/judge", tags=["judge"])
acknowledge = security.require_permission("alerts:acknowledge")
give_feedback = security.require_permission("alerts:feedback")
write_thresholds = security.require_permission("thresholds:write")


async def _json_body(request: Request) -> dict:
    try:
        body = await request.json() if await request.body() else {}
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Body must be JSON") from exc
    return body if isinstance(body, dict) else {}


@judge_writes.post("/verdicts/{verdict_id}/acknowledgement")
async def acknowledge_verdict(
    verdict_id: uuid.UUID, request: Request, claims: dict = Depends(acknowledge), db: Session = Depends(get_db)
) -> Response:
    note = (await _json_body(request)).get("note")
    return await _forward(
        request,
        db,
        claims,
        method="POST",
        path=f"/verdicts/{verdict_id}/acknowledgement",
        action="alert.acknowledge",
        target_type="verdict",
        target_id=str(verdict_id),
        detail={"note": note} if note else None,
    )


@judge_writes.delete("/verdicts/{verdict_id}/acknowledgement")
async def unacknowledge_verdict(
    verdict_id: uuid.UUID, request: Request, claims: dict = Depends(acknowledge), db: Session = Depends(get_db)
) -> Response:
    return await _forward(
        request,
        db,
        claims,
        method="DELETE",
        path=f"/verdicts/{verdict_id}/acknowledgement",
        action="alert.unacknowledge",
        target_type="verdict",
        target_id=str(verdict_id),
    )


@judge_writes.post("/incidents/{incident_id}/comments")
async def comment_on_incident(
    incident_id: uuid.UUID, request: Request, claims: dict = Depends(acknowledge), db: Session = Depends(get_db)
) -> Response:
    text = (await _json_body(request)).get("text")
    return await _forward(
        request,
        db,
        claims,
        method="POST",
        path=f"/incidents/{incident_id}/comments",
        action="incident.comment",
        target_type="incident",
        target_id=str(incident_id),
        detail={"text": text},
    )


@judge_writes.post("/incidents/{incident_id}/resolution")
async def resolve_incident(
    incident_id: uuid.UUID, request: Request, claims: dict = Depends(acknowledge), db: Session = Depends(get_db)
) -> Response:
    note = (await _json_body(request)).get("note")
    return await _forward(
        request,
        db,
        claims,
        method="POST",
        path=f"/incidents/{incident_id}/resolution",
        action="incident.resolve",
        target_type="incident",
        target_id=str(incident_id),
        detail={"note": note} if note else None,
    )


# Declared here, before the judge's GET pass-through, which would otherwise send it to the judge.
@judge_writes.get("/assignees")
def list_assignees(_: dict = Depends(acknowledge), db: Session = Depends(get_db)) -> list[dict]:
    """Who an incident can be handed to: active users whose role holds alerts:acknowledge."""
    roles = [role for role, perms in ROLE_PERMISSIONS.items() if "alerts:acknowledge" in perms]
    users = db.scalars(select(User).where(User.is_active, User.role.in_(roles)).order_by(User.name)).all()
    return [{"id": str(u.id), "name": u.name, "username": u.username, "role": u.role} for u in users]


@judge_writes.put("/incidents/{incident_id}/assignment")
async def assign_incident(
    incident_id: uuid.UUID, request: Request, claims: dict = Depends(acknowledge), db: Session = Depends(get_db)
) -> Response:
    body = await _json_body(request)
    try:
        assignee = db.get(User, uuid.UUID(str(body.get("assignee_id"))))
    except ValueError:
        assignee = None
    # The name comes from our users table, never from the browser.
    if assignee is None or not assignee.is_active or "alerts:acknowledge" not in permissions_for(assignee.role):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Assignee must be an active operator or admin")
    detail = {"assignee_id": str(assignee.id), "assignee_name": assignee.name, "note": body.get("note")}
    return await _forward(
        request,
        db,
        claims,
        method="PUT",
        path=f"/incidents/{incident_id}/assignment",
        action="incident.assign",
        target_type="incident",
        target_id=str(incident_id),
        detail=detail,
        content=json.dumps(detail).encode(),
    )


@judge_writes.post("/incidents/{incident_id}/reopening")
async def reopen_incident(
    incident_id: uuid.UUID, request: Request, claims: dict = Depends(acknowledge), db: Session = Depends(get_db)
) -> Response:
    reason = (await _json_body(request)).get("reason")
    return await _forward(
        request,
        db,
        claims,
        method="POST",
        path=f"/incidents/{incident_id}/reopening",
        action="incident.reopen",
        target_type="incident",
        target_id=str(incident_id),
        detail={"reason": reason} if reason else None,
    )


@judge_writes.put("/incidents/{incident_id}/snooze")
async def snooze_incident(
    incident_id: uuid.UUID, request: Request, claims: dict = Depends(acknowledge), db: Session = Depends(get_db)
) -> Response:
    body = await _json_body(request)
    return await _forward(
        request,
        db,
        claims,
        method="PUT",
        path=f"/incidents/{incident_id}/snooze",
        action="incident.snooze",
        target_type="incident",
        target_id=str(incident_id),
        detail={"hours": body.get("hours"), "reason": body.get("reason")},
    )


@judge_writes.delete("/incidents/{incident_id}/snooze")
async def end_snooze(
    incident_id: uuid.UUID, request: Request, claims: dict = Depends(acknowledge), db: Session = Depends(get_db)
) -> Response:
    return await _forward(
        request,
        db,
        claims,
        method="DELETE",
        path=f"/incidents/{incident_id}/snooze",
        action="incident.unsnooze",
        target_type="incident",
        target_id=str(incident_id),
    )


@judge_writes.post("/handovers")
async def create_handover(request: Request, claims: dict = Depends(acknowledge), db: Session = Depends(get_db)) -> Response:
    note = (await _json_body(request)).get("note")
    return await _forward(
        request,
        db,
        claims,
        method="POST",
        path="/handovers",
        action="handover.create",
        target_type="handover",
        target_id="shift",
        detail={"note": note},
    )


@judge_writes.post("/verdicts/{verdict_id}/feedback")
async def label_verdict(
    verdict_id: uuid.UUID, request: Request, claims: dict = Depends(give_feedback), db: Session = Depends(get_db)
) -> Response:
    body = await _json_body(request)
    return await _forward(
        request,
        db,
        claims,
        method="POST",
        path=f"/verdicts/{verdict_id}/feedback",
        action="alert.feedback",
        target_type="verdict",
        target_id=str(verdict_id),
        detail={key: body[key] for key in ("label", "note", "basis") if body.get(key)},
    )


@judge_writes.put("/policy")
async def update_policy(request: Request, claims: dict = Depends(write_thresholds), db: Session = Depends(get_db)) -> Response:
    body = await _json_body(request)
    # Best effort: the judge's own history is the authoritative before/after.
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            before = (await client.get(f"{config.JUDGE_URL.rstrip('/')}/policy")).json().get("policy")
    except (httpx.HTTPError, ValueError, AttributeError):
        before = None
    after = {key: body[key] for key in ("confirm_threshold", "host_overrides") if key in body}
    return await _forward(
        request,
        db,
        claims,
        method="PUT",
        path="/policy",
        action="threshold.update",
        target_type="policy",
        target_id="judge",
        detail={
            "before": before,
            "after": after,
            "reason": body.get("reason"),
            "expected_version": body.get("expected_version"),
        },
    )


# Rating an RCA right or wrong: the RCA service verifies the user again and
# stores it; the gateway checks the permission and audits (HLD rca-feedback §4.2).
rca_writes = APIRouter(prefix="/api/rca", tags=["rca"])


@rca_writes.put("/rca/{rca_id}/rating")
async def rate_rca(
    rca_id: uuid.UUID, request: Request, claims: dict = Depends(give_feedback), db: Session = Depends(get_db)
) -> Response:
    body = await _json_body(request)
    return await _forward(
        request,
        db,
        claims,
        method="PUT",
        path=f"/rca/{rca_id}/rating",
        action="rca.rate",
        target_type="rca",
        target_id=str(rca_id),
        detail={key: body[key] for key in ("rating", "correct_cause", "note") if body.get(key)},
        base_url=config.RCA_URL,
        tag="rca",
    )


monitoring_writes = APIRouter(prefix="/api/monitoring", tags=["monitoring"])
retrain_models = security.require_permission("models:retrain")


@monitoring_writes.post("/models/retrain")
async def retrain_model(request: Request, claims: dict = Depends(retrain_models), db: Session = Depends(get_db)) -> Response:
    return await _forward(
        request,
        db,
        claims,
        method="POST",
        path="/models/retrain",
        action="model.retrain",
        target_type="model",
        target_id="moe",
        base_url=config.MONITORING_URL,
        tag="monitoring",
    )


@monitoring_writes.post("/models/{version}/promote")
async def promote_model(
    version: str, request: Request, claims: dict = Depends(retrain_models), db: Session = Depends(get_db)
) -> Response:
    reason = (await _json_body(request)).get("reason")  # monitoring enforces it; the audit keeps it
    return await _forward(
        request,
        db,
        claims,
        method="POST",
        path=f"/models/{version}/promote",
        action="model.promote",
        target_type="model",
        target_id=version,
        detail={"reason": reason} if reason else None,
        base_url=config.MONITORING_URL,
        tag="monitoring",
    )
