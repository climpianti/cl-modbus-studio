"""Authenticated endpoints. No host override, raw PDU or write API."""
from __future__ import annotations

import asyncio
import logging

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN, MAX_BITS, MAX_REGISTERS, MIN_INTERVAL, VERSION, NATIVE_HUB_SCAN_MAX_IDS, NATIVE_HUB_SCAN_MIN_DELAY
from .models import ReadRequest, StudioError, authorize
from .discovery import ScanRequest
from .schema_compat import vol

_LOGGER = logging.getLogger(__name__)


async def _user(hass, connection):
    """Re-check active user and role rather than trusting UI visibility."""
    if connection.user is None:
        raise StudioError("unauthorized", "Autenticazione richiesta.")
    user = await hass.auth.async_get_user(connection.user.id)
    authorize(user)
    return user


async def _engine(hass, connection, entry_id):
    user = await _user(hass, connection)
    runtime = hass.data.get(DOMAIN)
    engine = runtime.engines.get(entry_id) if runtime else None
    if engine is None:
        raise StudioError("not_loaded", "Connessione assente o non caricata.")
    authorize(user, engine.endpoint.installer_user_ids)
    return engine, user


def _error(connection, msg, err):
    connection.send_error(msg["id"], err.code, err.message)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/connections"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_connections(hass, connection, msg):
    try:
        user = await _user(hass, connection)
        runtime = hass.data.get(DOMAIN)
        result = []
        for entry_id, engine in (runtime.engines.items() if runtime else []):
            try:
                authorize(user, engine.endpoint.installer_user_ids)
            except StudioError:
                continue
            ep = engine.endpoint
            serial_port = None
            diagnostic = None
            if ep.transport == "native_hub":
                try:
                    serial_port = engine.transport.get_port(ep.hub_name)
                    diagnostic = engine.transport.diagnostics(ep.hub_name)
                except StudioError:
                    pass
            result.append({"entry_id": entry_id, "name": ep.name,
                           "transport": ep.transport, "host": ep.host if ep.transport == "tcp" else None,
                           "port": ep.port if ep.transport == "tcp" else None,
                           "hub_name": ep.hub_name if ep.transport == "native_hub" else None,
                           "serial_port": serial_port,
                           "timeout": ep.timeout if ep.transport == "tcp" else None,
                           "diagnostics": diagnostic if ep.transport == "native_hub" else {
                               "timeout_s": ep.timeout, "retries_configured": 0,
                               "message_wait_ms": None, "source": "studio_tcp",
                               "timing_scope": "tcp_exchange",
                               "timing_note": "Durata completa della richiesta TCP, inclusa apertura della connessione e ricezione dei dati.",
                               "retry_note": "Studio non esegue retry automatici TCP."},
                           "status": engine.status()})
        connection.send_result(msg["id"], {"connections": result, "user_id": user.id,
            "version": VERSION, "capabilities": {"read_only": True, "discovery": True, "slave_scan": True, "register_discovery": False,
            "min_interval": MIN_INTERVAL, "max_registers": MAX_REGISTERS, "max_bits": MAX_BITS,
            "native_hub_shared": True, "native_hub_scan_max_ids": NATIVE_HUB_SCAN_MAX_IDS}})
    except StudioError as err:
        _error(connection, msg, err)


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/read",
    vol.Required("entry_id"): str,
    vol.Required("request"): dict,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_read(hass, connection, msg):
    try:
        engine, user = await _engine(hass, connection, msg["entry_id"])
        request = ReadRequest.from_dict(msg["request"])
        result = await engine.read(request, user.id)
        # Do not disclose a result if permission was revoked during the request.
        current_user = await _user(hass, connection)
        authorize(current_user, engine.endpoint.installer_user_ids)
        connection.send_result(msg["id"], result)
    except StudioError as err:
        _error(connection, msg, err)
    except asyncio.CancelledError:
        connection.send_error(msg["id"], "cancelled", "Lettura annullata per rimozione o ricaricamento della connessione.")
        raise
    except Exception:
        _LOGGER.exception("Unexpected read failure in CL Modbus Studio")
        connection.send_error(msg["id"], "internal_error", "Errore interno; consultare il log di Home Assistant.")


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/logs",
    vol.Required("entry_id"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_logs(hass, connection, msg):
    try:
        engine, _ = await _engine(hass, connection, msg["entry_id"])
        connection.send_result(msg["id"], {"entries": engine.logs(), "status": engine.status()})
    except StudioError as err:
        _error(connection, msg, err)


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    for handler in (ws_connections, ws_read, ws_logs, ws_scan_start, ws_scan_status, ws_scan_stop):
        websocket_api.async_register_command(hass, handler)


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/scan/start",
    vol.Required("entry_id"): str,
    vol.Required("request"): dict,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_scan_start(hass, connection, msg):
    try:
        engine, user = await _engine(hass, connection, msg["entry_id"])
        request = ScanRequest.from_dict(msg["request"])
        if engine.endpoint.transport == "native_hub":
            if request.end_id - request.start_id + 1 > NATIVE_HUB_SCAN_MAX_IDS:
                raise StudioError("invalid_request", f"Su linea RTU condivisa: massimo {NATIVE_HUB_SCAN_MAX_IDS} ID per sessione.")
            if request.delay < NATIVE_HUB_SCAN_MIN_DELAY:
                raise StudioError("invalid_request", "Su RTU condiviso usare una pausa minima di 2 secondi.")
            if request.retries:
                raise StudioError("invalid_request", "Su RTU condiviso disattivare i tentativi aggiuntivi: l'hub HA gestisce gia i propri retry.")
        user_id = user.id

        async def check_permission():
            # Resolve by stable ID, not a stale websocket User object. This
            # also stops an active scan after role/allowlist revocation.
            current = await hass.auth.async_get_user(user_id)
            authorize(current, engine.endpoint.installer_user_ids)

        result = engine.scanner.start(request, user_id, authorize=check_permission)
        connection.send_result(msg["id"], result)
    except StudioError as err:
        _error(connection, msg, err)


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/scan/status",
    vol.Required("entry_id"): str,
    vol.Required("scan_id"): str,
    vol.Required("keep_alive"): bool,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_scan_status(hass, connection, msg):
    try:
        engine, user = await _engine(hass, connection, msg["entry_id"])
        if msg["keep_alive"]:
            engine.scanner.heartbeat(msg["scan_id"], user.id)
        snapshot = engine.scanner.snapshot()
        if msg["scan_id"] and snapshot.get("scan_id") != msg["scan_id"]:
            raise StudioError("scan_not_found", "Sessione non piu disponibile.")
        connection.send_result(msg["id"], snapshot)
    except StudioError as err:
        _error(connection, msg, err)


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/scan/stop",
    vol.Required("entry_id"): str,
    vol.Required("scan_id"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_scan_stop(hass, connection, msg):
    try:
        engine, _ = await _engine(hass, connection, msg["entry_id"])
        if not msg["scan_id"]:
            raise StudioError("invalid_request", "ID di scansione richiesto.")
        snapshot = await engine.scanner.stop(msg["scan_id"])
        # Stop can yield while a socket is closed; re-check before disclosure.
        await _engine(hass, connection, msg["entry_id"])
        connection.send_result(msg["id"], snapshot)
    except StudioError as err:
        _error(connection, msg, err)
