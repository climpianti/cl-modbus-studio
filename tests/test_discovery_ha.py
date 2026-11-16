"""HA API contract doubles. Not an end-to-end running Home Assistant instance."""
import asyncio
from types import SimpleNamespace
import pytest

from test_ha_contracts import adapter, environment  # noqa: F401
from test_discovery import Clock


def start_message(**changes):
    return {"id": 4, "entry_id": "entry-1", "request": {
        "start_id": 1, "end_id": 3, "function": 3, "address": 0,
        "count": 1, "maintenance_confirmed": True, **changes}}


def fast(hass):
    engine = hass.data["cl_modbus_studio"].engines["entry-1"]
    clock = Clock()
    engine._clock = engine.scanner._clock = clock
    engine.scanner._sleep = clock.sleep
    return engine


@pytest.mark.parametrize("active,admin,allowed", [(False, True, ()), (True, False, ()), (True, True, ("other",))])
@pytest.mark.parametrize("handler", ["ws_scan_start", "ws_scan_status", "ws_scan_stop"])
async def test_scan_apis_deny_before_io(adapter, active, admin, allowed, handler):
    hass, conn, transport, replies = environment(active=active, admin=admin, allowed=allowed)
    msg = {**start_message(), "scan_id": "", "keep_alive": False}
    await getattr(adapter, handler)(hass, conn, msg)
    assert replies[-1][0] == "unauthorized" and transport.calls == 0


@pytest.mark.parametrize("changes", [{"start_id": 0}, {"end_id": 255}, {"function": 16}, {"host": "192.168.2.2"}, {"maintenance_confirmed": False}, {"count": 125}])
async def test_scan_start_validation_before_task(adapter, changes):
    hass, conn, transport, replies = environment()
    await adapter.ws_scan_start(hass, conn, start_message(**changes))
    assert replies[-1][0] in ("invalid_request", "maintenance_required") and transport.calls == 0
    assert not fast(hass).scanner.active


async def test_scan_api_roundtrip_and_no_io_on_status_only(adapter):
    hass, conn, transport, replies = environment()
    engine = fast(hass)
    await adapter.ws_scan_status(hass, conn, {"id": 1, "entry_id": "entry-1", "scan_id": "", "keep_alive": False})
    assert replies[-1][2]["state"] == "idle" and transport.calls == 0
    await adapter.ws_scan_start(hass, conn, start_message())
    job = replies[-1][2]
    await adapter.ws_scan_status(hass, conn, {"id": 5, "entry_id": "entry-1", "scan_id": job["scan_id"], "keep_alive": True})
    await engine.scanner._task
    await adapter.ws_scan_status(hass, conn, {"id": 6, "entry_id": "entry-1", "scan_id": job["scan_id"], "keep_alive": False})
    assert replies[-1][2]["completed"] == 3 and replies[-1][2]["state"] == "completed"
    assert transport.calls == 3


async def test_revoked_owner_stops_scan_before_next_wire_request(adapter):
    hass, conn, transport, replies = environment()
    engine = fast(hass)
    await adapter.ws_scan_start(hass, conn, start_message())
    await asyncio.sleep(0)
    assert transport.calls == 1
    hass.auth.async_get_user.return_value = SimpleNamespace(id="installer", is_admin=False, is_active=True)
    await engine.scanner._task
    assert engine.scanner.snapshot()["reason"] == "unauthorized" and transport.calls == 1
    await adapter.ws_scan_status(hass, conn, {"id": 7, "entry_id": "entry-1", "scan_id": "", "keep_alive": False})
    assert replies[-1][0] == "unauthorized"


async def test_different_admin_can_inspect_stop_but_not_renew(adapter):
    hass, conn, transport, replies = environment()
    engine = fast(hass)
    await adapter.ws_scan_start(hass, conn, start_message())
    job = replies[-1][2]
    hass.auth.async_get_user.return_value = SimpleNamespace(id="second-admin", is_admin=True, is_active=True)
    query = {"id": 9, "entry_id": "entry-1", "scan_id": job["scan_id"], "keep_alive": True}
    await adapter.ws_scan_status(hass, conn, query)
    assert replies[-1][0] == "scan_owner_required"
    await adapter.ws_scan_status(hass, conn, {**query, "keep_alive": False})
    assert replies[-1][0] == "ok"
    await adapter.ws_scan_stop(hass, conn, query)
    assert replies[-1][0] == "ok" and replies[-1][2]["state"] == "cancelled"


async def test_stale_scan_id_and_empty_stop_rejected(adapter):
    hass, conn, transport, replies = environment()
    for method, scan_id in [(adapter.ws_scan_status, "stale"), (adapter.ws_scan_stop, "")]:
        await method(hass, conn, {"id": 1, "entry_id": "entry-1", "scan_id": scan_id, "keep_alive": False})
        assert replies[-1][0] in ("scan_not_found", "invalid_request")
    assert transport.calls == 0


async def test_server_blocks_explorer_during_scan(adapter):
    from test_ha_contracts import message
    hass, conn, transport, replies = environment()
    engine = fast(hass)
    await adapter.ws_scan_start(hass, conn, start_message())
    await adapter.ws_read(hass, conn, message())
    assert replies[-1][0] == "scan_active" and transport.calls == 0
    await engine.scanner.stop()


async def test_connection_capabilities_expose_limited_discovery(adapter):
    hass, conn, transport, replies = environment()
    await adapter.ws_connections(hass, conn, {"id": 1})
    c = replies[-1][2]["capabilities"]
    assert c["slave_scan"] and c["read_only"] and not c["register_discovery"]
