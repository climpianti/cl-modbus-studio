import asyncio
from types import SimpleNamespace
import pytest
from custom_components.cl_modbus_studio.engine import EndpointEngine
from custom_components.cl_modbus_studio.models import Endpoint, StudioError
from custom_components.cl_modbus_studio.transport import WireResult
from test_models import req


class Clock:
    def __init__(self): self.now=100.0
    def __call__(self): return self.now
    def tick(self,seconds=1.1): self.now+=seconds


class Transport:
    def __init__(self,exception=None,gate=None): self.calls=0;self.exception=exception;self.gate=gate
    async def read(self,endpoint,request):
        self.calls+=1
        if self.gate: await self.gate.wait()
        if self.exception: raise self.exception
        return WireResult(list(range(request.count)),10,"tx","rx")


def engine(**kwargs):
    return EndpointEngine(Endpoint("Fixture","192.168.1.25"),**kwargs)


async def test_read_rate_limit_across_users():
    clock=Clock();transport=Transport();eng=engine(transport=transport,clock=clock)
    first=await eng.read(req(),"luigi")
    assert first["values"]==[0,1]
    with pytest.raises(StudioError) as exc: await eng.read(req(),"other-admin")
    assert exc.value.code=="rate_limited" and transport.calls==1
    assert "1 s" in str(exc.value)
    clock.tick();await eng.read(req(),"other-admin")
    assert eng.status()["reads"]==2


async def test_native_hub_rate_limit_message_and_interval():
    clock = Clock()
    transport = Transport()
    endpoint = Endpoint.from_dict({"name": "Fixture", "transport": "native_hub", "hub_name": "serial"})
    engine = EndpointEngine(endpoint, transport=transport, clock=clock)

    await engine.read(req(), "admin")
    clock.tick(1.5)
    with pytest.raises(StudioError, match="2 s") as exc:
        await engine.read(req(), "admin")
    assert exc.value.code == "rate_limited"
    assert transport.calls == 1

    clock.tick(0.5)
    await engine.read(req(), "admin")
    assert transport.calls == 2


async def test_no_concurrent_requests_or_queue():
    gate=asyncio.Event();transport=Transport(gate=gate);eng=engine(transport=transport)
    task=asyncio.create_task(eng.read(req(),"first"));await asyncio.sleep(0)
    with pytest.raises(StudioError) as exc: await eng.read(req(unit_id=2),"second")
    assert exc.value.code=="busy" and transport.calls==1
    gate.set();await task


async def test_three_failures_circuit_breaker():
    clock=Clock();transport=Transport(exception=StudioError("timeout","timeout"));eng=engine(transport=transport,clock=clock)
    for i in range(3):
        with pytest.raises(StudioError): await eng.read(req(),"luigi")
        clock.tick()
    with pytest.raises(StudioError) as exc: await eng.read(req(),"luigi")
    assert exc.value.code=="cooldown" and transport.calls==3
    clock.tick(31);transport.exception=None
    await eng.read(req(),"luigi")
    assert eng.status()["consecutive_failures"]==0 and eng.status()["errors"]==3


async def test_illegal_address_does_not_lock_out_valid_read():
    clock=Clock();transport=Transport(exception=StudioError("modbus_exception","Bad address",detail=2));eng=engine(transport=transport,clock=clock)
    for i in range(4):
        with pytest.raises(StudioError): await eng.read(req(),"luigi")
        clock.tick()
    assert eng.status()["cooldown_seconds"]==0


async def test_log_memory_bounded():
    clock=Clock();eng=engine(transport=Transport(),clock=clock)
    for i in range(130):
        await eng.read(req(),str(i));clock.tick()
    assert len(eng.logs())==100
    assert eng.logs()[0]["user_id"]=="30"


async def test_unload_cancels_active_request():
    eng=engine(transport=Transport(gate=asyncio.Event()))
    task=asyncio.create_task(eng.read(req(),"luigi"));await asyncio.sleep(0)
    await eng.close()
    assert task.cancelled() and eng.status()["busy"] is False
    with pytest.raises(StudioError) as exc: await eng.read(req(),"luigi")
    assert exc.value.code=="not_loaded"
    assert eng.logs()[-1]["status"]=="cancelled"
