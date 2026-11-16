"""Minimal async Modbus TCP transport, deliberately read-only.

Only FC01, FC02, FC03 and FC04 are constructible. No generic PDU, raw-send,
write, RTU or broadcast API is exposed. No dependency on HA's PyModbus pin.
A short-lived connection is closed after every request (including errors).
"""
from __future__ import annotations
import asyncio
from dataclasses import dataclass
import secrets
import struct
import time

from .models import Endpoint, ReadRequest, StudioError

EXCEPTIONS = {
    1: "Illegal Function: funzione non supportata.",
    2: "Illegal Data Address: intervallo non disponibile.",
    3: "Illegal Data Value: quantita o parametro non accettato.",
    4: "Server Device Failure: errore del dispositivo.",
    5: "Acknowledge: richiesta in elaborazione.",
    6: "Server Device Busy: dispositivo occupato.",
    10: "Gateway Path Unavailable: percorso gateway non disponibile.",
    11: "Gateway Target Failed to Respond: nessuna risposta dal dispositivo.",
}


@dataclass(frozen=True)
class WireResult:
    values: list[int | bool]
    elapsed_ms: float
    tx: str
    rx: str


class TcpReadTransport:
    """Bounded MBAP transaction with strict response correlation/length checks."""
    async def read(self, endpoint: Endpoint, request: ReadRequest) -> WireResult:
        # Defense in depth: enforce the allowlist even for internally built requests.
        if request.function not in (1, 2, 3, 4) or not (1 <= request.unit_id <= 247 or request.unit_id == 255):
            raise StudioError("invalid_request", "Operazione non consentita.")
        maximum = 256 if request.function <= 2 else 64
        if not 1 <= request.count <= maximum or not 0 <= request.address <= 65535 or request.address + request.count > 65536:
            raise StudioError("invalid_request", "Intervallo fuori limite.")
        transaction = secrets.randbelow(65536)
        tx = struct.pack(">HHHBBHH", transaction, 0, 6, request.unit_id,
                         request.function, request.address, request.count)
        writer = None
        started = time.monotonic()
        try:
            async with asyncio.timeout(endpoint.timeout):
                reader, writer = await asyncio.open_connection(endpoint.host, endpoint.port)
                writer.write(tx)
                await writer.drain()
                header = await reader.readexactly(7)
                tid, protocol, length, unit = struct.unpack(">HHHB", header)
                if tid != transaction or protocol != 0 or unit != request.unit_id or not 3 <= length <= 254:
                    raise StudioError("invalid_response", "Intestazione MBAP incoerente; connessione chiusa.")
                pdu = await reader.readexactly(length - 1)
                if pdu[0] == (request.function | 0x80):
                    if len(pdu) != 2:
                        raise StudioError("invalid_response", "Risposta di eccezione malformata.")
                    raise StudioError("modbus_exception", EXCEPTIONS.get(pdu[1], "Eccezione Modbus non riconosciuta."), detail=pdu[1])
                if pdu[0] != request.function:
                    raise StudioError("invalid_response", "Function Code della risposta non corrispondente.")
                expected_bytes = (request.count + 7) // 8 if request.function <= 2 else request.count * 2
                if len(pdu) != expected_bytes + 2 or pdu[1] != expected_bytes:
                    raise StudioError("invalid_response", "Numero di byte o lunghezza della risposta non validi.")
                if request.function <= 2:
                    values = [bool(pdu[2 + i // 8] & (1 << (i % 8))) for i in range(request.count)]
                else:
                    values = list(struct.unpack(">" + "H" * request.count, pdu[2:]))
                return WireResult(values, round((time.monotonic() - started) * 1000, 2), tx.hex(" "), (header + pdu).hex(" "))
        except TimeoutError as err:
            raise StudioError("timeout", "Tempo massimo superato. Nessun tentativo automatico.") from err
        except asyncio.IncompleteReadError as err:
            raise StudioError("invalid_response", "Connessione chiusa prima di ricevere una risposta completa.") from err
        except OSError as err:
            raise StudioError("connection_failed", "Connessione TCP non riuscita: controllare IP, porta e accesso alla LAN.") from err
        finally:
            if writer is not None:
                writer.close()
                try:
                    async with asyncio.timeout(0.2):
                        await writer.wait_closed()
                except (TimeoutError, OSError):
                    pass
