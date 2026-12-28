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
from .discovery import (NETWORK_ONLY, VENDORS, TYPES, AUTO, EXCLUDED, vendor, device_type,
                        matching_devices, active_selection, filter_choices, valid_rules)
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


def filter_schema(devices, settings, *, new=False):
    fields = {
        vol.Required(NETWORK_ONLY, default=settings.get(NETWORK_ONLY, True)): bool,
        vol.Required(AUTO, default=settings.get(AUTO, new)): bool,
    }
    for field in (VENDORS, TYPES):
        choices = filter_choices(devices, field)
        valid = {c["value"] for c in choices}
        # Retain previously saved filters even if a device is temporarily absent.
        saved = settings.get(field, [])
        choices.extend({"value": v, "label": f"{v.title()} (not currently discovered)"}
                       for v in saved if v not in valid)
        if choices:
            fields[vol.Optional(field, default=saved)] = SelectSelector(SelectSelectorConfig(
                options=choices, multiple=True, mode=SelectSelectorMode.DROPDOWN))
    return vol.Schema(fields)


def device_schema(devices, selected, profile=ESSENTIAL):
    return vol.Schema({
        vol.Required(CONF_PROFILE, default=profile if profile in PROFILES else ESSENTIAL): SelectSelector(SelectSelectorConfig(
            options=[{"value": ESSENTIAL, "label": "Essential health"}, {"value": NETWORK, "label": "Network performance"}],
            mode=SelectSelectorMode.DROPDOWN)),
        vol.Optional(CONF_DEVICES, default=selected): SelectSelector(SelectSelectorConfig(
            options=[{"value": str(k), "label": f"{v.get('display_name', 'Device')} — {vendor(v).title()} / {device_type(v).title()} ({k})"}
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
                    return await self.async_step_filters()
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

    async def async_step_filters(self, user_input=None):
        if user_input is not None and valid_rules(user_input):
            self.pending.update(user_input)
            self.candidates = matching_devices(self.devices, user_input)
            return await self.async_step_devices()
        return self.async_show_form(step_id="filters", data_schema=filter_schema(self.devices, {}, new=True),
                                    errors={"base": "unrestricted_discovery"} if user_input is not None else {})

    async def async_step_devices(self, user_input=None):
        if user_input is not None:
            selected = user_input.get(CONF_DEVICES, [])
            if not set(selected).issubset({str(k) for k in self.candidates}):
                return self.async_abort(reason="invalid_devices")
            self.pending.update({CONF_DEVICES: selected, CONF_PROFILE: user_input.get(CONF_PROFILE, ESSENTIAL),
                                 EXCLUDED: sorted(set(self.candidates) - {int(k) for k in selected})})
            return self.async_create_entry(title=self.collector.get("display_name") or "Domotz", data=self.pending)
        return self.async_show_form(step_id="devices", data_schema=device_schema(self.candidates, [str(k) for k in self.candidates]),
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
        settings = {**entry.data, **entry.options}
        if user_input is None:
            try:
                self.api = DomotzApi(async_get_clientsession(self.hass), entry.data[CONF_ENDPOINT], entry.data[CONF_API_KEY],
                                     allow_multiple=entry.data.get(CONF_ALLOW_MULTIPLE, False))
                await self.api.collector(entry.data[CONF_COLLECTOR])
                self.devices = eligible_devices(await self.api.devices(entry.data[CONF_COLLECTOR]))
            except AuthError:
                return self.async_abort(reason="invalid_auth")
            except ApiError:
                return self.async_abort(reason="cannot_connect")
        elif valid_rules(user_input):
            self.pending = dict(user_input)
            self.candidates = matching_devices(self.devices, self.pending)
            self.previous = active_selection(self.devices, {int(k) for k in settings[CONF_DEVICES]}, settings)
            # Keep previously selected devices visible even when they no longer match the filter.
            self.visible = {**self.candidates, **{k: v for k, v in self.devices.items() if k in self.previous}}
            for k in self.previous - self.devices.keys():
                self.visible[k] = {"display_name": f"Previously selected device {k} (not currently discovered)"}
            return await self.async_step_devices()
        return self.async_show_form(step_id="init", data_schema=filter_schema(self.devices, settings),
                                    errors={"base": "unrestricted_discovery"} if user_input is not None else {})

    async def async_step_devices(self, user_input=None):
        entry = self.config_entry
        settings = {**entry.data, **entry.options}
        if user_input is not None:
            selected = set(user_input.get(CONF_DEVICES, []))
            if not selected.issubset({str(k) for k in self.visible}):
                return self.async_abort(reason="invalid_devices")
            self.pending.update(user_input)
            selected_ids = {int(k) for k in selected}
            self.pending[EXCLUDED] = sorted((set(settings.get(EXCLUDED, [])) | set(self.visible)) - selected_ids)
            try:
                # Revalidate selected collector scope before retrieving variable metadata.
                await self.api.collector(entry.data[CONF_COLLECTOR])
                rows = variables(await self.api.collector_variables(entry.data[CONF_COLLECTOR]), self.devices, collector=True)
                if selected_ids:
                    rows.update(variables(await self.api.variables(entry.data[CONF_COLLECTOR]), selected_ids))
            except AuthError:
                return self.async_abort(reason="invalid_auth")
            except ApiError:
                return self.async_abort(reason="cannot_connect")
            automatic = filter_readings(rows, user_input.get(CONF_PROFILE, ESSENTIAL))
            self.catalog = {metric_id(r): f"{self.devices.get(r.device, {}).get('display_name', 'Collector')} — {r.name} ({metric_id(r)})"
                            for k, r in rows.items() if k not in automatic}
            return await self.async_step_metrics()
        suggested = self.previous | (set(self.candidates) - set(settings.get(EXCLUDED, [])) if self.pending.get(AUTO) else set())
        selected = [str(k) for k in self.visible if k in suggested]
        schema = device_schema(self.visible, selected, settings.get(CONF_PROFILE, ESSENTIAL)).extend({
            vol.Required(CONF_INTERVAL, default=settings.get(CONF_INTERVAL, DEFAULT_INTERVAL)):
                vol.All(vol.Coerce(int), vol.Range(min=120, max=3600)),
        })
        return self.async_show_form(step_id="devices", data_schema=schema)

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
