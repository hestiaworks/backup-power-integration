"""answer, check_schedule, link, unlink. All refuse a non-admin user."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import SIGNAL_CONFIG_ENTRY_CHANGED
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, VERSION

ANSWER_SCHEMA = vol.Schema({vol.Required("question_id"): cv.string, vol.Required("answer"): vol.In(["keep", "off"])})
# Only these modules may link. No minimum version is required of a caller in this build (explicit deferral:
# the contract's "error naming the minimum version" applies once a minimum exists).
LINKABLE = ("ebus_boiler", "underfloor_heating", "room_thermostat", "nspanel_companion")
LINK_SCHEMA = vol.Schema({vol.Required("domain"): vol.In(LINKABLE), vol.Required("entry_id"): cv.string,
                          vol.Required("version"): cv.string})
UNLINK_SCHEMA = vol.Schema({vol.Required("domain"): vol.In(LINKABLE)})
SERVICES = ("answer", "check_schedule", "link", "unlink")


def _runtime(hass: HomeAssistant):
    from . import runtime_of

    runtime = runtime_of(hass)
    if runtime is None:
        raise ServiceValidationError("Backup power is not set up")
    return runtime


async def _caller(hass: HomeAssistant, call: ServiceCall, admin_only: bool = True) -> str:
    """The calling user's name, or "automation" when there is none."""
    if not call.context.user_id:
        return "automation"
    user = await hass.auth.async_get_user(call.context.user_id)
    if user is None or (admin_only and not user.is_admin):
        raise Unauthorized(context=call.context)
    return user.name or "automation"


async def _answer(hass: HomeAssistant, call: ServiceCall, by: str) -> None:
    done = await _runtime(hass).coordinator.answer(call.data["question_id"], call.data["answer"], by)
    if not done:
        raise ServiceValidationError(f"There is no open question {call.data['question_id']}; it may already be closed")


async def _check_schedule(hass: HomeAssistant, call: ServiceCall, by: str) -> None:
    await _runtime(hass).coordinator.check_schedule()


async def _link(hass: HomeAssistant, call: ServiceCall, by: str) -> dict:
    store = _runtime(hass).store
    if not call.data["entry_id"].strip():
        raise ServiceValidationError("entry_id must not be empty")
    store.extra.setdefault("links", {})[call.data["domain"]] = {
        "entry_id": call.data["entry_id"], "version": call.data["version"]}
    await store.async_save()
    return {"entry_id": _runtime(hass).entry.entry_id, "version": VERSION}


async def _unlink(hass: HomeAssistant, call: ServiceCall, by: str) -> dict:
    store = _runtime(hass).store
    if store.extra.setdefault("links", {}).pop(call.data["domain"], None) is not None:
        await store.async_save()
    return {"entry_id": _runtime(hass).entry.entry_id, "version": VERSION}


@callback
def async_register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, "answer"):
        return

    def bind(handler):
        async def run(call: ServiceCall):
            by = await _caller(hass, call)
            return await handler(hass, call, by)
        return run

    hass.services.async_register(DOMAIN, "answer", bind(_answer), schema=ANSWER_SCHEMA)
    hass.services.async_register(DOMAIN, "check_schedule", bind(_check_schedule), schema=vol.Schema({}))
    hass.services.async_register(DOMAIN, "link", bind(_link), schema=LINK_SCHEMA,
                                 supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "unlink", bind(_unlink), schema=UNLINK_SCHEMA,
                                 supports_response=SupportsResponse.ONLY)


@callback
def async_remove_services(hass: HomeAssistant) -> None:
    for name in SERVICES:
        hass.services.async_remove(DOMAIN, name)


async def prune_links(hass: HomeAssistant, store) -> None:
    """Drop links whose module's config entry no longer exists."""
    links = store.extra.get("links") or {}
    gone = [d for d, link in links.items() if hass.config_entries.async_get_entry(link["entry_id"]) is None]
    for domain in gone:
        links.pop(domain, None)
    if gone:
        await store.async_save()


def watch_links(hass: HomeAssistant, store):
    """Prune on every config entry change; returns the unsubscribe."""

    @callback
    def changed(change, entry) -> None:
        hass.async_create_task(prune_links(hass, store))

    return async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, changed)
