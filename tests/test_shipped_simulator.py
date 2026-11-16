"""Verify the actual simulator distributed with the repository."""
import asyncio
from contextlib import asynccontextmanager
import importlib.util
from pathlib import Path
import struct

from custom_components.cl_modbus_studio.codec import decode_registers
from custom_components.cl_modbus_studio.models import Endpoint
from custom_components.cl_modbus_studio.transport import TcpReadTransport
from test_models import req

spec=importlib.util.spec_from_file_location("studio_simulator",Path(__file__).resolve().parents[1]/"tools"/"simulator.py")
simulator=importlib.util.module_from_spec(spec)
spec.loader.exec_module(simulator)


@asynccontextmanager
async def fixture():
    listener=await asyncio.start_server(lambda r,w:simulator.serve_client(r,w,1),"127.0.0.1",0)
    endpoint=Endpoint("Bench simulator","127.0.0.1",listener.sockets[0].getsockname()[1],.5)
    try: yield endpoint
    finally: listener.close();await listener.wait_closed();await asyncio.sleep(.01)


async def test_shipped_simulator_documented_registers():
    async with fixture() as endpoint:
        result=await TcpReadTransport().read(endpoint,req(count=8))
    assert 235<=result.values[0]<=239
    assert result.values[1:]==[487,2301,118,2000,0x41cc,0,65535]


async def test_shipped_simulator_float_example():
    request=req(address=5,count=2,data_type="float32")
    async with fixture() as endpoint:
        result=await TcpReadTransport().read(endpoint,request)
    assert decode_registers(result.values,request)["rows"][0]["value"]==25.5


async def test_shipped_simulator_rejects_write():
    async with fixture() as endpoint:
        reader,writer=await asyncio.open_connection(endpoint.host,endpoint.port)
        writer.write(bytes.fromhex("000100000006010600000001"));await writer.drain()
        response=await asyncio.wait_for(reader.readexactly(9),timeout=.5)
        writer.close();await writer.wait_closed()
    assert response==bytes.fromhex("000100000003018601")
