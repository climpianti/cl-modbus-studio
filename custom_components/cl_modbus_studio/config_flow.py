"""UI config flow. No connection is opened when saving an endpoint."""
from __future__ import annotations
from homeassistant import config_entries
from homeassistant.core import callback

from .const import DEFAULT_PORT, DEFAULT_TIMEOUT, DOMAIN, MAX_ENDPOINTS
from .models import Endpoint, StudioError
from .schema_compat import vol


def _common(defaults=None):
    defaults = defaults or {}
    return {
        vol.Required("name", default=defaults.get("name", "Modbus")): str,
        vol.Required("timeout", default=defaults.get("timeout", DEFAULT_TIMEOUT)): vol.Coerce(float),
        vol.Optional("installer_user_ids", default=defaults.get("installer_user_ids", "")): str,
    }


def _endpoint_schema(transport, defaults=None):
    fields = _common(defaults)
    defaults = defaults or {}
    if transport == "tcp":
        fields.update({
            vol.Required("host", default=defaults.get("host", "")): str,
            vol.Required("port", default=defaults.get("port", DEFAULT_PORT)): int,
        })
    else:
        fields.update({
            vol.Required("hub_name", default=defaults.get("hub_name", "modbus_hub")): str,
        })
    return vol.Schema(fields)


def _options_schema(defaults):
    return vol.Schema(_common(defaults))


class ModbusStudioConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if len(self._async_current_entries()) >= MAX_ENDPOINTS:
            return self.async_abort(reason="too_many_connections")
        if user_input is not None:
            mode = user_input.get("transport")
            if mode == "tcp":
                return await self.async_step_tcp()
            if mode == "native_hub":
                return await self.async_step_native_hub()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("transport", default="native_hub"): vol.In(["native_hub", "tcp"]),
        }))

    async def _create(self, mode, data):
        errors = {}
        if data is not None:
            try:
                endpoint = Endpoint.from_dict({**data, "transport": mode})
            except StudioError as err:
                errors["base"] = "invalid_host" if err.code == "invalid_host" else "invalid_settings"
            else:
                await self.async_set_unique_id(endpoint.key)
                self._abort_if_unique_id_configured()
                fields = {"name": endpoint.name, "timeout": endpoint.timeout,
                          "installer_user_ids": ",".join(endpoint.installer_user_ids), "transport": mode}
                if mode == "tcp":
                    fields.update(host=endpoint.host, port=endpoint.port)
                else:
                    fields["hub_name"] = endpoint.hub_name
                return self.async_create_entry(title=endpoint.name, data=fields)
        return self.async_show_form(step_id=mode, data_schema=_endpoint_schema(mode, data), errors=errors)

    async def async_step_tcp(self, user_input=None):
        return await self._create("tcp", user_input)

    async def async_step_native_hub(self, user_input=None):
        return await self._create("native_hub", user_input)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ModbusStudioOptionsFlow()


class ModbusStudioOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        errors = {}
        defaults = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            try:
                endpoint = Endpoint.from_dict({**defaults, **user_input})
            except StudioError:
                errors["base"] = "invalid_settings"
            else:
                return self.async_create_entry(title="", data={
                    "name": endpoint.name, "timeout": endpoint.timeout,
                    "installer_user_ids": ",".join(endpoint.installer_user_ids),
                })
        return self.async_show_form(step_id="init", data_schema=_options_schema(user_input or defaults), errors=errors)
