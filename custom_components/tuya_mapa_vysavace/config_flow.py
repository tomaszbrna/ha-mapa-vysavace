"""Setup form."""

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import (
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_DEVICE_ID,
    CONF_NAME,
)
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import TuyaAuthError, TuyaError, TuyaMapClient
from .const import CONF_SERVER, CONF_VACUUM, DEFAULT_SERVER, DOMAIN, MAX_ROOMS, SERVERS

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME, default="Mapa vysavače"): str,
        vol.Required(CONF_SERVER, default=DEFAULT_SERVER): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    selector.SelectOptionDict(value=url, label=label)
                    for url, label in SERVERS.items()
                ],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        ),
        vol.Required(CONF_CLIENT_ID): str,
        vol.Required(CONF_CLIENT_SECRET): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        ),
        vol.Required(CONF_DEVICE_ID): str,
        vol.Optional(CONF_VACUUM): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="vacuum")
        ),
    }
)


class MapConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the Tuya project keys and the vacuum."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the form with room names."""
        return RoomNamesFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show and check the form."""
        errors: dict[str, str] = {}
        reason = ""
        if user_input is not None:
            data = {
                key: value.strip() if isinstance(value, str) else value
                for key, value in user_input.items()
            }
            await self.async_set_unique_id(data[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()
            client = TuyaMapClient(
                async_get_clientsession(self.hass),
                data[CONF_SERVER],
                data[CONF_CLIENT_ID],
                data[CONF_CLIENT_SECRET],
                data[CONF_DEVICE_ID],
            )
            try:
                await client.refresh_links()
            except TuyaAuthError:
                errors["base"] = "invalid_auth"
            except TuyaError as err:
                errors["base"] = "tuya"
                reason = str(err)
            else:
                return self.async_create_entry(title=data.pop(CONF_NAME), data=data)
        return self.async_show_form(
            step_id="user",
            # Typed values stay in the form after an error, except the secret.
            data_schema=self.add_suggested_values_to_schema(
                SCHEMA,
                {
                    k: v
                    for k, v in (user_input or {}).items()
                    if k != CONF_CLIENT_SECRET
                },
            ),
            errors=errors,
            description_placeholders={"reason": reason},
        )


class RoomNamesFlow(OptionsFlow):
    """Ask for room names."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show one box for each room number in the map."""
        coordinator = self.config_entry.runtime_data
        data = coordinator.data
        rooms = data.map.vmap.rooms if data and data.map else []
        rooms = [room for room in rooms if room <= MAX_ROOMS]
        if user_input is not None:
            kept = {
                key: value
                for key, value in self.config_entry.options.items()
                if key not in {f"room_{room}" for room in rooms}
            }
            named = {k: v.strip() for k, v in user_input.items() if v.strip()}
            return self.async_create_entry(data=kept | named)
        names = coordinator.names
        schema = vol.Schema(
            {
                vol.Optional(
                    f"room_{room}",
                    description={"suggested_value": names.get(room, "")},
                ): str
                for room in rooms
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
