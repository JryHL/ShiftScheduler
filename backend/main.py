# main.py — API layer
"""HTTP boundary for the weekly schedule and employee roster.

Schedule
--------
GET   /api/weekly-schedule              → { schedule, updatedAt }
PUT   /api/weekly-schedule              → { schedule, updatedAt }
PATCH /api/weekly-schedule/{day}/{slot} → { schedule, updatedAt }

Employees
---------
GET    /api/employees                   → { employees: Employee[] }
POST   /api/employees                   → Employee            (201)
GET    /api/employees/{id}              → Employee
PUT    /api/employees/{id}              → Employee
DELETE /api/employees/{id}              → 204

GET    /api/health                      → { ok: true }

Run from this directory:
    pip install fastapi uvicorn
    uvicorn main:app --reload --port 8000
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from controller import ScheduleController, ValidationError
from repository import ScheduleRepository

DB_PATH = os.environ.get("SCHEDULE_DB_PATH", "schedule.db")

repository = ScheduleRepository(DB_PATH)
controller = ScheduleController(repository)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    repository.init_db()
    yield


app = FastAPI(title="Weekly Schedule API", version="1.1.0", lifespan=lifespan)

# Allow the Vite / Vue dev server to call the API directly.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
    ],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


# ── schemas ──────────────────────────────────────────────────────
class SchedulePayload(BaseModel):
    schedule: list[list[int]] = Field(
        ..., description="7 day-rows × 96 quarter-hour slots of employee counts"
    )


class SlotPayload(BaseModel):
    employees: int = Field(..., ge=0)


class ScheduleResponse(BaseModel):
    schedule: list[list[int]]
    updatedAt: str | None = None


class EmployeePayload(BaseModel):
    """Pydantic handles wire *types*; the controller handles shape and ranges."""

    name: str = Field(default="", max_length=200)  # controller trims to 80
    targetHours: float = Field(default=40, ge=0, le=168)
    availability: list[list[bool]] = Field(
        ..., description="7 day-rows × 96 quarter-hour availability flags"
    )


class EmployeeResponse(BaseModel):
    id: int
    name: str
    targetHours: float
    availability: list[list[bool]]


class EmployeeListResponse(BaseModel):
    employees: list[EmployeeResponse]

class GenerateAlternativesPayload(BaseModel):
    count: int = Field(default=3, ge=1, le=10)
    seeds: list[int] | None = Field(default=None)


class JobStatusResponse(BaseModel):
    jobId: str
    status: str                     # 'queued' | 'running' | 'done' | 'error'
    alternativeIds: list[int]
    error: str | None = None
    startedAt: str | None = None
    finishedAt: str | None = None


class AlternativeSummaryResponse(BaseModel):
    id: int
    seed: int
    loss: float
    staffingInsufficiencies: int
    staffInsufficientHrs: float
    staffOverages: float
    createdAt: str


class AlternativeDetailResponse(AlternativeSummaryResponse):
    scheduleData: dict


def _alternative_summary(r) -> AlternativeSummaryResponse:
    return AlternativeSummaryResponse(
        id=r.id,
        seed=r.seed,
        loss=r.loss,
        staffingInsufficiencies=r.staffing_insufficiencies,
        staffInsufficientHrs=r.staff_insufficient_hrs,
        staffOverages=r.staff_overages,
        createdAt=r.created_at,
    )


def _schedule_response(result) -> ScheduleResponse:
    return ScheduleResponse(schedule=result.schedule, updatedAt=result.updated_at)


def _employee_response(result) -> EmployeeResponse:
    return EmployeeResponse(
        id=result.id,
        name=result.name,
        targetHours=result.target_hours,
        availability=result.availability,
    )

@asynccontextmanager
async def lifespan(_app: FastAPI):
    repository.init_db()
    yield
    controller.shutdown()

# ── error handling ───────────────────────────────────────────────
@app.exception_handler(ValidationError)
async def _validation_handler(_request: Request, exc: ValidationError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


# ── routes: health ───────────────────────────────────────────────
@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


# ── routes: schedule ─────────────────────────────────────────────
@app.get("/api/weekly-schedule", response_model=ScheduleResponse)
def get_schedule() -> ScheduleResponse:
    return _schedule_response(controller.get_schedule())


@app.put("/api/weekly-schedule", response_model=ScheduleResponse)
def put_schedule(payload: SchedulePayload) -> ScheduleResponse:
    return _schedule_response(controller.save_schedule(payload.schedule))


@app.patch("/api/weekly-schedule/{day}/{slot}", response_model=ScheduleResponse)
def patch_slot(day: int, slot: int, payload: SlotPayload) -> ScheduleResponse:
    return _schedule_response(controller.update_slot(day, slot, payload.employees))


# ── routes: employees ────────────────────────────────────────────
@app.get("/api/employees", response_model=EmployeeListResponse)
def list_employees() -> EmployeeListResponse:
    result = controller.list_employees()
    return EmployeeListResponse(
        employees=[_employee_response(e) for e in result.employees]
    )


@app.post("/api/employees", response_model=EmployeeResponse, status_code=201)
def create_employee(payload: EmployeePayload) -> EmployeeResponse:
    return _employee_response(controller.create_employee(payload.model_dump()))


@app.get("/api/employees/{employee_id}", response_model=EmployeeResponse)
def get_employee(employee_id: int) -> EmployeeResponse:
    result = controller.get_employee(employee_id)
    if result is None:
        return JSONResponse(status_code=404, content={"detail": "Employee not found"})
    return _employee_response(result)


@app.put("/api/employees/{employee_id}", response_model=EmployeeResponse)
def update_employee(employee_id: int, payload: EmployeePayload) -> EmployeeResponse:
    result = controller.update_employee(employee_id, payload.model_dump())
    if result is None:
        return JSONResponse(status_code=404, content={"detail": "Employee not found"})
    return _employee_response(result)


@app.delete("/api/employees/{employee_id}", status_code=204)
def delete_employee(employee_id: int) -> Response:
    if not controller.delete_employee(employee_id):
        return JSONResponse(status_code=404, content={"detail": "Employee not found"})
    return Response(status_code=204)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)

# ── routes: schedule alternatives ────────────────────────────────
@app.post("/api/schedule-alternatives/generate", status_code=202)
def generate_alternatives(payload: GenerateAlternativesPayload) -> dict:
    """Kick off generation. Poll the returned job id for completion."""
    try:
        job_id = controller.generate_alternatives(payload.count, payload.seeds)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"jobId": job_id}


@app.get(
    "/api/schedule-alternatives/jobs/{job_id}",
    response_model=JobStatusResponse,
)
def get_generation_job(job_id: str) -> JobStatusResponse:
    job = controller.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return JobStatusResponse(
        jobId=job.id,
        status=job.status,
        alternativeIds=job.alternative_ids,
        error=job.error,
        startedAt=job.started_at,
        finishedAt=job.finished_at,
    )


@app.get(
    "/api/schedule-alternatives",
    response_model=list[AlternativeSummaryResponse],
)
def list_alternatives() -> list[AlternativeSummaryResponse]:
    return [_alternative_summary(r) for r in controller.list_alternatives()]


@app.get(
    "/api/schedule-alternatives/{alternative_id}",
    response_model=AlternativeDetailResponse,
)
def get_alternative(alternative_id: int) -> AlternativeDetailResponse:
    result = controller.get_alternative(alternative_id)
    if result is None:
        raise HTTPException(status_code=404, detail="alternative not found")
    summary = _alternative_summary(result)
    return AlternativeDetailResponse(
        **summary.model_dump(), scheduleData=result.schedule_data
    )


@app.delete("/api/schedule-alternatives/{alternative_id}", status_code=204)
def delete_alternative(alternative_id: int) -> Response:
    if not controller.delete_alternative(alternative_id):
        raise HTTPException(status_code=404, detail="alternative not found")
    return Response(status_code=204)
