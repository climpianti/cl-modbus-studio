import math
import struct
import pytest
from custom_components.cl_modbus_studio.codec import decode_registers
from test_models import req


@pytest.mark.parametrize("dtype,registers,expected", [
 ("uint16",[65535],65535),("int16",[65535],-1),("int16",[32768],-32768),
 ("uint32",[65535,65535],4294967295),("int32",[65535,65535],-1),
 ("float32",[0x41cc,0],25.5),
])
def test_formats(dtype,registers,expected):
    result=decode_registers(registers,req(data_type=dtype))
    assert result["rows"][0]["raw"]==expected


@pytest.mark.parametrize("byte_order,word_order,registers", [
 ("big","big",[0x41cc,0]),("little","big",[0xcc41,0]),
 ("big","little",[0,0x41cc]),("little","little",[0,0xcc41]),
])
def test_all_float_orderings(byte_order,word_order,registers):
    result=decode_registers(registers,req(data_type="float32",byte_order=byte_order,word_order=word_order))
    assert result["rows"][0]["value"]==25.5


def test_scaling_and_offset():
    assert decode_registers([251],req(scale=.1,offset=-2))["rows"][0]["value"]==pytest.approx(23.1)


@pytest.mark.parametrize("word", [0x7f80,0xff80,0x7fc0])
def test_non_finite_json_safe(word):
    row=decode_registers([word,0],req(data_type="float32"))["rows"][0]
    assert row["value"] is None and row["raw"] is None and row["quality"]=="non_finite"


def test_incomplete_pair_is_not_invented():
    result=decode_registers([0x41cc,0,123],req(address=10,data_type="float32"))
    assert len(result["rows"])==1 and result["trailing_registers"]==1
    assert result["rows"][0]["address"]==10
