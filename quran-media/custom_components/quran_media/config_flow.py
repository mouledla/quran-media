"""Config flow for Quran Media."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult

from .const import DEFAULT_LANGUAGE, DOMAIN

LANGUAGES = {
    "eng": "English",
    "ar": "العربية",
    "fr": "Français",
    "de": "Deutsch",
    "es": "Español",
    "tr": "Türkçe",
    "id": "Indonesia",
    "ur": "اردو",
}


class QuranMediaConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Quran Media."""

    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        """Handle the initial step."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        if user_input is not None:
            return self.async_create_entry(
                title="Quran (MP3Quran)",
                data={"language": user_input["language"]},
            )

        schema = vol.Schema(
            {
                vol.Required("language", default=DEFAULT_LANGUAGE): vol.In(LANGUAGES),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)
