"""Per-endpoint scheduling, bounded diagnostics and fault backoff."""
from __future__ import annotations
import asyncio
from collections import deque
from datetime import datetime, timezone
from dataclasses import replace
import time
from typing import Any

from .codec import decode_registers
from .const import CIRCUIT_FAILURES, CIRCUIT_SECONDS, LOG_LIMIT, MIN_INTERVAL
from .models import Endpoint, ReadRequest, StudioError
from .transport import TcpReadTransport


class EndpointEngine:
    """One in-flight request per configured endpoint, across users/tabs/units.

    This coordinates Studio only. Other HA integrations/external masters are
    NOT synchronized. The operator must arrange exclusive maintenance access.
    """
    def __init__(self, endpoint: Endpoint, *, transport=None, hass=None, clock=time.monotonic, task_factory=None):
        self.endpoint = endpoint
        if transport is not None:
            self.transport = transport
        elif endpoint.transport == "native_hub":
            from .native_hub import NativeHubReadTransport
            self.transport = NativeHubReadTransport(hass)
        else:
            self.transport = TcpReadTransport()
        self._clock = clock
        self._task: asyncio.Task | None = None
        self._closed = False
        self._minimum_interval = 2.0 if endpoint.transport == "native_hub" else MIN_INTERVAL
        self._next_allowed = 0.0
        self._open_until = 0.0
        self._failures = 0
        self._logs = deque(maxlen=LOG_LIMIT)
        self._reads = 0
        self._errors = 0
        self._last_result: dict | None = None
        self._scan_id: str | None = None
        from .discovery import SlaveScanner
        self.scanner = SlaveScanner(self, task_factory=task_factory, clock=clock)

    def status(self) -> dict:
        return {"busy": self._task is not None, "reads": self._reads, "errors": self._errors,
                "consecutive_failures": self._failures, "cooldown_seconds": round(max(0, self._open_until - self._clock()), 1),
                "last_result": self._last_result, "closed": self._closed,
                "scan_active": self._scan_id is not None}

    def logs(self) -> list[dict]:
        return list(self._logs)

    @property
    def wait_seconds(self) -> float:
        """Time until another wire transaction may start (Studio only)."""
        return max(0.0, self._next_allowed - self._clock())

    def reserve_scan(self, scan_id: str) -> None:
        """Reserve before scheduling: another tab cannot race a scan start."""
        if self._closed:
            raise StudioError("not_loaded", "Connessione non caricata.")
        if self._scan_id is not None or self._task is not None:
            raise StudioError("busy", "Endpoint occupato da una lettura o una scansione.")
        if self._clock() < self._open_until:
            raise StudioError("cooldown", "Protezione di comunicazione attiva; attendere prima della scansione.")
        self._scan_id = scan_id

    def release_scan(self, scan_id: str) -> None:
        if self._scan_id == scan_id:
            self._scan_id = None

    async def close(self) -> None:
        self._closed = True
        await self.scanner.stop(reason="entry_unloaded")
        if self._task is not None and self._task is not asyncio.current_task():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def read(self, request: ReadRequest, user_id: str, *, scan_id: str | None = None,
                   timeout: float | None = None) -> dict[str, Any]:
        now = self._clock()
        if self._closed:
            raise StudioError("not_loaded", "Connessione rimossa o integrazione in ricaricamento.")
        if self._scan_id is not None and scan_id != self._scan_id:
            raise StudioError("scan_active", "Slave Scan attivo: Explorer e monitor sospesi per questo endpoint.")
        if scan_id is not None and scan_id != self._scan_id:
            raise StudioError("invalid_request", "Sessione di scansione non attiva.")
        if self._task is not None:
            raise StudioError("busy", "Una lettura e gia in corso. Non vengono accodate altre richieste.")
        if now < self._open_until:
            raise StudioError("cooldown", "Protezione attiva dopo errori ripetuti. Attendere 30 secondi e verificare la linea.")
        if now < self._next_allowed:
            raise StudioError("rate_limited", f"Attendere almeno {self._minimum_interval:g} s dalla fine della lettura precedente.")
        # No await before assignment: competing calls cannot pass the guard.
        self._task = asyncio.current_task()
        log = {"time": datetime.now(timezone.utc).isoformat(), "user_id": user_id,
               "function": request.function, "unit_id": request.unit_id,
               "address": request.address, "count": request.count}
        if scan_id is not None:
            log["scan_id"] = scan_id
        started = self._clock()
        try:
            endpoint = self.endpoint if timeout is None else replace(self.endpoint, timeout=timeout)
            result = await self.transport.read(endpoint, request)
            values = result.values
            output = {"time": log["time"], "function": request.function, "unit_id": request.unit_id,
                      "address": request.address, "count": request.count, "values": values,
                      "elapsed_ms": result.elapsed_ms, "tx": result.tx, "rx": result.rx,
                      "decoded": decode_registers(values, request) if request.function >= 3 else None}
            self._reads += 1
            self._failures = 0
            self._open_until = 0.0
            self._last_result = {key: output[key] for key in ("time", "elapsed_ms", "function", "address", "count")}
            log.update(status="ok", elapsed_ms=result.elapsed_ms)
            return output
        except StudioError as err:
            self._errors += 1
            # Illegal addresses/functions are operator errors, not a stalled link.
            # An unresponsive ID / 0B is expected during discovery. It must not
            # trip the global three-failure circuit and hide later valid IDs.
            expected_miss = scan_id is not None and (
                err.code in ("timeout", "no_valid_reply") or (err.code == "modbus_exception" and err.detail == 11)
            )
            if not expected_miss and (err.code in ("timeout", "no_valid_reply", "hub_error", "connection_failed", "invalid_response") or (err.code == "modbus_exception" and err.detail in (4, 5, 6, 10, 11))):
                self._failures += 1
                if self._failures >= CIRCUIT_FAILURES:
                    self._open_until = self._clock() + CIRCUIT_SECONDS
            else:
                self._failures = 0
            log.update(status=err.code, detail=err.detail,
                       diagnostic_category=("risposta_modbus" if err.code == "modbus_exception" else
                                            "nessuna_risposta_valida" if err.code in ("timeout", "no_valid_reply") else
                                            "errore_comunicazione" if err.code in ("hub_error", "connection_failed", "invalid_response") else
                                            "errore_richiesta"))
            raise
        except asyncio.CancelledError:
            log["status"] = "cancelled"
            raise
        finally:
            log.setdefault("elapsed_ms", round((self._clock() - started) * 1000, 2))
            self._logs.append(log)
            self._next_allowed = self._clock() + self._minimum_interval
            self._task = None
