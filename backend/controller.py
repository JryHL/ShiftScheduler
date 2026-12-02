# controller.py — controller / service layer
"""Business rules for the weekly schedule and the employee roster.

Responsibilities:
  * validate and normalize incoming payloads (shape, types, ranges)
  * orchestrate repository calls
  * return a transport-agnostic result the API layer can serialize

The API layer never validates domain data; the repository never decides policy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
import json
import random
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta

import numpy as np

from scheduler import create_optimized_schedule, get_loss

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

DAYS = 7
SLOTS = 96

DEFAULT_MAX_EMPLOYEES = 99
MAX_TARGET_HOURS = 168.0
MAX_NAME_LENGTH = 80
HOURS_QUANTUM = 0.25  # target hours snap to the 15-minute grid
MAX_ALTERNATIVES_PER_JOB = 10
JOB_TTL = timedelta(hours=1)

class ValidationError(ValueError):
    """Payload failed validation. The API maps this to HTTP 422."""


class InvalidScheduleError(ValidationError):
    pass


class InvalidEmployeeError(ValidationError):
    pass


# ── result types ─────────────────────────────────────────────────
@dataclass(frozen=True)
class ScheduleResult:
    schedule: list[list[int]]
    updated_at: str | None = None


@dataclass(frozen=True)
class EmployeeResult:
    id: int
    name: str
    target_hours: float
    availability: list[list[bool]]


@dataclass(frozen=True)
class EmployeeListResult:
    employees: list[EmployeeResult]

@dataclass(frozen=True)
class AlternativeSummary:
    id: int
    seed: int
    loss: float
    staffing_insufficiencies: int
    staff_insufficient_hrs: float
    staff_overages: float
    created_at: str


@dataclass(frozen=True)
class AlternativeDetail:
    id: int
    seed: int
    loss: float
    staffing_insufficiencies: int
    staff_insufficient_hrs: float
    staff_overages: float
    created_at: str
    schedule_data: dict


@dataclass
class GenerationJob:
    id: str
    status: str                    # 'queued' | 'running' | 'done' | 'error'
    alternative_ids: list[int] = field(default_factory=list)
    error: str | None = None
    started_at: str | None = None
    finished_at: str | None = None


class ScheduleController:
    def __init__(self, repository, max_employees: int = DEFAULT_MAX_EMPLOYEES) -> None:
        self.repo = repository
        self.max_employees = max_employees

        # Simulated annealing uses the *global* `random` module state, so only
        # one generation may run at a time. A single-worker pool enforces that
        # and also keeps CPU usage sane.
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="schedule-gen"
        )
        self._jobs: dict[str, GenerationJob] = {}
        self._jobs_lock = threading.Lock()

    # ── lifecycle ────────────────────────────────────────────────
    def shutdown(self) -> None:
        """Stop the worker. Pending jobs are discarded."""
        self._executor.shutdown(wait=False)

    # ── generation ───────────────────────────────────────────────
    def generate_alternatives(
        self, count: int = 3, seeds: list[int] | None = None
    ) -> str:
        """Kick off background generation. Returns the job id."""
        if not isinstance(count, int) or isinstance(count, bool):
            raise ValidationError("count must be an integer")
        if not 1 <= count <= MAX_ALTERNATIVES_PER_JOB:
            raise ValidationError(
                f"count must be between 1 and {MAX_ALTERNATIVES_PER_JOB}"
            )

        employees = self.repo.list_employees()
        if not employees:
            raise ValidationError("cannot generate: no employees exist")

        if seeds is not None:
            if not isinstance(seeds, list) or len(seeds) != count:
                raise ValidationError("seeds must be a list of length `count`")
            for s in seeds:
                if isinstance(s, bool) or not isinstance(s, int) or s < 0:
                    raise ValidationError("each seed must be a non-negative integer")
            seed_list = list(seeds)
        else:
            # Random seeds each call; a user who wants determinism can pass seeds.
            seed_list = [random.randint(1, 2**31 - 1) for _ in range(count)]

        self._prune_jobs()

        job = GenerationJob(id=str(uuid.uuid4()), status="queued")
        with self._jobs_lock:
            self._jobs[job.id] = job

        self._executor.submit(self._run_generation, job.id, seed_list, employees)
        return job.id

    def get_job(self, job_id: str) -> GenerationJob | None:
        with self._jobs_lock:
            return self._jobs.get(job_id)

    def _run_generation(
        self,
        job_id: str,
        seeds: list[int],
        employees: list[dict],
    ) -> None:
        with self._jobs_lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job.status = "running"
            job.started_at = _now()

        try:
            # Requirements: 7×96 ints from the schedule table.
            requirements_grid = self.repo.get_schedule()
            requirements = np.array(requirements_grid, dtype=np.int32)

            # Availabilities + targets, matching the optimizer's expectations.
            availabilities: list[np.ndarray] = []
            target_hours: list[float] = []
            emp_meta: list[dict] = []
            for e in employees:
                avail = np.array(
                    [[1 if v else 0 for v in day] for day in e["availability"]],
                    dtype=np.int32,
                )
                availabilities.append(avail)
                target_hours.append(float(e["target_hours"]))
                emp_meta.append({"id": e["id"], "name": e["name"]})

            alternative_ids: list[int] = []

            for seed in seeds:
                # Seed the global RNG so each alternative is deterministic
                # for a given seed, and distinct alternatives stay distinct.
                random.seed(seed)

                staff_schedules = create_optimized_schedule(
                    requirements, target_hours, availabilities
                )
                loss, si, sih, so, ex = get_loss(
                    requirements, staff_schedules, target_hours
                )

                # Serialize the per-employee binary grid into JSON-safe form.
                emp_schedules = []
                for idx, sched in enumerate(staff_schedules):
                    emp_schedules.append(
                        {
                            "id": emp_meta[idx]["id"],
                            "name": emp_meta[idx]["name"],
                            "days": sched.astype(int).tolist(),  # 7×96
                        }
                    )

                schedule_data = {
                    "requirements": requirements_grid,
                    "employees": emp_schedules,
                }

                alt_id = self.repo.create_alternative(
                    seed=int(seed),
                    loss=float(loss),
                    staffing_insufficiencies=int(si),
                    staff_insufficient_hrs=float(sih),
                    staff_overages=float(so),
                    schedule_data=schedule_data,
                )
                alternative_ids.append(alt_id)

            with self._jobs_lock:
                job = self._jobs.get(job_id)
                if job is not None:
                    job.status = "done"
                    job.alternative_ids = alternative_ids
                    job.finished_at = _now()
        except Exception as exc:  # noqa: BLE001 — want the message in the job
            import traceback

            traceback.print_exc()
            with self._jobs_lock:
                job = self._jobs.get(job_id)
                if job is not None:
                    job.status = "error"
                    job.error = f"{type(exc).__name__}: {exc}"
                    job.finished_at = _now()

    def _prune_jobs(self) -> None:
        cutoff = datetime.now(timezone.utc) - JOB_TTL
        with self._jobs_lock:
            stale = [
                jid
                for jid, job in self._jobs.items()
                if job.finished_at is not None
                and datetime.fromisoformat(job.finished_at) < cutoff
            ]
            for jid in stale:
                del self._jobs[jid]

    # ── alternative reads/writes ─────────────────────────────────
    def list_alternatives(self) -> list[AlternativeSummary]:
        return [AlternativeSummary(**r) for r in self.repo.list_alternatives()]

    def get_alternative(self, alternative_id: int) -> AlternativeDetail | None:
        row = self.repo.get_alternative(alternative_id)
        return AlternativeDetail(**row) if row else None

    def delete_alternative(self, alternative_id: int) -> bool:
        return self.repo.delete_alternative(alternative_id)

    # ── schedule ─────────────────────────────────────────────────
    def get_schedule(self) -> ScheduleResult:
        return ScheduleResult(
            schedule=self.repo.get_schedule(),
            updated_at=self.repo.get_updated_at(),
        )

    def save_schedule(self, payload: object) -> ScheduleResult:
        grid = self._validate_grid(payload)
        ts = self.repo.replace_schedule(grid)
        return ScheduleResult(schedule=grid, updated_at=ts)

    def update_slot(self, day: int, slot: int, employees: int) -> ScheduleResult:
        day = self._validate_index(day, DAYS, "day")
        slot = self._validate_index(slot, SLOTS, "slot")
        employees = self._validate_count(employees, f"employees[{day}][{slot}]")
        ts = self.repo.set_slot(day, slot, employees)
        return ScheduleResult(schedule=self.repo.get_schedule(), updated_at=ts)

    # ── employees ────────────────────────────────────────────────
    def list_employees(self) -> EmployeeListResult:
        return EmployeeListResult(
            employees=[self._to_result(e) for e in self.repo.list_employees()]
        )

    def get_employee(self, employee_id: int) -> EmployeeResult | None:
        employee_id = self._validate_id(employee_id)
        row = self.repo.get_employee(employee_id)
        return self._to_result(row) if row else None

    def create_employee(self, payload: object) -> EmployeeResult:
        name, target_hours, availability = self._validate_employee(payload)
        row = self.repo.create_employee(name, target_hours, availability)
        return self._to_result(row)

    def update_employee(self, employee_id: int, payload: object) -> EmployeeResult | None:
        employee_id = self._validate_id(employee_id)
        name, target_hours, availability = self._validate_employee(payload)
        row = self.repo.update_employee(employee_id, name, target_hours, availability)
        return self._to_result(row) if row else None

    def delete_employee(self, employee_id: int) -> bool:
        return self.repo.delete_employee(self._validate_id(employee_id))

    # ── schedule validation ──────────────────────────────────────
    def _validate_grid(self, payload: object) -> list[list[int]]:
        if not isinstance(payload, list):
            raise InvalidScheduleError(
                f"schedule must be a list of {DAYS} day-rows, got {type(payload).__name__}"
            )
        if len(payload) != DAYS:
            raise InvalidScheduleError(
                f"schedule must contain exactly {DAYS} day-rows, got {len(payload)}"
            )

        grid: list[list[int]] = []
        for d, row in enumerate(payload):
            if not isinstance(row, list):
                raise InvalidScheduleError(f"schedule[{d}] must be a list")
            if len(row) != SLOTS:
                raise InvalidScheduleError(
                    f"schedule[{d}] must contain exactly {SLOTS} slots, got {len(row)}"
                )
            grid.append(
                [
                    self._validate_count(value, f"schedule[{d}][{s}]")
                    for s, value in enumerate(row)
                ]
            )
        return grid

    def _validate_count(self, value: object, label: str) -> int:
        # bool is a subclass of int — reject it explicitly
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidScheduleError(f"{label} must be an integer")
        if not 0 <= value <= self.max_employees:
            raise InvalidScheduleError(
                f"{label} must be between 0 and {self.max_employees}, got {value}"
            )
        return value

    def _validate_index(self, value: object, upper: int, name: str) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError(f"{name} must be an integer")
        if not 0 <= value < upper:
            raise ValidationError(
                f"{name} must be between 0 and {upper - 1}, got {value}"
            )
        return value

    # ── employee validation ──────────────────────────────────────
    def _validate_id(self, value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError("employee id must be an integer")
        if value <= 0:
            raise ValidationError(f"employee id must be positive, got {value}")
        return value

    def _validate_employee(
        self, payload: object
    ) -> tuple[str, float, list[list[bool]]]:
        if not isinstance(payload, dict):
            raise InvalidEmployeeError(
                f"employee payload must be an object, got {type(payload).__name__}"
            )

        name = self._validate_name(payload.get("name", ""))
        target_hours = self._validate_target_hours(payload.get("targetHours", 40))
        availability = self._validate_availability(payload.get("availability"))
        return name, target_hours, availability

    def _validate_name(self, value: object) -> str:
        if not isinstance(value, str):
            raise InvalidEmployeeError("name must be a string")
        # Trim before checking length so trailing whitespace can't blow the limit.
        name = value.strip()
        if len(name) > MAX_NAME_LENGTH:
            raise InvalidEmployeeError(
                f"name must be at most {MAX_NAME_LENGTH} characters, got {len(name)}"
            )
        return name

    def _validate_target_hours(self, value: object) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InvalidEmployeeError("targetHours must be a number")
        hours = float(value)
        if not math.isfinite(hours):
            raise InvalidEmployeeError("targetHours must be a finite number")
        if not 0 <= hours <= MAX_TARGET_HOURS:
            raise InvalidEmployeeError(
                f"targetHours must be between 0 and {MAX_TARGET_HOURS}, got {hours}"
            )
        # Snap to the 15-minute grid so targets stay consistent with the scheduler.
        return round(hours / HOURS_QUANTUM) * HOURS_QUANTUM

    def _validate_availability(self, value: object) -> list[list[bool]]:
        if not isinstance(value, list):
            raise InvalidEmployeeError(
                f"availability must be a list of {DAYS} day-rows, "
                f"got {type(value).__name__}"
            )
        if len(value) != DAYS:
            raise InvalidEmployeeError(
                f"availability must contain exactly {DAYS} day-rows, got {len(value)}"
            )

        grid: list[list[bool]] = []
        for d, row in enumerate(value):
            if not isinstance(row, list):
                raise InvalidEmployeeError(f"availability[{d}] must be a list")
            if len(row) != SLOTS:
                raise InvalidEmployeeError(
                    f"availability[{d}] must contain exactly {SLOTS} slots, "
                    f"got {len(row)}"
                )
            grid.append(
                [
                    self._validate_flag(flag, f"availability[{d}][{s}]")
                    for s, flag in enumerate(row)
                ]
            )
        return grid

    def _validate_flag(self, value: object, label: str) -> bool:
        if not isinstance(value, bool):
            raise InvalidEmployeeError(f"{label} must be a boolean")
        return value

    @staticmethod
    def _to_result(row: dict) -> EmployeeResult:
        return EmployeeResult(
            id=row["id"],
            name=row["name"],
            target_hours=row["target_hours"],
            availability=row["availability"],
        )
