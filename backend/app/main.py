from contextlib import asynccontextmanager
import os
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from typing import Optional
from . import orchestrator as O, shortage, kpi, sources, assistant, scenarios
from . import data
from .data import PARTS, DEALERS, TRANSFER, INTERCHANGE, DAY_END
from .parts import avail
from .api.routes.read import router as read_api_router
from .api.routes.simulator import (
    background_simulator,
    router as simulator_router,
)
from .db.connection import (
    DatabaseUnavailableError,
    shutdown_database,
    test_connection,
)
from .db.repositories.recovery import ReservationConflict
from .schemas.read import ApiErrorResponse, ValidationErrorDetail
from .services.errors import ResourceNotFound


@asynccontextmanager
async def lifespan(_: FastAPI):
    from . import orchestrator, data as _data
    orchestrator.restore_persisted()
    orchestrator.warm_recovery()
    orchestrator.warm_utilization([d for d in _data.DEALERS if d.startswith("D")])
    try:
        yield
    finally:
        background_simulator.shutdown()
        shutdown_database()

app = FastAPI(title="AutoFlowAI", lifespan=lifespan)
app.include_router(read_api_router)
app.include_router(simulator_router)


@app.exception_handler(RequestValidationError)
async def request_validation_error(
    _: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    errors = [
        ValidationErrorDetail(
            loc=list(error["loc"]),
            msg=error["msg"],
            type=error["type"],
        )
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=jsonable_encoder(
            ApiErrorResponse(detail=errors, code="validation_error")
        ),
    )


@app.exception_handler(ResourceNotFound)
async def resource_not_found(_: Request, exc: ResourceNotFound) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content=jsonable_encoder(
            ApiErrorResponse(detail=str(exc), code="not_found")
        ),
    )


@app.exception_handler(SQLAlchemyError)
async def database_error(_: Request, __: SQLAlchemyError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content=jsonable_encoder(
            ApiErrorResponse(
                detail="Database unavailable",
                code="database_unavailable",
            )
        ),
    )


@app.exception_handler(DatabaseUnavailableError)
async def database_unavailable(
    _: Request,
    __: DatabaseUnavailableError,
) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content=jsonable_encoder(
            ApiErrorResponse(
                detail="Database unavailable",
                code="database_unavailable",
            )
        ),
    )


@app.exception_handler(O.RecoveryPersistenceError)
async def recovery_persistence_error(
    _: Request,
    exc: O.RecoveryPersistenceError,
) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content=jsonable_encoder(
            ApiErrorResponse(
                detail=str(exc),
                code="recovery_persistence_failed",
            )
        ),
    )


