"""Asking the owner a question, on phones, in Home Assistant and on panels."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util

from .flow import Question

_LOGGER = logging.getLogger(__name__)

PAGE_URL = "/backup-power"
ACTION_PREFIX = "BACKUP_POWER_"
QUESTION_NOTIFICATION = "backup_power_question"
TEST_NOTIFICATION = "backup_power_test_question"  # its own, so a real question's is never dismissed by a test
NOTICE_NOTIFICATION = "backup_power_notice"
CLOSE_TITLE = "Backup power"
PANEL_HINT = "\nAnswer on your phone or the Backup power page."
ACTION_EVENT = "mobile_app_notification_action"
PANELS_DOMAIN = "nspanel_companion"
TAG_PREFIX = "backup_power_"  # a question's tag on phones and panels: the prefix and its id
PANEL_EVENT = "nspanel_companion_notification_action"
PANEL_ANSWERS = {"KEEP": "keep", "OFF": "off"}
PANEL_RESULT_MAX = 120  # clear_notification refuses a longer result, and the question would stay up
CALL_TIMEOUT_S = 20  # a target that does not answer is given up on: the pass holds a lock


@dataclass
class AskTargets:
    phones: list[str]
    ha: bool
    panels: bool
    phone_alert: str = "time_sensitive"  # one of PHONE_ALERTS
    panel_devices: list[str] | None = None  # None: every panel; else only these device ids


#: How a question reaches a phone. Critical sounds at full volume through mute and Focus;
#: time-sensitive gets through Focus at the phone's own volume; normal is an ordinary notification.
PHONE_ALERTS = ("time_sensitive", "critical", "normal")
_INTERRUPTION = {"time_sensitive": "time-sensitive", "critical": "critical", "normal": "active"}


def _phone_alert(level: str) -> dict[str, Any]:
    """The push fields for a level; only critical uses Android's alarm channel."""
    if level == "critical":
        return {"push": {"interruption-level": "critical",
                         "sound": {"name": "default", "critical": 1, "volume": 1.0}},
                "channel": "alarm_stream"}
    return {"push": {"interruption-level": _INTERRUPTION.get(level, "time-sensitive")}}


def _tag(q: Question) -> str:
    return f"{TAG_PREFIX}{q.id}"


def _actions(q: Question) -> list[dict[str, str]]:
    keep = {"action": f"{ACTION_PREFIX}KEEP_{q.id}", "title": "Keep on"}
    off_title = "Turn off now" if q.kind == "off" else "Turn off"
    off = {"action": f"{ACTION_PREFIX}OFF_{q.id}", "title": off_title}
    return [off, keep] if q.kind == "off" else [keep, off]


def _panel_actions(q: Question) -> list[dict[str, str]]:
    """The panel's buttons, in display order: destructive on the right."""
    if q.kind == "off":
        return [{"action": "KEEP", "title": "Keep on", "style": "normal"},
                {"action": "OFF", "title": "Turn off now", "style": "destructive"}]
    return [{"action": "KEEP", "title": "Keep on", "style": "primary"},
            {"action": "OFF", "title": "Turn off", "style": "destructive"}]


def _countdown(q: Question, label: str | None = None) -> dict[str, str]:
    """To the deadline, in local time with its offset; the label says what no answer does, as the page does."""
    until = dt_util.as_local(q.deadline).replace(microsecond=0).isoformat()
    return {"until": until, "label": label or ("AC turns off in" if q.default == "off" else "Answer within")}


def panel_devices(hass: HomeAssistant) -> list[dr.DeviceEntry]:
    """Every device nspanel_companion identifies as a panel: what the page lists and what questions go to."""
    # Among nspanel_companion's own devices: reading the whole registry through
    # `.devices` is deprecated and stops working in Home Assistant 2027.9.
    reg = dr.async_get(hass)
    return [d for entry in hass.config_entries.async_entries(PANELS_DOMAIN)
            for d in dr.async_entries_for_config_entry(reg, entry.entry_id)
            if any(len(i) >= 2 and i[0] == PANELS_DOMAIN for i in d.identifiers)]


