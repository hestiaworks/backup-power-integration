"""Asking the owner a question, on phones, in Home Assistant and on panels."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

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
CALL_TIMEOUT_S = 20  # a target that does not answer is given up on: the pass holds a lock


@dataclass
class AskTargets:
    phones: list[str]
    ha: bool
    panels: bool
    critical_keep: bool = True
    panel_devices: list[str] | None = None  # None: every panel; else only these device ids


def _tag(q: Question) -> str:
    return f"backup_power_{q.id}"


def _actions(q: Question) -> list[dict[str, str]]:
    keep = {"action": f"{ACTION_PREFIX}KEEP_{q.id}", "title": "Keep on"}
    off_title = "Turn off now" if q.kind == "off" else "Turn off"
    off = {"action": f"{ACTION_PREFIX}OFF_{q.id}", "title": off_title}
    return [off, keep] if q.kind == "off" else [keep, off]


def panel_devices(hass: HomeAssistant) -> list[dr.DeviceEntry]:
    """Every device nspanel_companion identifies as a panel: what the page lists and what questions go to."""
    return [d for d in dr.async_get(hass).devices.values()
            if any(len(i) >= 2 and i[0] == PANELS_DOMAIN for i in d.identifiers)]


class Asker:
    def __init__(
        self,
        hass: HomeAssistant,
        on_answer: Callable[[str, Literal["keep", "off"], str], Awaitable[None]],
    ) -> None:
        self.hass = hass
        self._on_answer = on_answer
        self._unsub: CALLBACK_TYPE | None = None
        self._phones: list[str] = []

    # --- lifecycle ----------------------------------------------------------

    @callback
    def async_start(self) -> None:
        if self._unsub is None:
            self._unsub = self.hass.bus.async_listen(ACTION_EVENT, self._handle_event)

    @callback
    def async_stop(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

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
                try:
                    await self._on_answer(qid, answer, by)  # type: ignore[arg-type]
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Handling the answer to question %s failed", qid)
                return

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

    async def ask(
        self, q: Question, title: str, message: str, targets: AskTargets,
        notification_id: str = QUESTION_NOTIFICATION,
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
        if q.kind == "keep" and targets.critical_keep:
            data["push"] = {
                "interruption-level": "critical",
                "sound": {"name": "default", "critical": 1, "volume": 1.0},
            }
            data["channel"] = "alarm_stream"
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
        if targets.panels:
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
