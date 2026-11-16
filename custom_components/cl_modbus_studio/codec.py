"""Deterministic register decoding. Interpretations are not device discovery."""
from __future__ import annotations
import math
import struct
from .const import DATA_TYPES
from .models import ReadRequest


def decode_registers(registers: list[int], request: ReadRequest) -> dict:
    width, fmt = DATA_TYPES[request.data_type]
    rows = []
    for i in range(0, len(registers) - width + 1, width):
        words = registers[i:i + width]
        ordered = words if request.word_order == "big" else list(reversed(words))
        payload = b"".join(word.to_bytes(2, request.byte_order) for word in ordered)
        raw = struct.unpack(">" + fmt, payload)[0]
        value = raw * request.scale + request.offset
        valid = math.isfinite(value)
        rows.append({"address": request.address + i, "words": words,
                     "raw": raw if math.isfinite(raw) else None,
                     "value": value if valid else None,
                     "quality": "interpretation" if valid else "non_finite"})
    return {"rows": rows, "trailing_registers": len(registers) % width,
            "data_type": request.data_type, "byte_order": request.byte_order,
            "word_order": request.word_order, "scale": request.scale, "offset": request.offset}