class Asker:
    def __init__(
        self,
        hass: HomeAssistant,
        on_answer: Callable[[str, Literal["keep", "off"], str], Awaitable[None]],
    ) -> None:
        self.hass = hass
        self._on_answer = on_answer
        self._unsubs: list[CALLBACK_TYPE] = []
        self._phones: list[str] = []

    # --- lifecycle ----------------------------------------------------------

    @callback
    def async_start(self) -> None:
        if not self._unsubs:
            self._unsubs = [
                self.hass.bus.async_listen(ACTION_EVENT, self._handle_event),
                self.hass.bus.async_listen(PANEL_EVENT, self._handle_panel_event),
            ]

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []

    async def _answered(self, qid: str, answer: str, by: str) -> None:
        try:
            await self._on_answer(qid, answer, by)  # type: ignore[arg-type]
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Handling the answer to question %s failed", qid)

    async def _handle_event(self, event: Event) -> None:
        action = str(event.data.get("action", ""))
        if not action.startswith(ACTION_PREFIX):
            return
        rest = action[len(ACTION_PREFIX):]
        for prefix, answer in (("KEEP_", "keep"), ("OFF_", "off")):
            if rest.startswith(prefix) and len(rest) > len(prefix):
                qid = rest[len(prefix):]
                by = event.data.get("sourceDeviceName")
                if not by:
                    by = self._phones[0] if len(self._phones) == 1 else "phone"
                await self._answered(qid, answer, by)
                return

    async def _handle_panel_event(self, event: Event) -> None:
        """A panel's button. Whether the question is still open is on_answer's to decide."""
        tag, action = event.data.get("tag"), event.data.get("action")
        if not isinstance(tag, str) or not tag.startswith(TAG_PREFIX) or tag == TAG_PREFIX:
            return
        answer = PANEL_ANSWERS.get(action) if isinstance(action, str) else None
        if answer is None:
            return
        await self._answered(tag[len(TAG_PREFIX):], answer, str(event.data.get("panel_name") or "panel"))

    # --- sending ------------------------------------------------------------

    async def _call(self, domain: str, service: str, data: dict[str, Any]) -> None:
        try:
            async with asyncio.timeout(CALL_TIMEOUT_S):
                await self.hass.services.async_call(domain, service, data, blocking=True)
        except TimeoutError:
            _LOGGER.warning("%s.%s did not answer in %s s", domain, service, CALL_TIMEOUT_S)
        except Exception as err:  # noqa: BLE001 - one target failing must not stop the rest
            _LOGGER.warning("%s.%s failed: %s", domain, service, err)

    async def _phones_send(self, phones: list[str], data: dict[str, Any]) -> None:
        for svc in phones:
            await self._call("notify", svc, data)

    def _panel_devices(self) -> list[str]:
        """Every device nspanel_companion identifies as a panel (its notify needs a target)."""
        return [d.id for d in panel_devices(self.hass)]

    def _panels_new(self) -> bool:
        """nspanel_companion that shows buttons and clears by tag (0.82.0 on)."""
        return self.hass.services.has_service(PANELS_DOMAIN, "clear_notification")

    async def _panels_send(
        self, message: str, importance: str, title: str, only: list[str] | None = None
    ) -> None:
        if not self.hass.services.has_service(PANELS_DOMAIN, "notify"):
            return
        devices = [d for d in self._panel_devices() if only is None or d in only]
        if not devices:
            return
        await self._call(
            PANELS_DOMAIN,
            "notify",
            {"title": title, "message": message, "importance": importance, "device_id": devices},
        )

    async def _panels_ask(self, q: Question, title: str, message: str, only: list[str] | None,
                          countdown_label: str | None = None) -> None:
        """The question with its buttons and a countdown; no target is every panel."""
        data: dict[str, Any] = {
            "title": title, "message": message, "importance": "important", "tag": _tag(q),
            "actions": _panel_actions(q), "countdown": _countdown(q, countdown_label),
        }
        if only is not None:
            devices = [d for d in self._panel_devices() if d in only]
            if not devices:
                return  # an empty target would reach every panel
            data["device_id"] = devices
        await self._call(PANELS_DOMAIN, "notify", data)

    async def ask(
        self, q: Question, title: str, message: str, targets: AskTargets,
        notification_id: str = QUESTION_NOTIFICATION, countdown_label: str | None = None,
    ) -> None:
        self._phones = list(targets.phones)
        data: dict[str, Any] = {
            "tag": _tag(q),
            "actions": _actions(q),
            "url": PAGE_URL,
            "clickAction": PAGE_URL,
            "priority": "high",
            "ttl": 0,
        }
        data.update(_phone_alert(targets.phone_alert))
        await self._phones_send(
            targets.phones, {"title": title, "message": message, "data": data}
        )
        if targets.ha:
            await self._call(
                "persistent_notification",
                "create",
                {
                    "notification_id": notification_id,
                    "title": title,
                    "message": f"{message}\n\n[Answer on the Backup power page]({PAGE_URL})",
                },
            )
        if targets.panels:
            if self._panels_new():
                await self._panels_ask(q, title, message, targets.panel_devices, countdown_label)
            else:
                await self._panels_send(message + PANEL_HINT, "important", title, targets.panel_devices)

    async def close(
        self, q: Question, result_text: str, targets: AskTargets, keep_action: bool = False,
        notification_id: str = QUESTION_NOTIFICATION,
    ) -> None:
        """Clear the question everywhere and say how it ended.

        `keep_action`: the result still offers "Keep AC on" (an off that keeps failing).
        """
        result: dict[str, Any] = {"title": CLOSE_TITLE, "message": result_text}
        if keep_action:
            result["data"] = {
                "tag": _tag(q),
                "actions": [{"action": f"{ACTION_PREFIX}KEEP_{q.id}", "title": "Keep AC on"}],
            }
        for svc in targets.phones:
            await self._call(
                "notify", svc, {"message": "clear_notification", "data": {"tag": _tag(q)}}
            )
            await self._call("notify", svc, result)
        await self._call(
            "persistent_notification", "dismiss", {"notification_id": notification_id}
        )
        if self._panels_new():
            # Broadcast, whoever was asked: a panel without the tag ignores it, and one still
            # showing the question (asked before the panel choice changed) is closed with the rest.
            await self._call(PANELS_DOMAIN, "clear_notification",
                             {"tag": _tag(q), "result": result_text[:PANEL_RESULT_MAX]})
        elif targets.panels:
            await self._panels_send(result_text, "normal", CLOSE_TITLE, targets.panel_devices)

    async def notice(self, title: str, message: str, targets: AskTargets) -> None:
        await self._phones_send(targets.phones, {"title": title, "message": message})
        if targets.ha:
            await self._call(
                "persistent_notification",
                "create",
                {"notification_id": NOTICE_NOTIFICATION, "title": title, "message": message},
            )
        if targets.panels:
            await self._panels_send(message, "normal", title, targets.panel_devices)

    async def panel_notice(self, text: str, targets: AskTargets) -> None:
        """A result for panels that no longer show the question (cleared by tag): a plain notice.

        Without clear_notification, `close` already sent the result as a notice.
        """
        if targets.panels and self._panels_new():
            await self._panels_send(text, "normal", CLOSE_TITLE, targets.panel_devices)

    async def dismiss(self, notification_id: str) -> None:
        await self._call("persistent_notification", "dismiss", {"notification_id": notification_id})
