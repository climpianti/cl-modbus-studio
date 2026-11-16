"""Read-only bridge to Home Assistant's existing YAML Modbus serial hub.

No serial port is opened by Studio. Native ModbusHub.async_pb_call holds its
own asyncio lock, so diagnostic requests serialize with native HA polling.
Only supported/tested for HA's YAML serial hub on 2026.10/2026.11.
"""
from __future__ import annotations

import time
from typing import Any

from .models import Endpoint, ReadRequest, StudioError
from .transport import EXCEPTIONS, WireResult


def _get_serial_hub(hass: Any, hub_name: str) -> Any:
    try:
        from homeassistant.components.modbus.const import DATA_MODBUS_HUBS
    except ImportError as err:
        raise StudioError("hub_unavailable", "Integrazione Modbus nativa non disponibile.") from err
    hub = (hass.data.get(DATA_MODBUS_HUBS) or {}).get(hub_name)
    if hub is None:
        raise StudioError("hub_unavailable", "Hub Modbus YAML non trovato. Controllare nome e caricamento dell'integrazione.")
    endpoint = getattr(hub, "endpoint", None)
    # Protect against connecting to another kind of hub by accident.
    if not isinstance(endpoint, tuple) or len(endpoint) != 2 or endpoint[0] != "serial":
        raise StudioError("hub_type", "L'hub selezionato non e seriale. Usare un hub YAML Modbus RTU.")
    if not callable(getattr(hub, "async_pb_call", None)):
        raise StudioError("hub_unavailable", "Versione Home Assistant non compatibile con la condivisione dell'hub.")
    return hub


class NativeHubReadTransport:
    """Read with native hub's shared lock; never open /dev/ttyUSB* ourselves."""

    def __init__(self, hass: Any):
        self.hass = hass

    def get_port(self, hub_name: str) -> str:
        return str(_get_serial_hub(self.hass, hub_name).endpoint[1])

    async def read(self, endpoint: Endpoint, request: ReadRequest) -> WireResult:
        if endpoint.transport != "native_hub" or request.function not in (1, 2, 3, 4) or not 1 <= request.unit_id <= 247:
            raise StudioError("invalid_request", "Consentite soltanto letture FC01-FC04 e ID seriali 1-247.")
        if not 1 <= request.count <= (256 if request.function < 3 else 64) or request.address + request.count > 65536:
            raise StudioError("invalid_request", "Quantita o indirizzo fuori limite.")
        hub = _get_serial_hub(self.hass, endpoint.hub_name)
        try:
            from homeassistant.components.modbus.const import (
                CALL_TYPE_COIL, CALL_TYPE_DISCRETE,
                CALL_TYPE_REGISTER_HOLDING, CALL_TYPE_REGISTER_INPUT,
            )
            read_functions = {
                1: CALL_TYPE_COIL, 2: CALL_TYPE_DISCRETE,
                3: CALL_TYPE_REGISTER_HOLDING, 4: CALL_TYPE_REGISTER_INPUT,
            }
            started = time.monotonic()
            # No asyncio.wait_for: cancelling a PyModbus request mid-frame could
            # unlock the hub before the physical serial exchange has completed.
            # Timeout/retries are the native hub's existing YAML settings.
            result = await hub.async_pb_call(request.unit_id, request.address,
                                             request.count, read_functions[request.function])
        except StudioError:
            raise
        except Exception as err:
            raise StudioError("hub_error", "Lettura tramite hub Modbus fallita; controllare i log HA.") from err
        if result is None:
            raise StudioError("timeout", "Hub nativo: richiesta senza risposta valida; verificare log Modbus HA.")
        try:
            if result.isError():
                code = getattr(result, "exception_code", None)
                if type(code) is not int:
                    raise StudioError("invalid_response", "Risposta d'errore non interpretabile dall'hub.")
                raise StudioError("modbus_exception", EXCEPTIONS.get(code, "Eccezione Modbus."), detail=code)
            raw = result.bits if request.function <= 2 else result.registers
            if not isinstance(raw, (list, tuple)) or len(raw) < request.count:
                raise StudioError("invalid_response", "Hub nativo: risposta incompleta.")
            if request.function <= 2:
                values = [bool(v) for v in raw[:request.count]]
            else:
                values = list(raw[:request.count])
                if any(type(v) is not int or not 0 <= v <= 65535 for v in values):
                    raise StudioError("invalid_response", "Valori registri non validi.")
        except StudioError:
            raise
        except (AttributeError, TypeError, ValueError) as err:
            raise StudioError("invalid_response", "Hub nativo: formato risposta inatteso.") from err
        # Native HA doesn't expose raw request/response frames through this API.
        return WireResult(values, round((time.monotonic() - started) * 1000, 2), "", "")
