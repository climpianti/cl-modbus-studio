"""Native serial hub tests use a stand-in HA; never touch real USB hardware."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from types import ModuleType, SimpleNamespace
import sys
import pytest

from custom_components.cl_modbus_studio.models import Endpoint, ReadRequest, StudioError
from custom_components.cl_modbus_studio.engine import EndpointEngine
from custom_components.cl_modbus_studio.native_hub import NativeHubReadTransport


def readreq(**patch):
    return ReadRequest.from_dict({"function":3,"unit_id":1,"address":0,"count":2,
                                  "maintenance_confirmed":True,**patch})


class Response:
    def __init__(self, *, registers=None, bits=None, exception_code=None):
        self.registers = registers
        self.bits = bits
        self.exception_code = exception_code
    def isError(self):
        return self.exception_code is not None


class Hub:
    def __init__(self, response=None, port="/dev/ttyUSB0"):
        self.endpoint=("serial",port)
        self.response=response if response is not None else Response(registers=[125,65535])
        self.calls=[]
        self.lock=asyncio.Lock()
        self.concurrent=0
        self.peak=0
    async def async_pb_call(self, unit, address, count, use_call):
        async with self.lock:
            self.concurrent+=1
            self.peak=max(self.concurrent,self.peak)
            await asyncio.sleep(0.001)
            self.calls.append((unit,address,count,use_call))
            self.concurrent-=1
            return self.response


@pytest.fixture
def ha_modbus(monkeypatch):
    # Native HA Modbus constants are intentionally resolved at read-time only.
    modbus=ModuleType("homeassistant.components.modbus")
    modbus.__path__=[]
    const=ModuleType("homeassistant.components.modbus.const")
    const.DATA_MODBUS_HUBS="modbus"
    const.CALL_TYPE_COIL="read_coils"
    const.CALL_TYPE_DISCRETE="read_discrete_inputs"
    const.CALL_TYPE_REGISTER_HOLDING="read_holding_registers"
    const.CALL_TYPE_REGISTER_INPUT="read_input_registers"
    components=ModuleType("homeassistant.components")
    components.__path__=[]
    components.modbus=modbus
    ha=ModuleType("homeassistant")
    ha.__path__=[]
    ha.components=components
    modbus.const=const
    for name,obj in [("homeassistant",ha),("homeassistant.components",components),
                     ("homeassistant.components.modbus",modbus),
                     ("homeassistant.components.modbus.const",const)]:
        monkeypatch.setitem(sys.modules,name,obj)
    hub=Hub()
    hass=SimpleNamespace(data={"modbus":{"modbus_hub":hub}})
    return hass,hub


def native(**kw):
    return Endpoint.from_dict({"name":"RS485","transport":"native_hub","hub_name":"modbus_hub",**kw})


def test_legacy_tcp_unchanged_and_native_key():
    tcp=Endpoint.from_dict({"host":"192.168.1.5"})
    assert tcp.transport=="tcp" and tcp.key=="192.168.1.5:502"
    ep=native()
    assert ep.key=="hub:modbus_hub" and ep.host=="" and ep.port==0


@pytest.mark.parametrize("bad", ["", "../ttyUSB0", "/dev/ttyUSB0", "hub name", "a"*81, "http://hub", 123])
def test_hub_name_validation(bad):
    with pytest.raises(StudioError): native(hub_name=bad)


@pytest.mark.parametrize("transport", [None,"serial","rtu","serial_direct",[],0])
def test_forbidden_transports(transport):
    with pytest.raises(StudioError):
        Endpoint.from_dict({"name":"No","transport":transport,"host":"192.168.1.3"})


@pytest.mark.parametrize("function,field,result,operation", [
    (1,"bits",[True, False],"read_coils"),
    (2,"bits",[True,False],"read_discrete_inputs"),
    (3,"registers",[125,65535],"read_holding_registers"),
    (4,"registers",[125,65535],"read_input_registers"),
])
async def test_four_functions_route_through_existing_hub(ha_modbus,function,field,result,operation):
    hass,hub=ha_modbus
    hub.response=Response(**{field:result})
    engine=EndpointEngine(native(),hass=hass)
    output=await engine.read(readreq(function=function),"installer")
    assert output["values"]==result
    assert hub.calls==[(1,0,2,operation)]
    assert output["tx"]==output["rx"]==""  # raw serial frames unavailable
    await engine.close()


async def test_never_opens_a_second_serial_connection(ha_modbus,monkeypatch):
    hass,hub=ha_modbus
    called=[]
    def blocked(*args,**kw):
        called.append((args,kw))
        raise AssertionError("MUST NOT open serial port")
    import builtins
    monkeypatch.setattr(builtins,"open",blocked)
    transport=NativeHubReadTransport(hass)
    result=await transport.read(native(),readreq())
    assert result.values==[125,65535]
    assert not called


async def test_shares_native_hub_lock(ha_modbus):
    hass,hub=ha_modbus
    transport=NativeHubReadTransport(hass)
    await asyncio.gather(transport.read(native(),readreq()),transport.read(native(),readreq()))
    assert hub.peak==1


async def test_native_serial_path_is_advertised_read_only(ha_modbus):
    hass,hub=ha_modbus
    transport=NativeHubReadTransport(hass)
    assert transport.get_port("modbus_hub")=="/dev/ttyUSB0"


@pytest.mark.parametrize("status,result,expected", [
    ("missing",None,"hub_unavailable"),
    ("wrong_type",Response(registers=[3,4]),"hub_type"),
    ("no_response",None,"no_valid_reply"),
    ("bad_registers",Response(registers=[500000,2]),"invalid_response"),
    ("incomplete",Response(registers=[1]),"invalid_response"),
    ("exception",Response(exception_code=2),"modbus_exception"),
])
async def test_native_hub_errors(ha_modbus,status,result,expected):
    hass,hub=ha_modbus
    if status=="missing":
        hass.data["modbus"]={}
    elif status=="wrong_type":
        hub.endpoint=("tcp","192.168.1.4",502)
    elif status=="no_response":
        async def no_response(*args): return None
        hub.async_pb_call=no_response
    else:
        hub.response=result
    with pytest.raises(StudioError) as err:
        await NativeHubReadTransport(hass).read(native(),readreq())
    assert err.value.code==expected
    if status=="exception":
        assert err.value.detail==2


@pytest.mark.parametrize("unit", [0,248,255])
async def test_serial_forbids_broadcast_and_invalid_ids(ha_modbus,unit):
    hass,hub=ha_modbus
    request=replace(readreq(), unit_id=unit)
    with pytest.raises(StudioError) as err:
        await NativeHubReadTransport(hass).read(native(),request)
    assert err.value.code=="invalid_request" and hub.calls==[]


async def test_native_uses_configured_hub_timeout_not_asyncio_wait_for(ha_modbus,monkeypatch):
    hass,hub=ha_modbus
    async def delayed(*args):
        await asyncio.sleep(.05)
        return Response(registers=[125,65535])
    hub.async_pb_call=delayed
    transport=NativeHubReadTransport(hass)
    # Studio endpoint timeout is only a TCP setting and must not cancel the hub midframe.
    result=await transport.read(native(timeout=.5),readreq())
    assert result.values==[125,65535]

async def test_native_engine_minimum_two_second_spacing(ha_modbus):
    hass,hub=ha_modbus
    engine=EndpointEngine(native(),hass=hass)
    await engine.read(readreq(),"installer")
    assert engine.wait_seconds > 1.9
    with pytest.raises(StudioError) as err:
        await engine.read(readreq(),"installer")
    assert err.value.code=="rate_limited"
    assert len(hub.calls)==1
    await engine.close()


def test_runtime_diagnostics_reads_only_verified_hub_fields(ha_modbus):
    hass, hub = ha_modbus
    hub._pb_params = {"timeout": 5, "retries": 3, "port": "/dev/ttyUSB0"}
    hub._msg_wait = 0.030
    diagnostic = NativeHubReadTransport(hass).diagnostics("modbus_hub")
    assert diagnostic["timeout_s"] == 5
    assert diagnostic["retries_configured"] == 3
    assert diagnostic["message_wait_ms"] == 30
    assert diagnostic["source"] == "hub_runtime"
    assert diagnostic["timing_scope"] == "hub_call_total"
    assert "non" in diagnostic["retry_note"].lower()
    assert hub.calls == []  # Reading diagnostic metadata must never probe RS485.


def test_runtime_diagnostics_unknown_not_guessed(ha_modbus):
    hass, hub = ha_modbus
    diagnostic = NativeHubReadTransport(hass).diagnostics("modbus_hub")
    assert diagnostic["timeout_s"] is None
    assert diagnostic["retries_configured"] is None
    assert diagnostic["message_wait_ms"] is None
    assert diagnostic["source"] == "unavailable"
    hub._pb_params = {"timeout": "5", "retries": True}
    hub._msg_wait = float("nan")
    invalid = NativeHubReadTransport(hass).diagnostics("modbus_hub")
    assert invalid["timeout_s"] is None
    assert invalid["retries_configured"] is None
    assert invalid["message_wait_ms"] is None


async def test_none_native_reply_has_ambiguous_cause_and_timed_log(ha_modbus):
    hass, hub = ha_modbus
    async def no_valid_reply(*args):
        await asyncio.sleep(0.001)
        return None
    hub.async_pb_call = no_valid_reply
    engine = EndpointEngine(native(), hass=hass)
    with pytest.raises(StudioError) as err:
        await engine.read(readreq(), "installer")
    assert err.value.code == "no_valid_reply"
    assert "possibile" in err.value.message
    log = engine.logs()[0]
    assert log["status"] == "no_valid_reply"
    assert log["diagnostic_category"] == "nessuna_risposta_valida"
    assert log["elapsed_ms"] >= 0
    assert engine.status()["consecutive_failures"] == 1
    await engine.close()
