"""Slave Scan commissioning logic. Fast clock; no access to a real LAN."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from custom_components.cl_modbus_studio.discovery import ScanRequest, classify_error
from custom_components.cl_modbus_studio.engine import EndpointEngine
from custom_components.cl_modbus_studio.models import Endpoint, StudioError
from custom_components.cl_modbus_studio.transport import WireResult
from test_engine import req


def scan_request(**kwargs):
    return ScanRequest.from_dict({"start_id": 1, "end_id": 5, "function": 3,
        "address": 0, "count": 1, "maintenance_confirmed": True, **kwargs})


class Clock:
    def __init__(self): self.now = 100.0
    def __call__(self): return self.now
    async def sleep(self, seconds):
        self.now += seconds
        await asyncio.sleep(0)


class FixtureTransport:
    def __init__(self, outcomes=None, gate=None):
        self.outcomes = outcomes or {}
        self.requests = []
        self.gate = gate
    async def read(self, endpoint, request):
        self.requests.append((endpoint, request))
        if self.gate: await self.gate.wait()
        value = self.outcomes.get(request.unit_id, [request.unit_id])
        if callable(value): value = value()
        if isinstance(value, Exception): raise value
        return WireResult(value, 12.5, "tx", "rx")


def fixture(outcomes=None, gate=None):
    clock = Clock()
    transport = FixtureTransport(outcomes, gate)
    engine = EndpointEngine(Endpoint("Bench", "192.168.1.10"), transport=transport, clock=clock)
    engine.scanner._sleep = clock.sleep
    engine.scanner._lease_seconds = 10000
    return engine, transport, clock


async def finish(engine, config=None, **kwargs):
    engine.scanner.start(config or scan_request(), "installer", **kwargs)
    await engine.scanner._task
    return engine.scanner.snapshot()


@pytest.mark.parametrize("changes", [
    {"start_id": 0}, {"end_id": 248}, {"start_id": 255}, {"end_id": 255},
    {"start_id": True}, {"end_id": 1.5}, {"start_id": 10, "end_id": 9},
    {"function": 5}, {"function": 6}, {"function": 16}, {"function": 23},
    {"function": 43}, {"address": -1}, {"address": 65536}, {"address": "0"},
    {"count": 0}, {"count": 9}, {"count": True}, {"address": 65535, "count": 2},
    {"timeout": 0.1}, {"timeout": 6}, {"timeout": float("nan")}, {"timeout": True},
    {"delay": 0.9}, {"delay": 6}, {"delay": "1"}, {"retries": 2}, {"retries": -1},
    {"retries": True}, {"host": "192.168.1.100"}, {"raw_pdu": "010600000001"},
    {"maintenance_confirmed": False}, {"maintenance_confirmed": "true"},
    {"address_mode": "auto"}, {"address_mode": []},
])
def test_scan_rejects_unsafe_input(changes):
    with pytest.raises(StudioError): scan_request(**changes)


@pytest.mark.parametrize("payload", [None, [], "text", 10])
def test_non_object_request(payload):
    with pytest.raises(StudioError): ScanRequest.from_dict(payload)


@pytest.mark.parametrize("function,reference", [(1, 1), (2, 10001), (3, 40001), (4, 30001)])
def test_scan_address_mapping(function, reference):
    request = scan_request(function=function, address=reference, address_mode="reference")
    assert request.read_request(7).address == 0
    assert request.read_request(7).unit_id == 7
    assert request.read_request(7).function == function


def test_safe_defaults_and_limits():
    config = ScanRequest.from_dict({"maintenance_confirmed": True})
    assert config.start_id == 1 and config.end_id == 32
    assert config.timeout == 1.5 and config.delay == 1 and config.retries == 0
    assert scan_request(address=65535).read_request(247).address == 65535


@pytest.mark.parametrize("error,expected", [
    (StudioError("timeout", "no reply"), "no_response"),
    (StudioError("no_valid_reply", "HA returned None"), "no_response"),
    (StudioError("modbus_exception", "invalid function", detail=1), "modbus_exception"),
    (StudioError("modbus_exception", "invalid address", detail=2), "modbus_exception"),
    (StudioError("modbus_exception", "path", detail=10), "gateway_path"),
    (StudioError("modbus_exception", "missing", detail=11), "gateway_no_response"),
    (StudioError("connection_failed", "closed"), "transport_error"),
    (StudioError("invalid_response", "wrong tid"), "transport_error"),
])
def test_classify_errors(error, expected):
    assert classify_error(error)[0] == expected


async def test_sequential_results_and_no_device_count():
    engine, transport, _ = fixture({
        2: StudioError("modbus_exception", "Bad address", detail=2),
        3: StudioError("modbus_exception", "Gateway", detail=11),
        4: StudioError("timeout", "No reply"),
        5: StudioError("modbus_exception", "Path", detail=10),
    })
    result = await finish(engine)
    assert [r[1].unit_id for r in transport.requests] == [1, 2, 3, 4, 5]
    assert [r["status"] for r in result["results"]] == ["valid", "modbus_exception", "gateway_no_response", "no_response", "gateway_path"]
    assert result["counts"]["valid"] == 1 and result["state"] == "completed"
    assert "device_count" not in result
    assert result["results"][2]["exception_code"] == 11
    assert result["completed"] == result["total"] == 5
    assert all(r[1].function in (1, 2, 3, 4) for r in transport.requests)


@pytest.mark.parametrize("miss", [StudioError("timeout", "No reply"), StudioError("modbus_exception", "No target", detail=11)])
async def test_absent_ids_do_not_hide_later_slave(miss):
    engine, _, _ = fixture({i: miss for i in range(1, 5)})
    result = await finish(engine)
    assert result["results"][-1]["unit_id"] == 5
    assert result["results"][-1]["status"] == "valid"
    assert engine.status()["cooldown_seconds"] == 0


async def test_full_scan_excludes_broadcast_and_reserved_ids():
    engine, transport, _ = fixture()
    result = await finish(engine, scan_request(end_id=247))
    assert result["completed"] == 247 and result["state"] == "completed"
    assert [r.unit_id for _, r in transport.requests] == list(range(1, 248))
    assert len(engine.logs()) == 100  # full result kept separately; logs stay bounded


async def test_retry_misses_only_and_attempt_history():
    count = 0
    def first_fails():
        nonlocal count
        count += 1
        return StudioError("timeout", "No reply") if count == 1 else [42]
    engine, transport, _ = fixture({1: first_fails, 2: StudioError("modbus_exception", "bad", detail=2), 3: StudioError("modbus_exception", "missing", detail=11)})
    result = await finish(engine, scan_request(end_id=3, retries=1))
    assert [r.unit_id for _, r in transport.requests] == [1, 1, 2, 3, 3]
    assert result["results"][0]["status"] == "valid"
    assert result["results"][0]["attempts"][0]["status"] == "no_response"
    assert result["attempts_sent"] == 5


async def test_timeout_is_local_to_scan_and_delay_is_after_response():
    engine, transport, clock = fixture()
    initial = clock.now
    await finish(engine, scan_request(end_id=3, timeout=.7, delay=2))
    assert clock.now - initial >= 4
    assert all(endpoint.timeout == .7 for endpoint, _ in transport.requests)
    assert engine.endpoint.timeout == 3


@pytest.mark.parametrize("err", [StudioError("connection_failed", "closed"), StudioError("invalid_response", "bad"), StudioError("modbus_exception", "busy", detail=6), StudioError("modbus_exception", "path", detail=10)])
async def test_serious_errors_stop_after_three(err):
    engine, transport, _ = fixture({i: err for i in range(1, 6)})
    result = await finish(engine)
    assert result["state"] == "aborted" and result["reason"] == "cooldown"
    assert len(transport.requests) == 3 and result["completed"] == 3


async def test_reservation_is_immediate_and_stop_before_first_instruction():
    engine, transport, _ = fixture()
    result = engine.scanner.start(scan_request(), "installer")
    assert transport.requests == [] and engine.status()["scan_active"]
    with pytest.raises(StudioError, match="Slave Scan"):
        await engine.read(req(), "other-admin")
    with pytest.raises(StudioError): engine.scanner.start(scan_request(), "other-admin")
    stopped = await engine.scanner.stop(result["scan_id"])
    assert stopped["state"] == "cancelled" and stopped["completed"] == 0
    assert not engine.status()["scan_active"] and transport.requests == []
    await engine.read(req(), "installer")


async def test_reservation_remains_during_pauses():
    engine, _, clock = fixture()
    gate = asyncio.Event()
    async def sleep(seconds):
        await gate.wait()
        clock.now += seconds
    engine.scanner._sleep = sleep
    engine.scanner.start(scan_request(), "installer")
    await asyncio.sleep(0)
    assert engine.scanner.snapshot()["completed"] == 1 and not engine.status()["busy"]
    with pytest.raises(StudioError) as error: await engine.read(req(), "installer")
    assert error.value.code == "scan_active"
    await engine.scanner.stop()


async def test_start_during_read_is_rejected():
    gate = asyncio.Event()
    engine, _, _ = fixture(gate=gate)
    task = asyncio.create_task(engine.read(req(), "installer"))
    await asyncio.sleep(0)
    with pytest.raises(StudioError) as error: engine.scanner.start(scan_request(), "installer")
    assert error.value.code == "busy"
    gate.set()
    await task


async def test_unload_cancels_pending_wire_request():
    engine, transport, _ = fixture(gate=asyncio.Event())
    engine.scanner.start(scan_request(), "installer")
    await asyncio.sleep(0)
    await engine.close()
    assert len(transport.requests) == 1
    assert engine.scanner.snapshot()["reason"] == "entry_unloaded"
    assert not engine.status()["busy"] and not engine.status()["scan_active"]
    assert engine.logs()[-1]["status"] == "cancelled"


async def test_stale_stop_does_not_cancel_new_job():
    engine, _, _ = fixture()
    first = await finish(engine, scan_request(end_id=1))
    second = engine.scanner.start(scan_request(), "installer")
    with pytest.raises(StudioError): await engine.scanner.stop(first["scan_id"])
    assert engine.scanner.snapshot()["scan_id"] == second["scan_id"]
    await engine.scanner.stop()


async def test_expired_lease_stops_without_another_probe():
    engine, transport, _ = fixture()
    engine.scanner._lease_seconds = .6
    result = await finish(engine)
    assert result["state"] == "expired" and result["reason"] == "scan_lease_expired"
    assert len(transport.requests) == 1 and not engine.status()["scan_active"]


async def test_time_budget_stops_even_with_long_lease():
    engine, transport, _ = fixture()
    engine.scanner._max_seconds = 1.5
    result = await finish(engine)
    assert result["reason"] == "scan_time_limit" and len(transport.requests) == 2


async def test_heartbeat_requires_owner_and_matching_session():
    engine, _, clock = fixture()
    engine.scanner._lease_seconds = 3
    job = engine.scanner.start(scan_request(), "installer")
    with pytest.raises(StudioError) as err: engine.scanner.heartbeat(job["scan_id"], "other")
    assert err.value.code == "scan_owner_required"
    with pytest.raises(StudioError): engine.scanner.heartbeat("stale", "installer")
    clock.now += 2
    engine.scanner.heartbeat(job["scan_id"], "installer")
    assert engine.scanner.snapshot()["lease_seconds_remaining"] == 3
    clock.now += 4
    with pytest.raises(StudioError) as err: engine.scanner.heartbeat(job["scan_id"], "installer")
    assert err.value.code == "scan_lease_expired"
    await engine.scanner._task
    assert engine.scanner.snapshot()["reason"] == "scan_lease_expired"


async def test_permission_rechecked_before_each_probe():
    engine, transport, _ = fixture()
    calls = 0
    async def authorize():
        nonlocal calls
        calls += 1
        if calls == 3: raise StudioError("unauthorized", "Revoked")
    result = await finish(engine, authorize=authorize)
    assert result["state"] == "aborted" and result["reason"] == "unauthorized"
    assert len(transport.requests) == 2


async def test_identical_values_warn_but_do_not_merge_devices():
    engine, _, _ = fixture({1: [7], 2: [7], 3: [12], 4: [12]})
    result = await finish(engine)
    assert result["identical_value_groups"] == [[1, 2], [3, 4]]
    assert len(result["results"]) == 5
    json.dumps(result, allow_nan=False)
    result["results"][0]["values"][0] = 999
    assert engine.scanner.snapshot()["results"][0]["values"] == [7]


async def test_factory_failure_releases_reservation():
    engine, _, _ = fixture()
    def broken(coro, name): raise RuntimeError("fixture failure")
    engine.scanner._factory = broken
    with pytest.raises(RuntimeError): engine.scanner.start(scan_request(), "installer")
    assert not engine.status()["scan_active"]
    assert engine.scanner.snapshot()["reason"] == "task_start_failed"


async def test_closed_engine_cannot_scan():
    engine, _, _ = fixture()
    await engine.close()
    with pytest.raises(StudioError) as err: engine.scanner.start(scan_request(), "installer")
    assert err.value.code == "not_loaded"
