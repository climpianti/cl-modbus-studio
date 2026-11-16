"""End-to-end real TCP on loopback: scanner -> transport -> shipped simulator.

Only inter-probe sleeping is virtualized in most tests. Wire encoding, sockets,
framing, timeouts and cancellation use real asyncio streams.
"""
import asyncio
from contextlib import asynccontextmanager
import struct
import time

import pytest

from custom_components.cl_modbus_studio.discovery import ScanRequest
from custom_components.cl_modbus_studio.engine import EndpointEngine
from custom_components.cl_modbus_studio.models import Endpoint, StudioError
from custom_components.cl_modbus_studio.transport import TcpReadTransport
from test_discovery import Clock, scan_request
from test_shipped_simulator import simulator


@asynccontextmanager
async def gateway(*, exceptions=None, silent=(), ignore_unit=False):
    tasks = set()
    requests = []
    async def handle(reader, writer):
        task = asyncio.current_task()
        tasks.add(task)
        # Track active connections to ensure scanner never overlaps them.
        requests.append(time.monotonic())
        try:
            await simulator.serve_client(reader, writer, {1, 5}, exception_units=exceptions,
                                         silent_units=silent, ignore_unit_id=ignore_unit)
        finally: tasks.discard(task)
    listener = await asyncio.start_server(handle, "127.0.0.1", 0)
    endpoint = Endpoint("Loopback gateway", "127.0.0.1", listener.sockets[0].getsockname()[1], .5)
    try:
        yield endpoint, requests, tasks
    finally:
        listener.close()
        await listener.wait_closed()
        for task in tuple(tasks): task.cancel()
        await asyncio.gather(*tuple(tasks), return_exceptions=True)


async def run_scan(endpoint, **changes):
    clock = Clock()
    engine = EndpointEngine(endpoint, clock=clock)
    engine.scanner._sleep = clock.sleep
    engine.scanner.start(scan_request(timeout=.5, **changes), "installer")
    await engine.scanner._task
    return engine


async def test_real_tcp_valid_exception_gateway_and_silent_slave():
    async with gateway(exceptions={2: 2}, silent={4}) as (endpoint, calls, _):
        engine = await run_scan(endpoint)
        result = engine.scanner.snapshot()
        assert [r["status"] for r in result["results"]] == ["valid", "modbus_exception", "gateway_no_response", "no_response", "valid"]
        assert result["counts"]["valid"] == 2 and len(calls) == 5
        assert result["results"][1]["exception_code"] == 2
        assert result["results"][3]["elapsed_ms"] >= 0
        assert engine.logs()[2]["detail"] == 11


@pytest.mark.parametrize("function", [1, 2, 3, 4])
async def test_scan_all_four_read_functions_over_real_tcp(function):
    async with gateway() as (endpoint, calls, _):
        engine = await run_scan(endpoint, end_id=1, function=function, count=8)
        row = engine.scanner.snapshot()["results"][0]
        assert row["status"] == "valid" and len(row["values"]) == 8
        assert len(calls) == 1
        assert engine.logs()[0]["function"] == function


async def test_tcp_device_ignoring_unit_id_not_counted_as_distinct_devices():
    async with gateway(ignore_unit=True) as (endpoint, calls, _):
        engine = await run_scan(endpoint, end_id=3, address=1)
        result = engine.scanner.snapshot()
        assert result["identical_value_groups"] == [[1, 2, 3]]
        assert result["counts"]["valid"] == 3
        assert "device_count" not in result


async def test_repeated_gateway_0b_does_not_prevent_id5():
    async with gateway() as (endpoint, calls, _):
        engine = await run_scan(endpoint, start_id=2)
        result = engine.scanner.snapshot()
        assert result["completed"] == 4 and result["results"][-1]["unit_id"] == 5
        assert result["results"][-1]["status"] == "valid"


async def test_real_tcp_stop_closes_silent_socket():
    async with gateway(silent={1}) as (endpoint, calls, tasks):
        engine = EndpointEngine(endpoint)
        job = engine.scanner.start(scan_request(timeout=5), "installer")
        for _ in range(100):
            if calls: break
            await asyncio.sleep(.005)
        assert calls
        stopped = await engine.scanner.stop(job["scan_id"])
        await asyncio.sleep(.03)
        assert stopped["state"] == "cancelled" and not tasks
        assert len(calls) == 1 and not engine.status()["busy"]


async def test_real_tcp_delay_between_probe_connections():
    async with gateway() as (endpoint, calls, _):
        engine = EndpointEngine(endpoint)
        engine.scanner.start(scan_request(end_id=2, delay=1), "installer")
        await engine.scanner._task
        assert len(calls) == 2 and calls[1] - calls[0] >= .99


async def test_real_tcp_lease_expires_without_a_second_probe():
    async with gateway() as (endpoint, calls, _):
        engine = EndpointEngine(endpoint)
        engine.scanner._lease_seconds = .1
        engine.scanner.start(scan_request(end_id=2), "installer")
        await engine.scanner._task
        assert engine.scanner.snapshot()["reason"] == "scan_lease_expired"
        assert len(calls) == 1
