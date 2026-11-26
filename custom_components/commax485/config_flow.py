from __future__ import annotations

import asyncio
import logging
from typing import Any

import probatio
from serialx import SerialException, open_serial_connection

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_DEVICE
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SerialPortSelector,
)

from .const import BAUDRATE, CONF_DEVICES, CONF_POLL, DOMAIN
from .protocol import DeviceKind, FrameSync

_LOGGER = logging.getLogger(__name__)

PROBE_TIMEOUT = 3.0

STEP_USER_DATA_SCHEMA = probatio.Schema(
    {probatio.Required(CONF_DEVICE): SerialPortSelector()}
)

POLLABLE_KINDS = (
    DeviceKind.LIGHT,
    DeviceKind.THERMOSTAT,
    DeviceKind.FAN,
    DeviceKind.OUTLET,
)
ID_LIST_SELECTOR = SelectSelector(
    SelectSelectorConfig(options=[], multiple=True, custom_value=True)
)
OPTIONS_SCHEMA = probatio.Schema(
    {probatio.Optional(kind.value): ID_LIST_SELECTOR for kind in POLLABLE_KINDS}
)


async def async_probe(port: str) -> bool:
    reader, writer = await open_serial_connection(port, BAUDRATE)
    try:
        sync = FrameSync()
        async with asyncio.timeout(PROBE_TIMEOUT):
            while not sync.feed(await reader.read(64)):
                if reader.at_eof():
                    return False
    except TimeoutError:
        return False
    finally:
        writer.close()
        await writer.wait_closed()
    return True


def _parse_ids(values: list[str]) -> list[int]:
    ids = {int(value) for value in values}
    if any(not 1 <= device_id <= 0xFF for device_id in ids):
        raise ValueError
    return sorted(ids)


class Commax485ConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> Commax485OptionsFlow:
        return Commax485OptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            port: str = user_input[CONF_DEVICE]
            await self.async_set_unique_id(port)
            self._abort_if_unique_id_configured()
            try:
                seen = await async_probe(port)
            except (OSError, SerialException, TimeoutError) as err:
                _LOGGER.warning("Could not open %s: %s", port, err)
                errors["base"] = "cannot_connect"
            else:
                if seen:
                    return self.async_create_entry(
                        title=f"Commax RS485 ({port})",
                        data={CONF_DEVICE: port, CONF_DEVICES: []},
                    )
                errors["base"] = "no_data"

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA, user_input
            ),
            errors=errors,
        )


class Commax485OptionsFlow(OptionsFlowWithReload):
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                poll = {
                    kind.value: ids
                    for kind in POLLABLE_KINDS
                    if (ids := _parse_ids(user_input.get(kind.value, [])))
                }
            except ValueError:
                errors["base"] = "invalid_id"
            else:
                return self.async_create_entry(data={CONF_POLL: poll})

        suggested = user_input or {
            kind: [str(device_id) for device_id in ids]
            for kind, ids in self.config_entry.options.get(CONF_POLL, {}).items()
        }
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(OPTIONS_SCHEMA, suggested),
            errors=errors,
        )
