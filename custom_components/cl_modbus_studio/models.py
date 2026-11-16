"""Strict validation of configured endpoints and read-only requests."""
from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import math
import re
from typing import Any

from .const import DATA_TYPES, DEFAULT_PORT, DEFAULT_TIMEOUT, FUNCTIONS, MAX_BITS, MAX_REGISTERS


class StudioError(Exception):
    """A sanitized error safe to return to an authenticated installer."""
    def __init__(self, code: str, message: str, *, detail: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail


def integer(value: Any, name: str, minimum: int, maximum: int) -> int:
    """Do not silently coerce floats, strings, or bools in API requests."""
    if type(value) is not int or not minimum <= value <= maximum:
        raise StudioError("invalid_request", f"{name}: intero tra {minimum} e {maximum} richiesto.")
    return value


def finite_number(value: Any, name: str, limit: float = 1e9) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StudioError("invalid_request", f"{name}: numero finito richiesto.")
    try:
        result = float(value)
    except (ValueError, OverflowError) as err:
        raise StudioError("invalid_request", f"{name}: valore non valido.") from err
    if not math.isfinite(result) or abs(result) > limit:
        raise StudioError("invalid_request", f"{name}: valore fuori limite.")
    return result


def normalize_host(value: Any) -> str:
    """Only explicit private LAN IPs: no DNS, URLs, loopback or WAN."""
    if not isinstance(value, str):
        raise StudioError("invalid_host", "Inserire un indirizzo IP privato della LAN.")
    try:
        ip = ipaddress.ip_address(value.strip())
    except ValueError as err:
        raise StudioError("invalid_host", "Solo IP numerici privati; hostname e URL non ammessi.") from err
    ranges = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
    if "%" in str(ip) or not any(ip in ipaddress.ip_network(net) for net in ranges):
        raise StudioError("invalid_host", "Sono ammessi solo IP RFC1918 o IPv6 ULA della LAN.")
    return str(ip)


def normalize_allowlist(value: Any) -> tuple[str, ...]:
    """Optional comma-separated HA user IDs; never names or a front-end PIN."""
    if value is None:
        return ()
    if not isinstance(value, str) or len(value) > 1100:
        raise StudioError("invalid_request", "Elenco utenti non valido.")
    result = tuple(dict.fromkeys(part.strip() for part in value.split(",") if part.strip()))
    if len(result) > 16 or any(len(part) > 64 or not all(c.isascii() and (c.isalnum() or c in "-_") for c in part) for part in result):
        raise StudioError("invalid_request", "Inserire al massimo 16 ID utente separati da virgole.")
    return result


@dataclass(frozen=True)
class Endpoint:
    name: str
    host: str
    port: int = DEFAULT_PORT
    timeout: float = DEFAULT_TIMEOUT
    installer_user_ids: tuple[str, ...] = ()
    transport: str = "tcp"
    hub_name: str = ""

    @property
    def key(self) -> str:
        return f"hub:{self.hub_name}" if self.transport == "native_hub" else f"{self.host}:{self.port}"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Endpoint:
        name = data.get("name", "Modbus TCP")
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            raise StudioError("invalid_request", "Nome richiesto, massimo 80 caratteri.")
        timeout = finite_number(data.get("timeout", DEFAULT_TIMEOUT), "Timeout", 5)
        if timeout < 0.5:
            raise StudioError("invalid_request", "Timeout ammesso: 0.5 - 5 secondi.")
        users = normalize_allowlist(data.get("installer_user_ids", ""))
        transport = data.get("transport", "tcp")  # Old beta.2 config entries remain TCP.
        if transport == "native_hub":
            hub_name = data.get("hub_name", "")
            if not isinstance(hub_name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", hub_name):
                raise StudioError("invalid_request", "Inserire il nome dell'hub Modbus YAML, ad esempio modbus_hub.")
            return cls(name.strip(), "", 0, timeout, users, "native_hub", hub_name)
        if transport != "tcp":
            raise StudioError("invalid_request", "Trasporto non supportato. Scegliere TCP oppure hub seriale HA.")
        return cls(name.strip(), normalize_host(data.get("host")), integer(data.get("port", DEFAULT_PORT), "Porta", 1, 65535), timeout, users, "tcp", "")


def authorize(user: Any, allowlist: tuple[str, ...] = ()) -> str:
    """Enforce active HA admin plus optional installer allowlist on the server."""
    if user is None or not getattr(user, "is_active", False) or not getattr(user, "is_admin", False):
        raise StudioError("unauthorized", "Accesso riservato agli amministratori attivi.")
    user_id = getattr(user, "id", None)
    if not user_id or (allowlist and user_id not in allowlist):
        raise StudioError("unauthorized", "Account non incluso negli installatori autorizzati.")
    return user_id


def wire_address(address: int, mode: str, function: int) -> int:
    """Convert a documented address explicitly. Never guess the base."""
    if mode == "offset":
        return integer(address, "Offset", 0, 65535)
    if mode == "one_based":
        return integer(address, "Indirizzo base 1", 1, 65536) - 1
    if mode == "reference":
        base = {1: 1, 2: 10001, 3: 40001, 4: 30001}[function]
        return integer(address, "Riferimento a 5 cifre", base, base + 9998) - base
    raise StudioError("invalid_request", "Modalita indirizzo non valida.")


@dataclass(frozen=True)
class ReadRequest:
    function: int
    unit_id: int
    address: int
    count: int
    input_address: int
    address_mode: str
    data_type: str
    byte_order: str
    word_order: str
    scale: float
    offset: float

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReadRequest:
        allowed = {"function", "unit_id", "address", "count", "address_mode", "data_type", "byte_order", "word_order", "scale", "offset", "maintenance_confirmed"}
        if not isinstance(data, dict) or set(data) - allowed:
            raise StudioError("invalid_request", "Campi della richiesta non ammessi.")
        if data.get("maintenance_confirmed") is not True:
            raise StudioError("maintenance_required", "Confermare prima la disponibilita esclusiva della linea diagnostica.")
        function = integer(data.get("function"), "Funzione", 1, 4)
        if function not in FUNCTIONS:
            raise StudioError("invalid_request", "Sono consentite solo le funzioni di lettura FC01-FC04.")
        unit = integer(data.get("unit_id", 1), "Unit ID", 1, 255)
        if 248 <= unit <= 254:
            raise StudioError("invalid_request", "Unit ID ammessi: 1-247 e 255 (solo TCP). Broadcast 0 escluso.")
        mode = data.get("address_mode", "offset")
        address = wire_address(data.get("address"), mode, function)
        count = integer(data.get("count"), "Quantita", 1, MAX_BITS if function <= 2 else MAX_REGISTERS)
        if address + count > 65536:
            raise StudioError("invalid_request", "La richiesta supera l'ultimo indirizzo Modbus.")
        dtype = data.get("data_type", "uint16")
        byte_order, word_order = data.get("byte_order", "big"), data.get("word_order", "big")
        if not isinstance(dtype, str) or dtype not in DATA_TYPES or byte_order not in ("big", "little") or word_order not in ("big", "little"):
            raise StudioError("invalid_request", "Formato dati non valido.")
        return cls(function, unit, address, count, data["address"], mode, dtype, byte_order, word_order,
                   finite_number(data.get("scale", 1), "Scala"), finite_number(data.get("offset", 0), "Offset valore"))