@app.middleware("http")
async def no_cache(request, call_next):
    resp = await call_next(request)
    if not request.url.path.startswith("/api"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/health/db")
def database_health():
    try:
        test_connection()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ok", "database": "reachable"}


class Plan(BaseModel):
    weights: Optional[dict] = None


class Approve(BaseModel):
    policy: str
    weights: Optional[dict] = None


class Disrupt(BaseModel):
    kind: str
    dealer: Optional[str] = None
    part: Optional[str] = None
    minutes: Optional[int] = 180
    tech: Optional[str] = None
    from_: Optional[int] = None


def _ser(o):
    if isinstance(o, dict):
        return {(f"{k[0]}|{k[1]}" if isinstance(k, tuple) else k): _ser(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_ser(x) for x in o]
    return o


class Reset(BaseModel):
    source: Optional[str] = None   # demo | dataset | db
    day: Optional[int] = None
    dealer: Optional[str] = None   # the dealer to plan (default: the one already loaded)


@app.get("/api/source")
def source():
    """Which data recovery is planning on: demo, dataset CSVs or PostgreSQL, the dealer and the day."""
    return {**sources.ACTIVE, "live_sync_seconds": O.LIVE_SYNC_S}


@app.get("/api/state")
def state():
    O.sync_live()
    s = O.STATE
    cur, ready, det = O.current_schedule()
    inv = [{"dealer": d, "dealer_name": DEALERS[d]["name"], "part": p, "name": PARTS[p]["name"], **r,
            "available": avail(s["inv"], d, p)} for (d, p), r in sorted(s["inv"].items())]
    status = {}
    for r in s["ros"]:
        i = r["id"]
        status[i] = ("recovering" if s["approved"] and i in det["blocked"] else "blocked" if i in det["blocked"] else "ready")
    return _ser({"ros": s["ros"], "techs": s["techs"], "bays": s["bays"], "inventory": inv, "shortages": det,
                 "status": status, "approved": s["approved"], "schedule": s["schedule"] or cur["schedule"],
                 "schedule_is_recovery": bool(s["schedule"]), "pre_recovery_schedule": cur["schedule"],
                 "events": s["events"], "audit": s.get("audit", []), "history": s["history"], "pending": bool(s.get("pending")),
                 "dealers": DEALERS, "transfer": TRANSFER, "home": data.HOME, "day_end": DAY_END,
                 "interchange": INTERCHANGE, "parts": PARTS, "source": sources.ACTIVE,
                 "replan_needed": bool(s.get("replan_needed")),
                 "kpis": kpi.compute(s["schedule"] or cur["schedule"], s["ros"], s["techs"], s["bays"],
                                     (s["approved"] or {}).get("ready", ready), 0, 0, det["blocked"])})


@app.post("/api/recovery/plan")
def plan(body: Plan = Plan()):
    try:
        for p in O.sourcing.POLICIES:
            O.check_policy(p, body.weights)
        O.sync_live()
        return _ser(O.recovery(body.weights))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/api/recovery/approve")
def approve(body: Approve):
    try:
        _, durability = O.approve_with_durability(body.policy, body.weights)
    except ReservationConflict as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"ok": True, "durability": durability}


@app.post("/api/disruption")
def disruption(body: Disrupt):
    try:
        return _ser(O.disrupt(body.kind, {"dealer": body.dealer, "part": body.part, "minutes": body.minutes,
                                          "tech": body.tech, "from": body.from_ or 0}))
    except (ValueError, StopIteration) as e:
        raise HTTPException(409, str(e) or "the approved plan has no matching transfer")


@app.post("/api/disruption/approve")
def approve_pending():
    try:
        _, durability = O.approve_pending_with_durability()
    except ReservationConflict as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"ok": True, "durability": durability}


@app.post("/api/disruption/dismiss")
def dismiss_pending():
    try:
        O.dismiss_pending()
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"ok": True}


@app.get("/api/recovery/history")
def recovery_history():
    return O.recovery_history()


class Ask(BaseModel):
    question: str
    history: list[dict] = []


@app.get("/api/assistant")
def assistant_info():
    return {"mode": "llm" if assistant.llm_available() else "offline", "model": assistant.model_name() if assistant.llm_available() else None, "provider": assistant.provider(),
            "tools": [t["name"] for t in assistant.tool_specs()]}


@app.post("/api/assistant")
def assistant_ask(body: Ask):
    try:
        return _ser(assistant.ask(body.question, body.history[-12:]))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/api/scenarios")
def scenario_list():
    return scenarios.listing()


@app.post("/api/scenarios/{sid}/run")
def scenario_run(sid: str):
    """Reset today's floor and run one scripted demo scenario through the real planner, with independent checks."""
    try:
        return _ser(scenarios.run_scenario(sid))
    except KeyError:
        raise HTTPException(404, f"unknown scenario '{sid}'")
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.get("/api/network")
def network():
    return O.network_overview()


@app.post("/api/reset")
def reset(body: Optional[Reset] = None):
    try:
        explicit_reset = body is None or all(
            value is None for value in (body.source, body.day, body.dealer)
        )
        O.reset(
            body.source if body else None,
            body.day if body else None,
            body.dealer if body else None,
            supersede_current=explicit_reset,
        )
    except ValueError as e:
        raise HTTPException(409, str(e))
    O.warm_recovery()
    return {"ok": True, "source": sources.ACTIVE}


# The React app (frontend/) runs on Vite at http://localhost:5173 and proxies /api here; that is the one address to
# use. Opening the backend's own root sends you there. The original recovery screens stay at /legacy.
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")
CLASSIC = Path(__file__).resolve().parents[2] / "frontend" / "classic"
app.mount("/classic", StaticFiles(directory=CLASSIC), name="classic")


@app.get("/legacy")
def legacy():
    return FileResponse(CLASSIC / "index.html")


@app.get("/", include_in_schema=False)
def index():
    return RedirectResponse(FRONTEND_URL)
