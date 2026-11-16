"""HA-facing contract tests with explicit doubles (NOT a running HA instance)."""
import ast
import importlib
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock
import pytest

from custom_components.cl_modbus_studio.engine import EndpointEngine
from custom_components.cl_modbus_studio.models import Endpoint
from test_engine import Transport

ROOT=Path(__file__).resolve().parents[1]
COMPONENT=ROOT/"custom_components"/"cl_modbus_studio"


@pytest.fixture
def adapter(monkeypatch):
    core=ModuleType("homeassistant.core");core.callback=lambda fn:fn;core.HomeAssistant=object
    ws=ModuleType("homeassistant.components.websocket_api")
    def command(schema):
        def decorator(fn): fn._schema=schema;return fn
        return decorator
    ws.websocket_command=command
    ws.require_admin=lambda fn:fn
    ws.async_response=lambda fn:fn
    ws.async_register_command=lambda hass,fn:None
    ha=ModuleType("homeassistant");ha.__path__=[]
    components=ModuleType("homeassistant.components");components.__path__=[];components.websocket_api=ws
    schema=ModuleType("custom_components.cl_modbus_studio.schema_compat")
    schema.vol=SimpleNamespace(Required=lambda key:key)
    for name,module in [("homeassistant",ha),("homeassistant.core",core),("homeassistant.components",components),("homeassistant.components.websocket_api",ws),(schema.__name__,schema)]: monkeypatch.setitem(sys.modules,name,module)
    monkeypatch.delitem(sys.modules,"custom_components.cl_modbus_studio.websocket",raising=False)
    return importlib.import_module("custom_components.cl_modbus_studio.websocket")


def environment(*,active=True,admin=True,allowed=(),connected_user=None):
    user=SimpleNamespace(id="installer",is_active=active,is_admin=admin)
    transport=Transport()
    engine=EndpointEngine(Endpoint("Test","192.168.1.20",installer_user_ids=allowed),transport=transport)
    hass=SimpleNamespace(auth=SimpleNamespace(async_get_user=AsyncMock(return_value=user)),data={"cl_modbus_studio":SimpleNamespace(engines={"entry-1":engine})})
    responses=[]
    connection=SimpleNamespace(user=connected_user or user,send_result=lambda id,result:responses.append(("ok",id,result)),send_error=lambda id,code,message:responses.append((code,id,message)))
    return hass,connection,transport,responses


def message(**request):
    return {"id":1,"type":"cl_modbus_studio/read","entry_id":"entry-1","request":{"function":3,"address":0,"count":2,"maintenance_confirmed":True,**request}}


@pytest.mark.parametrize("active,admin,allowed", [(True,False,()),(False,True,()),(True,True,("other",))])
async def test_server_denies_before_io(adapter,active,admin,allowed):
    hass,connection,transport,responses=environment(active=active,admin=admin,allowed=allowed)
    await adapter.ws_read(hass,connection,message())
    assert responses[0][0]=="unauthorized" and transport.calls==0


async def test_fresh_role_check_not_stale_connection(adapter):
    hass,connection,transport,responses=environment(admin=False,connected_user=SimpleNamespace(id="installer",is_admin=True))
    await adapter.ws_read(hass,connection,message())
    assert responses[0][0]=="unauthorized" and transport.calls==0


@pytest.mark.parametrize("payload", [{"function":6},{"function":16},{"maintenance_confirmed":False},{"host":"8.8.8.8"},{"data_type":[]},{"count":1000000}])
async def test_api_rejects_unsafe_payloads(adapter,payload):
    hass,connection,transport,responses=environment()
    await adapter.ws_read(hass,connection,message(**payload))
    assert responses[0][0] in ("invalid_request","maintenance_required") and transport.calls==0


async def test_read_and_logs_success(adapter):
    hass,connection,transport,responses=environment()
    await adapter.ws_read(hass,connection,message())
    assert responses[0][0]=="ok" and responses[0][2]["values"]==[0,1]
    await adapter.ws_logs(hass,connection,{"id":2,"entry_id":"entry-1"})
    assert responses[1][0]=="ok" and len(responses[1][2]["entries"])==1


async def test_filtered_connection_listing(adapter):
    hass,connection,transport,responses=environment(allowed=("other",))
    await adapter.ws_connections(hass,connection,{"id":1})
    assert responses[0][2]["connections"]==[] and transport.calls==0


