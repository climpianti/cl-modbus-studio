from dataclasses import replace
from types import SimpleNamespace
import pytest

from custom_components.cl_modbus_studio.models import Endpoint, ReadRequest, StudioError, authorize, normalize_allowlist, normalize_host


def req(**kwargs):
    return ReadRequest.from_dict({"function":3, "unit_id":1, "address":0, "count":2, "maintenance_confirmed":True, **kwargs})


@pytest.mark.parametrize("host", ["10.0.0.1", "172.16.0.2", "172.31.255.254", "192.168.1.7", "fd12::10"])
def test_private_hosts(host):
    assert normalize_host(host) == host


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "8.8.8.8", "169.254.169.254", "172.32.0.1", "100.64.0.1", "0.0.0.0", "::", "224.0.0.1", "fe80::1", "fd01::1%eth0", "::ffff:192.168.1.1", "localhost", "https://192.168.1.2", "192.168.1.2:502", "192.168.001.2", "", None])
def test_host_restrictions(host):
    with pytest.raises(StudioError): normalize_host(host)


@pytest.mark.parametrize("function,reference", [(1,1), (2,10001), (3,40001), (4,30001)])
def test_reference_mapping(function, reference):
    assert req(function=function, address=reference, address_mode="reference").address == 0
    assert req(function=function, address=reference+8, address_mode="reference").address == 8


def test_address_conventions_and_end_boundary():
    assert req(address=1, address_mode="one_based").address == 0
    assert req(address=65535, count=1).address == 65535
    assert req(address=65536, count=1, address_mode="one_based").address == 65535


@pytest.mark.parametrize("data", [
    {"function":5}, {"function":6}, {"function":15}, {"function":16}, {"function":23}, {"function":True},
    {"unit_id":0}, {"unit_id":248}, {"unit_id":254}, {"unit_id":256}, {"unit_id":"1"},
    {"count":0}, {"count":65}, {"count":1.5}, {"count":True}, {"address":-1}, {"address":65535},
    {"address":40001,"function":4,"address_mode":"reference"}, {"address":0,"address_mode":"one_based"},
    {"data_type":"float64"}, {"data_type":[]}, {"byte_order":"network-ish"}, {"word_order":"unknown"},
    {"scale":float("nan")}, {"offset":float("inf")}, {"scale":True}, {"scale":"0.1"}, {"offset":1e10},
    {"maintenance_confirmed":False}, {"maintenance_confirmed":"true"}, {"host":"10.0.0.1"}, {"raw_pdu":"0600000001"},
    {"function":1, "count":257}, {"address_mode":"guess"},
])
def test_invalid_requests(data):
    with pytest.raises(StudioError): req(**data)


def test_unit_255_and_zero_scale():
    assert req(unit_id=255, scale=0, offset=-5).scale == 0
    assert req(function=1, count=256).count == 256


@pytest.mark.parametrize("data", [{"timeout":0.1}, {"timeout":6}, {"timeout":float("nan")}, {"port":0}, {"port":65536}, {"port":"502"}, {"name":""}, {"name":"x"*81}])
def test_bad_endpoint_settings(data):
    with pytest.raises(StudioError): Endpoint.from_dict({"host":"192.168.1.10", **data})


def test_settings_defaults_normalization():
    ep=Endpoint.from_dict({"host":" 192.168.1.10 ", "name":" Meter ", "installer_user_ids":"abc, def,abc"})
    assert (ep.name, ep.port, ep.timeout, ep.installer_user_ids)==("Meter",502,3.0,("abc","def"))
    assert ep.key=="192.168.1.10:502"


@pytest.mark.parametrize("value", ["a b", "a/b", "a"*65, ["admin"], ",".join(str(i) for i in range(17))])
def test_bad_allowlist(value):
    with pytest.raises(StudioError): normalize_allowlist(value)


@pytest.mark.parametrize("user", [None, SimpleNamespace(id="x",is_admin=False,is_active=True), SimpleNamespace(id="x",is_admin=True,is_active=False), SimpleNamespace(is_admin=True,is_active=True)])
def test_unauthorized_user(user):
    with pytest.raises(StudioError): authorize(user)


def test_installer_allowlist_and_no_owner_bypass():
    user=SimpleNamespace(id="luigi",is_admin=True,is_active=True,is_owner=True)
    assert authorize(user)=="luigi"
    assert authorize(user,("luigi",))=="luigi"
    with pytest.raises(StudioError): authorize(user,("other",))
