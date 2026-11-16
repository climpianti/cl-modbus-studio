"""Small read-only Modbus TCP simulator for bench tests. Never a production server.

Default: loopback only. For testing from HA, explicitly bind your test PC's
private LAN address and allow TCP 1502 from HA in the PC firewall.
"""
from __future__ import annotations
import argparse
import asyncio
import ipaddress
import logging
import struct
import time

LOGGER=logging.getLogger("cl_modbus_simulator")


def register_map():
    # 0: example temperature x10; 1: relative humidity x10; 2: voltage x10.
    return [235+int(time.monotonic())%5,487,2301,118,2000,0x41CC,0,65535]+list(range(8,32))


async def serve_client(reader,writer,unit_id, *, exception_units=None, silent_units=(), ignore_unit_id=False):
    units = {unit_id} if isinstance(unit_id, int) else set(unit_id)
    exception_units = exception_units or {}
    try:
        while True:
            async with asyncio.timeout(10):
                header=await reader.readexactly(7)
                tid,protocol,length,unit=struct.unpack(">HHHB",header)
                if protocol!=0 or not 2<=length<=254: return
                pdu=await reader.readexactly(length-1)
                fc=pdu[0]
                if unit in silent_units:
                    await reader.read()  # Client timeout/stop closes this connection.
                    return
                if unit in exception_units:
                    result=bytes([fc|0x80,exception_units[unit]])
                elif unit not in units and not ignore_unit_id:
                    result=bytes([fc|0x80,11])
                elif fc not in (1,2,3,4):
                    result=bytes([fc|0x80,1])
                elif len(pdu)!=5:
                    result=bytes([fc|0x80,3])
                else:
                    address,count=struct.unpack(">HH",pdu[1:])
                    if count==0 or address+count>32:
                        result=bytes([fc|0x80,2])
                    elif fc in (3,4):
                        registers=register_map()[address:address+count]
                        result=bytes([fc,2*count])+struct.pack(">"+"H"*count,*registers)
                    else:
                        payload=bytearray((count+7)//8)
                        for i in range(count):
                            if (address+i)%3==0: payload[i//8] |= 1<<(i%8)
                        result=bytes([fc,len(payload)])+payload
                writer.write(struct.pack(">HHHB",tid,0,len(result)+1,unit)+result)
                await writer.drain()
    except (asyncio.IncompleteReadError,TimeoutError,ConnectionError):
        pass
    finally:
        writer.close()
        try: await writer.wait_closed()
        except OSError: pass


async def main(bind,port,unit, *, exception_units=None, silent_units=(), ignore_unit_id=False):
    server=await asyncio.start_server(lambda r,w:serve_client(r,w,unit,
        exception_units=exception_units, silent_units=silent_units, ignore_unit_id=ignore_unit_id),bind,port)
    print(f"SIMULATORE / nessun dispositivo reale / {bind}:{port} / Unit {unit} / offset 0-31",flush=True)
    async with server: await server.serve_forever()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=1502)
    parser.add_argument("--unit",type=int,default=1)
    parser.add_argument("--units",help="Comma-separated valid Unit IDs, e.g. 1,5")
    parser.add_argument("--exception",action="append",default=[],help="Unit:decimal exception, e.g. 2:2; repeatable")
    parser.add_argument("--silent",default="",help="IDs that deliberately do not reply, e.g. 4")
    parser.add_argument("--ignore-unit-id",action="store_true",help="Simulate a TCP server responding to every ID")
    args=parser.parse_args()
    ip=ipaddress.ip_address(args.bind)
    if not (ip.is_loopback or any(ip in ipaddress.ip_network(net) for net in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","fc00::/7"))): parser.error("Usare loopback o un IP privato esplicito; wildcard e WAN non consentiti.")
    if not 1<=args.port<=65535 or not (1<=args.unit<=247 or args.unit==255): parser.error("Porta o Unit ID fuori limite.")
    try:
        units = {int(x) for x in args.units.split(",")} if args.units else {args.unit}
        silent = {int(x) for x in args.silent.split(",") if x}
        exceptions = dict(tuple(int(x) for x in item.split(":")) for item in args.exception)
        if any(not (1 <= x <= 247 or x == 255) for x in units | silent | exceptions.keys()):
            parser.error("ID ammessi 1-247 e 255.")
        if any(code not in (1,2,3,4,5,6,10,11) for code in exceptions.values()):
            parser.error("Codici eccezione ammessi: 1,2,3,4,5,6,10,11.")
    except (ValueError, TypeError):
        parser.error("Formato elenco non valido: usare --units 1,5 --exception 2:2 --silent 4")
    try: asyncio.run(main(args.bind,args.port,units,exception_units=exceptions,
                          silent_units=silent,ignore_unit_id=args.ignore_unit_id))
    except KeyboardInterrupt: pass
