from importlib.util import find_spec

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from apps.api.academic_routes import router as academic_router
from apps.api.agent import router as agent_router
from apps.api.capacity_routes import router as capacity_router
from apps.api.catalogue_routes import router as catalogue_router
from apps.api.freshman_routes import router as freshman_router
from apps.api.mileage_routes import router as mileage_router
from apps.api.mileage_strategy_routes import router as mileage_strategy_router
from apps.api.personal_roadmap_routes import router as personal_roadmap_router
from apps.api.personal_timetable_routes import router as personal_timetable_router
from apps.api.planning_routes import router as planning_router
from apps.api.review_routes import router as review_router
from apps.api.student_import_csv import ImportFileError
from apps.api.student_routes import error, router
from apps.api.student_session import router as session_router
from apps.api.student_store import StoreError, StudentStore

app = FastAPI(title="Yonsei AI Planner")
app.include_router(router)
app.include_router(session_router)
app.include_router(academic_router)
app.include_router(agent_router)
app.include_router(planning_router)
app.include_router(catalogue_router)
app.include_router(capacity_router)
app.include_router(mileage_router)
app.include_router(mileage_strategy_router)
app.include_router(freshman_router)
app.include_router(personal_roadmap_router)
app.include_router(personal_timetable_router)
app.include_router(review_router)


@app.exception_handler(StoreError)
def store_error(_request: Request, exc: StoreError):
    return error(exc.status, exc.code)


@app.exception_handler(ImportFileError)
def import_error(_request: Request, exc: ImportFileError):
    return error(422, str(exc))


@app.exception_handler(RequestValidationError)
def validation_error(_request: Request, _exc: RequestValidationError):
    return error(422, "invalid_request")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "api"}


@app.get("/ready")
def readiness() -> JSONResponse:
    try:
        catalogue = StudentStore().request("POST", "/rest/v1/rpc/query_yonsei_mileage_batch",
                                           data={"requested_courses": ["ECO1101"]})
    except StoreError:
        catalogue = None
    ready = bool(catalogue and find_spec("ortools"))
    return JSONResponse({"status": "ready" if ready else "unavailable"}, status_code=200 if ready else 503,
                        headers={"Cache-Control": "no-store"})
