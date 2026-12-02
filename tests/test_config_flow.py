"""Adding the module: one entry, no fields."""

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.backup_power.const import DOMAIN


async def test_config_flow_creates_single_entry(hass, socket_enabled):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Backup power"
    assert result["data"] == {}
    await hass.async_block_till_done()

    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert again["type"] is FlowResultType.ABORT
    assert again["reason"] == "single_instance_allowed"