async def test_no_endpoint_override(adapter):
    hass,connection,transport,responses=environment()
    msg=message();msg["entry_id"]="unconfigured"
    await adapter.ws_read(hass,connection,msg)
    assert responses[0][0]=="not_loaded" and transport.calls==0


async def test_revocation_during_read_does_not_disclose_result(adapter):
    hass,connection,transport,responses=environment()
    hass.auth.async_get_user.side_effect=[SimpleNamespace(id="installer",is_admin=True,is_active=True),SimpleNamespace(id="installer",is_admin=False,is_active=True)]
    await adapter.ws_read(hass,connection,message())
    assert transport.calls==1 and responses[0][0]=="unauthorized"


def test_every_api_has_admin_guard():
    tree=ast.parse((COMPONENT/"websocket.py").read_text())
    endpoints=[node for node in ast.walk(tree) if isinstance(node,ast.AsyncFunctionDef) and node.name.startswith("ws_")]
    assert len(endpoints)==6
    for node in endpoints:
        names=[ast.unparse(d) for d in node.decorator_list]
        assert "websocket_api.require_admin" in names
        assert names.index("websocket_api.require_admin") < names.index("websocket_api.async_response")


def test_manifest_and_translation_parity():
    manifest=json.loads((COMPONENT/"manifest.json").read_text())
    assert manifest["requirements"]==[] and manifest["version"]=="0.1.0-beta.4"
    def keys(value,prefix=""):
        result=set()
        if isinstance(value,dict):
            for key,sub in value.items(): result.add(prefix+key);result.update(keys(sub,prefix+key+"."))
        return result
    strings=json.loads((COMPONENT/"strings.json").read_text())
    for lang in ("it","en"):
        assert keys(strings)==keys(json.loads((COMPONENT/"translations"/f"{lang}.json").read_text()))


def test_no_network_probe_in_setup_or_config_flow():
    for filename in ("__init__.py","config_flow.py"):
        source=(COMPONENT/filename).read_text()
        assert "open_connection(" not in source and ".read(" not in source
    assert "require_admin=True" in (COMPONENT/"__init__.py").read_text()

@pytest.mark.parametrize("overrides", [
    {"start_id":1,"end_id":33,"delay":2},
    {"start_id":1,"end_id":2,"delay":1},
    {"start_id":1,"end_id":2,"delay":2,"retries":1},
])
async def test_native_hub_scan_rejects_unsafe_settings(adapter,overrides):
    from custom_components.cl_modbus_studio.models import Endpoint
    hass,connection,transport,responses=environment()
    engine=hass.data["cl_modbus_studio"].engines["entry-1"]
    engine.endpoint=Endpoint.from_dict({"transport":"native_hub","hub_name":"modbus_hub"})
    data={"start_id":1,"end_id":2,"function":3,"address":0,"count":1,
          "address_mode":"offset","timeout":1.5,"delay":2,"retries":0,"maintenance_confirmed":True}
    data.update(overrides)
    await adapter.ws_scan_start(hass,connection,{"id":3,"type":"cl_modbus_studio/scan/start","entry_id":"entry-1","request":data})
    assert responses[0][0]=="invalid_request" and transport.calls==0
    assert not engine.scanner.active


async def test_native_hub_scan_can_start_with_safe_params(adapter):
    from custom_components.cl_modbus_studio.models import Endpoint
    hass,connection,transport,responses=environment()
    engine=hass.data["cl_modbus_studio"].engines["entry-1"]
    engine.endpoint=Endpoint.from_dict({"transport":"native_hub","hub_name":"modbus_hub"})
    data={"start_id":2,"end_id":2,"function":3,"address":0,"count":1,
          "address_mode":"offset","timeout":1.5,"delay":2,"retries":0,"maintenance_confirmed":True}
    await adapter.ws_scan_start(hass,connection,{"id":3,"type":"cl_modbus_studio/scan/start","entry_id":"entry-1","request":data})
    assert responses[0][0]=="ok"
    await engine.scanner.stop(reason="test_end")
    await engine.close()


def test_native_hub_does_not_import_pyserial():
    from pathlib import Path
    code=(COMPONENT/"native_hub.py").read_text()
    assert "serial.Serial(" not in code and "AsyncModbusSerialClient(" not in code
    assert "async_pb_call(" in code
