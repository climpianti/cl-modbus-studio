"""CL Modbus Studio: a local, admin-only Modbus TCP/native RTU hub diagnostics panel."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, MAX_ENDPOINTS, NAME, PANEL_PATH, STATIC_PATH, VERSION
from .engine import EndpointEngine
from .models import Endpoint, StudioError

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class StudioRuntime:
    engines: dict[str, EndpointEngine] = field(default_factory=dict)
    panel_registered: bool = False


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register immutable UI assets and read-only WebSocket handlers once."""
    from .websocket import async_register_commands

    if DOMAIN in hass.data:
        return True
    await hass.http.async_register_static_paths([
        StaticPathConfig(STATIC_PATH, str(Path(__file__).parent / "frontend"), False)
    ])
    hass.data[DOMAIN] = StudioRuntime()
    async_register_commands(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Load settings only; do NOT connect to the physical device at startup."""
    runtime: StudioRuntime = hass.data[DOMAIN]
    endpoint = Endpoint.from_dict({**entry.data, **entry.options})
    if len(runtime.engines) >= MAX_ENDPOINTS:
        raise StudioError("limit", f"Massimo {MAX_ENDPOINTS} connessioni diagnostiche.")
    if any(engine.endpoint.key == endpoint.key for engine in runtime.engines.values()):
        raise StudioError("duplicate", "Questo endpoint e gia configurato.")
    if not runtime.panel_registered:
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_PATH,
            webcomponent_name="cl-modbus-studio-panel",
            sidebar_title=NAME,
            sidebar_icon="mdi:lan-connect",
            module_url=f"{STATIC_PATH}/panel.js?v={VERSION}&rev=letture-salvate-1",
            require_admin=True,
            config={"version": VERSION},
        )
        runtime.panel_registered = True
    runtime.engines[entry.entry_id] = EndpointEngine(
        endpoint,
        hass=hass,
        task_factory=lambda coro, name: entry.async_create_background_task(hass, coro, name),
    )
    entry.async_on_unload(entry.add_update_listener(_async_update_options))
    return True


async def _async_update_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    runtime: StudioRuntime = hass.data[DOMAIN]
    engine = runtime.engines.pop(entry.entry_id, None)
    if engine is not None:
        await engine.close()
    if not runtime.engines and runtime.panel_registered:
        frontend.async_remove_panel(hass, PANEL_PATH)
        runtime.panel_registered = False
    return True
