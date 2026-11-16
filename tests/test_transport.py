"""Actual TCP loopback tests against an independent, minimal server fixture."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
import struct
import pytest
from custom_components.cl_modbus_studio.models import Endpoint, StudioError
from custom_components.cl_modbus_studio.transport import TcpReadTransport
from test_models import req


@asynccontextmanager
async def server(reply=None, *, delay=0, fragmented=False):
    requests=[]; tasks=set()
    async def handle(reader,writer):
        task=asyncio.current_task();tasks.add(task)
        try:
            frame=await reader.readexactly(12); requests.append(frame)
            tid,proto,length,unit,fc,start,count=struct.unpack(">HHHBBHH",frame)
            if delay: await asyncio.sleep(delay)
            if reply is None:
                pdu=bytes([fc,count*2])+b"".join(struct.pack(">H",start+i) for i in range(count))
                output=struct.pack(">HHHB",tid,0,len(pdu)+1,unit)+pdu
            else: output=reply(tid,unit,fc,start,count)
            if fragmented:
                for byte in output:
                    writer.write(bytes([byte]));await writer.drain();await asyncio.sleep(.0001)
            else:
                writer.write(output);await writer.drain()
        except (asyncio.IncompleteReadError,ConnectionError): pass
        finally:
            writer.close()
            try: await writer.wait_closed()
            except OSError: pass
            tasks.discard(task)
    listener=await asyncio.start_server(handle,"127.0.0.1",0)
    # Test-only construction bypasses UI private-LAN validation.
    endpoint=Endpoint("Loopback fixture","127.0.0.1",listener.sockets[0].getsockname()[1],.5)
    try: yield endpoint,requests
    finally:
        listener.close();await listener.wait_closed()
        for task in list(tasks): task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)


def packet(base_tid,base_unit,pdu,**kwargs):
    return struct.pack(">HHHB",kwargs.get("tid",base_tid),kwargs.get("protocol",0),kwargs.get("length",len(pdu)+1),kwargs.get("unit",base_unit))+pdu


@pytest.mark.parametrize("function", [3,4])
async def test_live_read_registers(function):
    async with server() as (ep,requests):
        result=await TcpReadTransport().read(ep,req(function=function,address=100,count=4))
    assert result.values==[100,101,102,103]
    assert len(requests)==1
    assert requests[0][2:]==bytes.fromhex(f"0000000601{function:02x}00640004")
    assert result.elapsed_ms>=0 and result.tx and result.rx


@pytest.mark.parametrize("function", [1,2])
async def test_live_read_bits_lsb_and_ignore_padding(function):
    async with server(lambda tid,u,f,a,c:packet(tid,u,bytes([f,2,0b10000101,0b11111101]))) as (ep,_):
        result=await TcpReadTransport().read(ep,req(function=function,count=10))
    assert result.values==[True,False,True,False,False,False,False,True,True,False]


async def test_fragmented_tcp_response():
    async with server(fragmented=True) as (ep,_):
        result=await TcpReadTransport().read(ep,req(address=12,count=8))
    assert result.values==list(range(12,20))


@pytest.mark.parametrize("mutation", [
 {"tid":65536}, {"protocol":1}, {"length":2}, {"length":255}, {"unit":9},
])
async def test_invalid_mbap(mutation):
    def response(tid,u,f,a,c):
        change={**mutation}
        if "tid" in change: change["tid"]=(tid+1)%65536
        return packet(tid,u,bytes([f,4,0,1,0,2]),**change)
    async with server(response) as (ep,_):
        with pytest.raises(StudioError,match="MBAP") as exc: await TcpReadTransport().read(ep,req())
    assert exc.value.code=="invalid_response"


@pytest.mark.parametrize("pdu", [b"\x04\x04\x00\x01\x00\x02",b"\x03\x02\x00\x01",b"\x03\x06\x00\x01\x00\x02",b"\x83\x02\x00"])
async def test_bad_pdu(pdu):
    async with server(lambda tid,u,f,a,c:packet(tid,u,pdu)) as (ep,_):
        with pytest.raises(StudioError) as exc: await TcpReadTransport().read(ep,req())
    assert exc.value.code=="invalid_response"


@pytest.mark.parametrize("code", [1,2,3,4,5,6,10,11,99])
async def test_modbus_exceptions(code):
    async with server(lambda tid,u,f,a,c:packet(tid,u,bytes([f|128,code]))) as (ep,_):
        with pytest.raises(StudioError) as exc: await TcpReadTransport().read(ep,req())
    assert exc.value.code=="modbus_exception" and exc.value.detail==code


async def test_timeout_no_retry():
    async with server(delay=1) as (ep,requests):
        with pytest.raises(StudioError) as exc: await TcpReadTransport().read(replace(ep,timeout=.02),req())
    assert exc.value.code=="timeout" and len(requests)==1


async def test_truncated_response():
    async with server(lambda tid,u,f,a,c:packet(tid,u,b"\x03\x04\x00",length=7)) as (ep,_):
        with pytest.raises(StudioError) as exc: await TcpReadTransport().read(ep,req())
    assert exc.value.code=="invalid_response"


async def test_refused_connection():
    listener=await asyncio.start_server(lambda r,w:None,"127.0.0.1",0)
    port=listener.sockets[0].getsockname()[1];listener.close();await listener.wait_closed()
    with pytest.raises(StudioError) as exc: await TcpReadTransport().read(Endpoint("Test","127.0.0.1",port,.2),req())
    assert exc.value.code=="connection_failed"


@pytest.mark.parametrize("function", [0,5,6,15,16,22,23,43])
async def test_transport_cannot_construct_writes_or_other_function(function):
    async with server() as (ep,requests):
        with pytest.raises(StudioError): await TcpReadTransport().read(ep,replace(req(),function=function))
    assert requests==[]


async def test_cancel_releases_socket():
    async with server(delay=1) as (ep,requests):
        task=asyncio.create_task(TcpReadTransport().read(ep,req()))
        while not requests: await asyncio.sleep(.001)
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
