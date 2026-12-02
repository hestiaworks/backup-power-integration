"""Services: answer, check_schedule, link, unlink."""

from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from homeassistant.auth.models import Credentials  # noqa: F401
from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError, Unauthorized

from custom_components.backup_power.const import VERSION

from .test_coordinator import GRID, Switches, advance, at_t0, house, notify, start, storage  # noqa: F401
from .test_entities import _asking


async def _user(hass, admin):
    if not any(u.is_owner for u in await hass.auth.async_get_users()):
        await hass.auth.async_create_user("Owner", group_ids=["system-admin"])  # the first user is the owner
    user = await hass.auth.async_create_user("Boss" if admin else "Guest", group_ids=["system-admin" if admin else "system-users"])
    return Context(user_id=user.id)


async def test_answer_service_admin_only(hass, hass_storage, at_t0, notify):
    entry, c = await _asking(hass, hass_storage, at_t0)
    qid = c.data["question"]["id"]
    with pytest.raises(Unauthorized):
        await hass.services.async_call("backup_power", "answer", {"question_id": qid, "answer": "keep"},
                                       blocking=True, context=await _user(hass, False))
    assert c.data["question"] is not None
    with pytest.raises(Unauthorized):
        await hass.services.async_call("backup_power", "check_schedule", {}, blocking=True,
                                       context=await _user(hass, False))
    await hass.services.async_call("backup_power", "answer", {"question_id": qid, "answer": "keep"},
                                   blocking=True, context=await _user(hass, True))
    assert c.data["question"] is None
    assert c.store.note["answered_by"] == "Boss"


async def test_answer_service_no_user_allowed(hass, hass_storage, at_t0, notify):
    entry, c = await _asking(hass, hass_storage, at_t0)
    qid = c.data["question"]["id"]
    await hass.services.async_call("backup_power", "answer", {"question_id": qid, "answer": "keep"}, blocking=True)
    assert c.data["question"] is None
    assert c.store.note["answered_by"] == "automation"


async def test_answer_unknown_question_is_readable_error(hass, hass_storage, at_t0, notify):
    entry, c = await _asking(hass, hass_storage, at_t0)
    with pytest.raises(ServiceValidationError, match="nope"):
        await hass.services.async_call("backup_power", "answer", {"question_id": "nope", "answer": "off"},
                                       blocking=True)
    with pytest.raises(Exception):
        await hass.services.async_call("backup_power", "answer", {"question_id": "x", "answer": "maybe"},
                                       blocking=True)


async def test_check_schedule_service(hass, hass_storage, at_t0, notify):
    storage(hass_storage, {"city": "Луцьк", "street": "Ковельська", "house": "12"})
    Switches(hass)
    house(hass)
    entry, c = await start(hass, at_t0)
    before = c.source.fetch.await_count
    await hass.services.async_call("backup_power", "check_schedule", {}, blocking=True)
    assert c.source.fetch.await_count == before + 1


async def test_link_unlink_contract_response(hass, hass_storage, at_t0, notify):
    storage(hass_storage)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, at_t0)
    data = {"domain": "ebus_boiler", "entry_id": "01J", "version": "0.17.0"}
    res = await hass.services.async_call("backup_power", "link", data, blocking=True, return_response=True)
    assert res == {"entry_id": entry.entry_id, "version": VERSION}
    assert c.store.extra["links"]["ebus_boiler"] == {"entry_id": "01J", "version": "0.17.0"}
    with pytest.raises(Unauthorized):
        await hass.services.async_call("backup_power", "link", data, blocking=True, return_response=True,
                                       context=await _user(hass, False))
    res = await hass.services.async_call("backup_power", "unlink", {"domain": "ebus_boiler"}, blocking=True,
                                         return_response=True)
    assert res["entry_id"] == entry.entry_id
    assert "ebus_boiler" not in c.store.extra["links"]


async def test_unlink_and_malformed_link_refused(hass, hass_storage, at_t0, notify):
    storage(hass_storage)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, at_t0)
    with pytest.raises(Unauthorized):
        await hass.services.async_call("backup_power", "unlink", {"domain": "ebus_boiler"}, blocking=True,
                                       return_response=True, context=await _user(hass, False))
    for bad in ({"domain": "ebus_boiler"}, {"domain": "somebody_else", "entry_id": "1", "version": "1"},
                {"domain": "ebus_boiler", "entry_id": "", "version": "1"}):
        with pytest.raises(Exception):
            await hass.services.async_call("backup_power", "link", bad, blocking=True, return_response=True)
    assert not c.store.extra.get("links")


async def test_link_dropped_when_linked_entry_removed(hass, hass_storage, at_t0, notify):
    storage(hass_storage)
    Switches(hass)
    house(hass)
    other = MockConfigEntry(domain="ebus_boiler", title="Boiler")
    other.add_to_hass(hass)
    entry, c = await start(hass, at_t0)
    data = {"domain": "ebus_boiler", "entry_id": other.entry_id, "version": "0.17.0"}
    await hass.services.async_call("backup_power", "link", data, blocking=True, return_response=True)
    assert "ebus_boiler" in c.store.extra["links"]
    await hass.config_entries.async_remove(other.entry_id)
    await hass.async_block_till_done()
    assert "ebus_boiler" not in c.store.extra["links"]


async def test_stale_link_dropped_at_start(hass, hass_storage, at_t0, notify):
    storage(hass_storage, extra={"links": {"ebus_boiler": {"entry_id": "gone", "version": "1"}}})
    Switches(hass)
    house(hass)
    entry, c = await start(hass, at_t0)
    assert "ebus_boiler" not in c.store.extra.get("links", {})


async def test_services_removed_on_unload(hass, hass_storage, at_t0, notify):
    storage(hass_storage)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, at_t0)
    assert hass.services.has_service("backup_power", "answer")
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not hass.services.has_service("backup_power", "answer")
    assert c.stopped
