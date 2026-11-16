"""Bounded, read-only Unit ID discovery. No network range or register scan.

A valid response is evidence of a responding Unit ID, not proof of a distinct
physical device. Gateway exceptions never count as downstream devices found.
"""
from __future__ import annotations

import asyncio
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import logging
import time
from typing import Any, Awaitable, Callable
from uuid import uuid4

from .const import MAX_SCAN_REGISTERS, MAX_SCAN_SECONDS, SCAN_LEASE_SECONDS
from .models import ReadRequest, StudioError, finite_number, integer

_LOGGER = logging.getLogger(__name__)


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ScanRequest:
    start_id: int
    end_id: int
    function: int
    address: int
    count: int
    address_mode: str
    timeout: float
    delay: float
    retries: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScanRequest:
        allowed = {"start_id", "end_id", "function", "address", "count", "address_mode",
                   "timeout", "delay", "retries", "maintenance_confirmed"}
        if not isinstance(data, dict) or set(data) - allowed:
            raise StudioError("invalid_request", "Parametri Slave Scan non ammessi.")
        start = integer(data.get("start_id", 1), "ID iniziale", 1, 247)
        end = integer(data.get("end_id", 32), "ID finale", 1, 247)
        if start > end:
            raise StudioError("invalid_request", "ID iniziale maggiore dell'ID finale.")
        count = integer(data.get("count", 1), "Quantita di prova", 1, MAX_SCAN_REGISTERS)
        read = ReadRequest.from_dict({
            "function": data.get("function", 3), "unit_id": start,
            "address": data.get("address", 0), "count": count,
            "address_mode": data.get("address_mode", "offset"),
            "maintenance_confirmed": data.get("maintenance_confirmed"),
        })
        timeout = finite_number(data.get("timeout", 1.5), "Timeout", 5)
        delay = finite_number(data.get("delay", 1), "Pausa", 5)
        if timeout < 0.5 or delay < 1:
            raise StudioError("invalid_request", "Timeout 0.5-5 s; pausa minima 1 s, massima 5 s.")
        retries = integer(data.get("retries", 0), "Tentativi aggiuntivi", 0, 1)
        return cls(start, end, read.function, read.input_address, count,
                   read.address_mode, timeout, delay, retries)

    def read_request(self, unit_id: int) -> ReadRequest:
        return ReadRequest.from_dict({
            "function": self.function, "unit_id": unit_id,
            "address": self.address, "count": self.count,
            "address_mode": self.address_mode, "maintenance_confirmed": True,
        })


def classify_error(err: StudioError) -> tuple[str, str]:
    """Never infer downstream presence from a gateway's error response."""
    if err.code == "no_valid_reply":
        return "no_response", "Nessuna risposta valida dall'hub HA (causa da verificare)"
    if err.code == "timeout":
        return "no_response", "Timeout senza risposta valida"
    if err.code == "modbus_exception":
        if err.detail == 10:
            return "gateway_path", "Gateway: percorso non disponibile (0A)"
        if err.detail == 11:
            return "gateway_no_response", "Gateway: slave non raggiunto (0B)"
        return "modbus_exception", "Risposta Modbus con eccezione: provenienza da verificare"
    return "transport_error", "Errore di trasporto o risposta non valida"


