"""Credential, collector and device selection."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_API_KEY
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector, TextSelectorConfig, TextSelectorType,
    SelectSelector, SelectSelectorConfig, SelectSelectorMode,
)
from .api import ApiError, AuthError, ScopeError, DomotzApi
from .const import DOMAIN, CONF_ENDPOINT, CONF_COLLECTOR, CONF_DEVICES, CONF_INTERVAL, CONF_ALLOW_MULTIPLE, DEFAULT_ENDPOINT, DEFAULT_INTERVAL, CONF_PROFILE, CONF_EXTRAS
from .model import eligible_devices, variables
from .profiles import ESSENTIAL, NETWORK, PROFILES, filter_readings, metric_id


def credentials(endpoint=DEFAULT_ENDPOINT):
    return vol.Schema({
        vol.Required(CONF_ENDPOINT, default=endpoint): str,
        vol.Required(CONF_API_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
    })


def collector_schema(collectors):
    fields = {
        vol.Required(CONF_COLLECTOR): SelectSelector(SelectSelectorConfig(
            options=[{"value": str(k), "label": f"{name} ({k})"}
                     for k, name in sorted(collectors.items(), key=lambda x: (x[1].lower(), x[0]))],
            multiple=False, mode=SelectSelectorMode.DROPDOWN,
        )),
    }
    if len(collectors) > 1:
        fields[vol.Required(CONF_ALLOW_MULTIPLE, default=False)] = bool
    return vol.Schema(fields)


def device_schema(devices, selected, profile=ESSENTIAL):
    return vol.Schema({
        vol.Required(CONF_PROFILE, default=profile if profile in PROFILES else ESSENTIAL): SelectSelector(SelectSelectorConfig(
            options=[{"value": ESSENTIAL, "label": "Essential health"}, {"value": NETWORK, "label": "Network performance"}],
            mode=SelectSelectorMode.DROPDOWN)),
        vol.Optional(CONF_DEVICES, default=selected): SelectSelector(SelectSelectorConfig(
            options=[{"value": str(k), "label": f"{v.get('display_name', 'Device')} ({k})"}
                     for k, v in sorted(devices.items(), key=lambda x: str(x[1].get("display_name", "")).lower())],
            multiple=True, mode=SelectSelectorMode.DROPDOWN,
        )),
    })


class DomotzConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                self.api = DomotzApi(async_get_clientsession(self.hass), user_input[CONF_ENDPOINT], user_input[CONF_API_KEY])
                self.collectors = await self.api.collectors()
                self.pending = {CONF_ENDPOINT: self.api.endpoint, CONF_API_KEY: user_input[CONF_API_KEY]}
                return await self.async_step_collector()
            except ValueError:
                errors["base"] = "invalid_endpoint"
            except ScopeError:
                errors["base"] = "scope"
            except AuthError:
                errors["base"] = "invalid_auth"
            except ApiError:
                errors["base"] = "cannot_connect"
        return self.async_show_form(step_id="user", data_schema=credentials(), errors=errors)

    async def async_step_collector(self, user_input=None):
        errors = {}
        broad = len(self.collectors) > 1
        if user_input is not None:
            selected = user_input.get(CONF_COLLECTOR)
            allowed_ids = {str(k): k for k in self.collectors}
            if selected not in allowed_ids:
                errors["base"] = "invalid_collector"
            elif broad and user_input.get(CONF_ALLOW_MULTIPLE) is not True:
                errors["base"] = "confirm_demo"
            else:
                identifier = allowed_ids[selected]
                try:
                    self.api = DomotzApi(async_get_clientsession(self.hass),
                                         self.pending[CONF_ENDPOINT], self.pending[CONF_API_KEY],
                                         allow_multiple=broad)
                    self.collector = await self.api.collector(identifier)
                    self.devices = eligible_devices(await self.api.devices(identifier))
                    await self.async_set_unique_id(str(identifier))
                    self._abort_if_unique_id_configured()
                    self.pending.update({CONF_COLLECTOR: identifier, CONF_ALLOW_MULTIPLE: broad})
                    return await self.async_step_devices()
                except ScopeError:
                    errors["base"] = "scope"
                except AuthError:
                    errors["base"] = "invalid_auth"
                except ApiError:
                    errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="collector", data_schema=collector_schema(self.collectors), errors=errors,
            description_placeholders={"access": (
                "This key can access multiple collectors. Selection is NOT an access restriction. "
                "Only continue with a dedicated test credential that has no customer data access."
                if broad else "Select the collector to monitor. Use a server-side restricted, read-only key."
            )},
        )

    async def async_step_devices(self, user_input=None):
        if user_input is not None:
            selected = user_input.get(CONF_DEVICES, [])
            if not set(selected).issubset({str(k) for k in self.devices}):
                return self.async_abort(reason="invalid_devices")
            self.pending.update({CONF_DEVICES: selected, CONF_PROFILE: user_input.get(CONF_PROFILE, ESSENTIAL)})
            return self.async_create_entry(title=self.collector.get("display_name") or "Domotz", data=self.pending)
        return self.async_show_form(step_id="devices", data_schema=device_schema(self.devices, []),
                                    description_placeholders={"collector": self.collector.get("display_name") or "Domotz"})

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            try:
                api = DomotzApi(async_get_clientsession(self.hass), entry.data[CONF_ENDPOINT], user_input[CONF_API_KEY],
                                allow_multiple=entry.data.get(CONF_ALLOW_MULTIPLE, False))
                await api.collector(entry.data[CONF_COLLECTOR])
                return self.async_update_reload_and_abort(entry, data_updates={CONF_API_KEY: user_input[CONF_API_KEY]})
            except ScopeError:
                errors["base"] = "scope"
            except AuthError:
                errors["base"] = "invalid_auth"
            except ApiError:
                errors["base"] = "cannot_connect"
        return self.async_show_form(step_id="reauth_confirm", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_API_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
        }))

    @staticmethod
    def async_get_options_flow(config_entry):
        return DomotzOptionsFlow()


class DomotzOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        entry = self.config_entry
        try:
            api = DomotzApi(async_get_clientsession(self.hass), entry.data[CONF_ENDPOINT], entry.data[CONF_API_KEY],
                            allow_multiple=entry.data.get(CONF_ALLOW_MULTIPLE, False))
            await api.collector(entry.data[CONF_COLLECTOR])
            devices = eligible_devices(await api.devices(entry.data[CONF_COLLECTOR]))
            if user_input is not None:
                selected = set(user_input.get(CONF_DEVICES, []))
                if not selected.issubset({str(k) for k in devices}):
                    return self.async_abort(reason="invalid_devices")
                self.pending = user_input
                rows = variables(await api.collector_variables(entry.data[CONF_COLLECTOR]), devices, collector=True)
                if selected:
                    rows.update(variables(await api.variables(entry.data[CONF_COLLECTOR]), {int(k) for k in selected}))
                automatic = filter_readings(rows, user_input.get(CONF_PROFILE, ESSENTIAL))
                self.catalog = {metric_id(r): f"{devices.get(r.device, {}).get('display_name', 'Collector')} — {r.name} ({metric_id(r)})"
                                for k, r in rows.items() if k not in automatic}
                return await self.async_step_metrics()
        except AuthError:
            return self.async_abort(reason="invalid_auth")
        except ApiError:
            return self.async_abort(reason="cannot_connect")
        selected = [k for k in entry.options.get(CONF_DEVICES, entry.data[CONF_DEVICES]) if int(k) in devices]
        schema = device_schema(devices, selected, entry.options.get(CONF_PROFILE, entry.data.get(CONF_PROFILE, ESSENTIAL))).extend({
            vol.Required(CONF_INTERVAL, default=entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL)):
                vol.All(vol.Coerce(int), vol.Range(min=120, max=3600)),
        })
        return self.async_show_form(step_id="init", data_schema=schema)

    async def async_step_metrics(self, user_input=None):
        if user_input is not None:
            extras = user_input.get(CONF_EXTRAS, [])
            if not set(extras).issubset(self.catalog):
                return self.async_abort(reason="invalid_devices")
            return self.async_create_entry(title="", data={**self.pending, CONF_EXTRAS: extras})
        entry = self.config_entry
        selected = [k for k in entry.options.get(CONF_EXTRAS, []) if k in self.catalog]
        if not self.catalog:
            return self.async_create_entry(title="", data={**self.pending, CONF_EXTRAS: []})
        schema = vol.Schema({
            vol.Optional(CONF_EXTRAS, default=selected): SelectSelector(SelectSelectorConfig(
                options=[{"value": k, "label": v} for k, v in sorted(self.catalog.items(), key=lambda x: x[1].casefold())],
                multiple=True, mode=SelectSelectorMode.DROPDOWN))
        })
        return self.async_show_form(step_id="metrics", data_schema=schema)
