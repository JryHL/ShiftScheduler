# repository.py — persistence layer
"""SQLite persistence for the weekly schedule grid and the employee roster.

Schedule storage: one row per 15-minute slot (7 × 96 = 672 rows); missing
rows read back as 0.

Employee storage: one row per employee plus one row per *available* slot.
Missing availability rows read back as False, so availability is sparse
(only the slots an employee can actually work are stored).
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

DAYS = 7
SLOTS = 96

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schedule_slots (
    day       INTEGER NOT NULL CHECK (day  BETWEEN 0 AND 6),
    slot      INTEGER NOT NULL CHECK (slot BETWEEN 0 AND 95),
    employees INTEGER NOT NULL DEFAULT 0 CHECK (employees >= 0),
    PRIMARY KEY (day, slot)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS schedule_meta (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS employees (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL DEFAULT '',
    target_hours REAL    NOT NULL DEFAULT 40
                 CHECK (target_hours >= 0 AND target_hours <= 168),
    created_at   TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS employee_availability (
    employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    day         INTEGER NOT NULL CHECK (day  BETWEEN 0 AND 6),
    slot        INTEGER NOT NULL CHECK (slot BETWEEN 0 AND 95),
    PRIMARY KEY (employee_id, day, slot)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS schedule_alternatives (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    seed                    INTEGER NOT NULL,
    loss                    REAL    NOT NULL,
    staffing_insufficiencies INTEGER NOT NULL,
    staff_insufficient_hrs  REAL    NOT NULL,
    staff_overages          REAL    NOT NULL,
    schedule_data           TEXT    NOT NULL,
    created_at              TEXT    NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ScheduleRepository:
    """All SQL lives here; the controller never sees a connection."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)

    # ── plumbing ─────────────────────────────────────────────────
    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """One connection per operation: cheap for SQLite, thread-safe with FastAPI."""
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")  # required for ON DELETE CASCADE
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(_SCHEMA)
            conn.execute(
                "INSERT OR IGNORE INTO schedule_meta (id, updated_at) VALUES (1, ?)",
                (_now(),),
            )

    # ── schedule reads ───────────────────────────────────────────
    def get_schedule(self) -> list[list[int]]:
        grid = [[0] * SLOTS for _ in range(DAYS)]
        with self._connect() as conn:
            rows = conn.execute("SELECT day, slot, employees FROM schedule_slots")
            for row in rows:
                grid[row["day"]][row["slot"]] = row["employees"]
        return grid

    def get_updated_at(self) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT updated_at FROM schedule_meta WHERE id = 1"
            ).fetchone()
        return row["updated_at"] if row else None

    # ── schedule writes ──────────────────────────────────────────
    def replace_schedule(self, grid: list[list[int]]) -> str:
        """Atomically overwrite the whole grid. Returns the new timestamp."""
        ts = _now()
        rows = [(d, s, grid[d][s]) for d in range(DAYS) for s in range(SLOTS)]
        with self._connect() as conn:
            conn.execute("DELETE FROM schedule_slots")
            conn.executemany(
                "INSERT INTO schedule_slots (day, slot, employees) VALUES (?, ?, ?)",
                rows,
            )
            conn.execute(
                "UPDATE schedule_meta SET updated_at = ? WHERE id = 1", (ts,)
            )
        return ts

    def set_slot(self, day: int, slot: int, employees: int) -> str:
        """Upsert a single block. Returns the new timestamp."""
        ts = _now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO schedule_slots (day, slot, employees) VALUES (?, ?, ?)
                ON CONFLICT (day, slot) DO UPDATE SET employees = excluded.employees
                """,
                (day, slot, employees),
            )
            conn.execute(
                "UPDATE schedule_meta SET updated_at = ? WHERE id = 1", (ts,)
            )
        return ts

    # ── employee helpers ─────────────────────────────────────────
    @staticmethod
    def _empty_availability() -> list[list[bool]]:
        return [[False] * SLOTS for _ in range(DAYS)]

    def _read_availability(
        self, conn: sqlite3.Connection, employee_id: int
    ) -> list[list[bool]]:
        grid = self._empty_availability()
        for row in conn.execute(
            "SELECT day, slot FROM employee_availability WHERE employee_id = ?",
            (employee_id,),
        ):
            grid[row["day"]][row["slot"]] = True
        return grid

    def _write_availability(
        self,
        conn: sqlite3.Connection,
        employee_id: int,
        availability: list[list[bool]],
    ) -> None:
        conn.execute(
            "DELETE FROM employee_availability WHERE employee_id = ?", (employee_id,)
        )
        rows = [
            (employee_id, d, s)
            for d in range(DAYS)
            for s in range(SLOTS)
            if availability[d][s]
        ]
        if rows:
            conn.executemany(
                "INSERT INTO employee_availability (employee_id, day, slot) "
                "VALUES (?, ?, ?)",
                rows,
            )

    # ── employee reads ───────────────────────────────────────────
    def list_employees(self) -> list[dict]:
        """Single availability query for the whole roster — no N+1."""
        with self._connect() as conn:
            emps = conn.execute(
                "SELECT id, name, target_hours FROM employees ORDER BY id"
            ).fetchall()
            grids = {e["id"]: self._empty_availability() for e in emps}
            for row in conn.execute(
                "SELECT employee_id, day, slot FROM employee_availability"
            ):
                grid = grids.get(row["employee_id"])
                if grid is not None:
                    grid[row["day"]][row["slot"]] = True
        return [
            {
                "id": e["id"],
                "name": e["name"],
                "target_hours": e["target_hours"],
                "availability": grids[e["id"]],
            }
            for e in emps
        ]

    def get_employee(self, employee_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, name, target_hours FROM employees WHERE id = ?",
                (employee_id,),
            ).fetchone()
            if row is None:
                return None
            return {
                "id": row["id"],
                "name": row["name"],
                "target_hours": row["target_hours"],
                "availability": self._read_availability(conn, employee_id),
            }

    # ── employee writes ──────────────────────────────────────────
    def create_employee(
        self, name: str, target_hours: float, availability: list[list[bool]]
    ) -> dict:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO employees (name, target_hours, created_at) "
                "VALUES (?, ?, ?)",
                (name, target_hours, _now()),
            )
            employee_id = cur.lastrowid
            self._write_availability(conn, employee_id, availability)
        return {
            "id": employee_id,
            "name": name,
            "target_hours": target_hours,
            "availability": availability,
        }

    def update_employee(
        self,
        employee_id: int,
        name: str,
        target_hours: float,
        availability: list[list[bool]],
    ) -> dict | None:
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM employees WHERE id = ?", (employee_id,)
            ).fetchone()
            if exists is None:
                return None
            conn.execute(
                "UPDATE employees SET name = ?, target_hours = ? WHERE id = ?",
                (name, target_hours, employee_id),
            )
            self._write_availability(conn, employee_id, availability)
        return {
            "id": employee_id,
            "name": name,
            "target_hours": target_hours,
            "availability": availability,
        }

    def delete_employee(self, employee_id: int) -> bool:
        """Availability rows are removed by ON DELETE CASCADE."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM employees WHERE id = ?", (employee_id,))
            return cur.rowcount > 0

  # ── schedule alternative writes ───────────────────────────────
    def create_alternative(
        self,
        seed: int,
        loss: float,
        staffing_insufficiencies: int,
        staff_insufficient_hrs: float,
        staff_overages: float,
        schedule_data: dict,
    ) -> int:
        """Store one generated alternative. `schedule_data` is JSON-serializable."""
        import json

        ts = _now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO schedule_alternatives
                    (seed, loss, staffing_insufficiencies,
                     staff_insufficient_hrs, staff_overages,
                     schedule_data, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    seed,
                    loss,
                    staffing_insufficiencies,
                    staff_insufficient_hrs,
                    staff_overages,
                    json.dumps(schedule_data),
                    ts,
                ),
            )
            return cur.lastrowid

    # ── schedule alternative reads ────────────────────────────────
    def list_alternatives(self) -> list[dict]:
        """Summaries — omits the (potentially large) schedule_data blob."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, seed, loss, staffing_insufficiencies,
                       staff_insufficient_hrs, staff_overages, created_at
                FROM schedule_alternatives
                ORDER BY created_at DESC, id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def get_alternative(self, alternative_id: int) -> dict | None:
        import json

        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM schedule_alternatives WHERE id = ?",
                (alternative_id,),
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["schedule_data"] = json.loads(result["schedule_data"])
        return result

    def delete_alternative(self, alternative_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM schedule_alternatives WHERE id = ?",
                (alternative_id,),
            )
            return cur.rowcount > 0