class SlaveScanner:
    """One in-memory job per endpoint. Owner heartbeat is required to continue.

    The scan holds an engine reservation for its entire lifetime (including
    gaps/retries), not just while a socket is open. HA injects a config-entry
    task factory; standalone tests use asyncio.create_task. The caller supplies
    a fresh authorization check which is called before every wire request.
    """
    def __init__(self, engine, *, task_factory=None, clock=time.monotonic,
                 sleep=asyncio.sleep, lease_seconds=SCAN_LEASE_SECONDS,
                 max_seconds=MAX_SCAN_SECONDS):
        self.engine = engine
        self._factory = task_factory or (lambda coro, name: asyncio.create_task(coro, name=name))
        self._clock = clock
        self._sleep = sleep
        self._lease_seconds = lease_seconds
        self._max_seconds = max_seconds
        self._task: asyncio.Task | None = None
        self._job: dict | None = None
        self._lease_until = 0.0
        self._deadline = 0.0
        self._last_end: float | None = None
        self._authorize: Callable[[], Awaitable[None]] | None = None
        self._request: ScanRequest | None = None

    @property
    def active(self) -> bool:
        return self._job is not None and self._job["state"] == "running"

    def snapshot(self) -> dict:
        if self._job is None:
            return {"state": "idle", "results": [], "total": 0, "completed": 0,
                    "attempts_sent": 0, "counts": {}}
        result = deepcopy(self._job)
        result["completed"] = len(result["results"])
        result["counts"] = dict(Counter(row["status"] for row in result["results"]))
        result["lease_seconds_remaining"] = round(max(0, self._lease_until - self._clock()), 1) if self.active else 0
        # This is not device deduplication. Equal samples can be legitimate.
        groups: dict[tuple, list[int]] = {}
        for row in result["results"]:
            if row["status"] == "valid":
                groups.setdefault(tuple(row["values"]), []).append(row["unit_id"])
        result["identical_value_groups"] = [ids for ids in groups.values() if len(ids) > 1]
        return result

    def start(self, request: ScanRequest, user_id: str, *, authorize=None) -> dict:
        if self.active:
            raise StudioError("scan_active", "Una ricerca slave e gia attiva su questo endpoint.")
        scan_id = uuid4().hex
        self.engine.reserve_scan(scan_id)
        self._request = request
        self._authorize = authorize
        now = self._clock()
        self._lease_until = now + self._lease_seconds
        self._deadline = now + self._max_seconds
        self._last_end = None
        self._job = {
            "scan_id": scan_id, "owner_user_id": user_id, "state": "running",
            "reason": None, "started_at": _utc(), "finished_at": None,
            "request": asdict(request), "total": request.end_id - request.start_id + 1,
            "active_unit": None, "attempts_sent": 0, "results": [],
            "max_duration_seconds": self._max_seconds,
            "warning": "Unit ID rispondenti, non conteggio di dispositivi fisici. Il gateway puo rispondere al posto degli slave.",
        }
        coro = self._run(scan_id)
        try:
            self._task = self._factory(coro, f"cl_modbus_studio slave scan {scan_id}")
        except BaseException:
            coro.close()
            self._finish("aborted", "task_start_failed")
            self.engine.release_scan(scan_id)
            raise
        self._task.add_done_callback(lambda task: self._on_done(scan_id, task))
        return self.snapshot()

    def heartbeat(self, scan_id: str, user_id: str) -> None:
        if not self._job or self._job["scan_id"] != scan_id:
            raise StudioError("scan_not_found", "La sessione di scansione non corrisponde.")
        if user_id != self._job["owner_user_id"]:
            raise StudioError("scan_owner_required", "Solo l'account che ha avviato la ricerca puo mantenerla attiva.")
        if self.active:
            # A late heartbeat may not revive an expired or abandoned session.
            self._check_limits()
            self._lease_until = self._clock() + self._lease_seconds

    def _check_limits(self) -> None:
        if self._clock() >= self._deadline:
            raise StudioError("scan_time_limit", "Raggiunto il limite massimo della sessione.")
        if self._clock() >= self._lease_until:
            raise StudioError("scan_lease_expired", "Pannello non piu attivo: ricerca arrestata.")

    async def _wait(self, seconds: float) -> None:
        """Check lease during delay, not only between potentially slow requests."""
        target = self._clock() + seconds
        while self._clock() < target:
            self._check_limits()
            await self._sleep(min(0.25, target - self._clock()))
        self._check_limits()

    async def _run(self, scan_id: str) -> None:
        job, config = self._job, self._request
        try:
            for unit in range(config.start_id, config.end_id + 1):
                job["active_unit"] = unit
                row = None
                attempts = []
                for attempt in range(1, config.retries + 2):
                    pause = 0 if self._last_end is None else max(0, self._last_end + config.delay - self._clock())
                    await self._wait(max(pause, self.engine.wait_seconds))
                    if self._authorize is not None:
                        await self._authorize()
                    self._check_limits()
                    job["attempts_sent"] += 1
                    started = self._clock()
                    request = config.read_request(unit)
                    try:
                        # Never leave a read running past a lost UI lease.
                        budget = min(config.timeout, self._deadline - started, self._lease_until - started)
                        output = await self.engine.read(request, job["owner_user_id"], scan_id=scan_id, timeout=budget)
                        row = {"unit_id": unit, "status": "valid", "label": "Risposta valida: registro leggibile",
                               "elapsed_ms": output["elapsed_ms"], "values": output["values"],
                               "exception_code": None, "error_code": None, "message": "Lettura riuscita",
                               "timing_scope": "hub_call_total" if self.engine.endpoint.transport == "native_hub" else "tcp_exchange"}
                    except StudioError as err:
                        if err.code in ("cooldown", "not_loaded", "unauthorized", "scan_active", "invalid_request"):
                            raise
                        state, label = classify_error(err)
                        row = {"unit_id": unit, "status": state, "label": label,
                               "elapsed_ms": round((self._clock() - started) * 1000, 2), "values": [],
                               "exception_code": err.detail, "error_code": err.code, "message": err.message,
                               "timing_scope": "hub_call_total" if self.engine.endpoint.transport == "native_hub" else "tcp_exchange"}
                    finally:
                        self._last_end = self._clock()
                    attempts.append({"attempt": attempt, "status": row["status"],
                                     "elapsed_ms": row["elapsed_ms"], "exception_code": row["exception_code"]})
                    # Retry only missing replies, never unsupported functions,
                    # bad addresses, busy devices or malformed packets.
                    if row["status"] not in ("no_response", "gateway_no_response"):
                        break
                row.update(attempts=attempts, time=_utc(), function=config.function,
                           address=request.address, count=config.count)
                job["results"].append(row)
                self._check_limits()
                if self.engine.status()["cooldown_seconds"] > 0:
                    raise StudioError("cooldown", "Ricerca arrestata dopo errori di comunicazione ripetuti.")
            self._finish("completed", None)
        except StudioError as err:
            state = "expired" if err.code in ("scan_lease_expired", "scan_time_limit") else "aborted"
            self._finish(state, err.code)
        except asyncio.CancelledError:
            self._finish("cancelled", job.get("reason") or "task_cancelled")
            raise
        except Exception:
            _LOGGER.exception("Unexpected Slave Scan failure")
            self._finish("aborted", "internal_error")
        finally:
            self.engine.release_scan(scan_id)

    def _finish(self, state: str, reason: str | None) -> None:
        if self._job is not None and self._job["state"] == "running":
            self._job.update(state=state, reason=reason, active_unit=None, finished_at=_utc())

    def _on_done(self, scan_id: str, task: asyncio.Task) -> None:
        # A task cancelled before its first instruction never enters finally.
        # Release its reservation explicitly without touching a newer job.
        self.engine.release_scan(scan_id)
        if self._job is not None and self._job["scan_id"] == scan_id and self.active:
            self._finish("cancelled", self._job.get("reason") or "task_cancelled")
        if not task.cancelled():
            task.exception()  # Always retrieve an unexpected task exception.

    async def stop(self, scan_id: str | None = None, *, reason="operator_stop") -> dict:
        if scan_id is not None and (self._job is None or self._job["scan_id"] != scan_id):
            raise StudioError("scan_not_found", "La sessione di scansione non corrisponde.")
        if self.active and self._task is not None:
            self._job["reason"] = reason
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._finish("cancelled", reason)
            self.engine.release_scan(self._job["scan_id"])
        return self.snapshot()
