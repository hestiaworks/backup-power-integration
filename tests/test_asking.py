"""Asking the owner: phones, Home Assistant, panels, answers, clearing."""

from datetime import datetime, timedelta, timezone

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.backup_power.asking import AskTargets, Asker
from custom_components.backup_power.flow import Question

T0 = datetime(2026, 12, 2, 16, 0, tzinfo=timezone.utc)


def q(kind="keep"):
    return Question("q1", kind, T0, T0 + timedelta(minutes=5), "off")


def targets(**kw):
    base = dict(phones=["mobile_app_iphone"], ha=True, panels=True)
    base.update(kw)
    return AskTargets(**base)


async def make(hass):
    answers = []

    async def on_answer(qid, answer, by):
        answers.append((qid, answer, by))

    asker = Asker(hass, on_answer)
    asker.async_start()
    return asker, answers


async def test_ask_sends_phone_actions_with_tag(hass: HomeAssistant):
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    asker, _ = await make(hass)
    await asker.ask(q("keep"), "Power is out", "Keep AC on?", targets(ha=False, panels=False))
    d = notify[0].data
    assert d["title"] == "Power is out" and d["message"] == "Keep AC on?"
    data = d["data"]
    assert data["tag"] == "backup_power_q1"
    assert data["actions"] == [
        {"action": "BACKUP_POWER_KEEP_q1", "title": "Keep on"},
        {"action": "BACKUP_POWER_OFF_q1", "title": "Turn off"},
    ]
    assert data["url"] == "/backup-power" and data["clickAction"] == "/backup-power"
    assert data["priority"] == "high" and data["ttl"] == 0


async def test_off_question_action_order(hass: HomeAssistant):
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    asker, _ = await make(hass)
    await asker.ask(q("off"), "t", "m", targets(ha=False, panels=False))
    data = notify[0].data["data"]
    assert data["actions"] == [
        {"action": "BACKUP_POWER_OFF_q1", "title": "Turn off now"},
        {"action": "BACKUP_POWER_KEEP_q1", "title": "Keep on"},
    ]
    assert "push" not in data and "channel" not in data


async def test_keep_question_is_critical(hass: HomeAssistant):
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    asker, _ = await make(hass)
    await asker.ask(q("keep"), "t", "m", targets(ha=False, panels=False))
    data = notify[0].data["data"]
    assert data["push"] == {
        "interruption-level": "critical",
        "sound": {"name": "default", "critical": 1, "volume": 1.0},
    }
    assert data["channel"] == "alarm_stream"
    notify.clear()
    await asker.ask(q("keep"), "t", "m", targets(ha=False, panels=False, critical_keep=False))
    assert "push" not in notify[0].data["data"]


async def test_ask_creates_persistent_notification(hass: HomeAssistant):
    pn = async_mock_service(hass, "persistent_notification", "create")
    asker, _ = await make(hass)
    await asker.ask(q(), "Power is out", "Keep AC on?", targets(phones=[], panels=False))
    d = pn[0].data
    assert d["notification_id"] == "backup_power_question"
    assert "/backup-power" in d["message"] and "Keep AC on?" in d["message"]
    assert d["title"] == "Power is out"


async def test_panels_skipped_when_nspanel_missing(hass: HomeAssistant):
    asker, _ = await make(hass)
    await asker.ask(q(), "t", "m", targets(phones=[], ha=False))  # no raise


def add_panels(hass, *ids):
    """Device-registry devices nspanel_companion made, one per panel; and a device that is not one."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from homeassistant.helpers import device_registry as dr

    entry = MockConfigEntry(domain="nspanel_companion")
    entry.add_to_hass(hass)
    reg = dr.async_get(hass)
    reg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("other", "x")})
    return [reg.async_get_or_create(config_entry_id=entry.entry_id,
                                    identifiers={("nspanel_companion", i)}).id for i in ids]


async def test_panels_asked_when_present(hass: HomeAssistant):
    panel = async_mock_service(hass, "nspanel_companion", "notify")
    devices = add_panels(hass, "kitchen", "hall")
    asker, _ = await make(hass)
    await asker.ask(q(), "t", "Keep AC on?", targets(phones=[], ha=False))
    d = panel[0].data
    assert d["importance"] == "important" and sorted(d["device_id"]) == sorted(devices)
    assert d["message"] == "Keep AC on?\nAnswer on your phone or the Backup power page."
    panel.clear()
    await asker.notice("t", "hello", targets(phones=[], ha=False))
    assert panel[0].data["importance"] == "normal" and panel[0].data["message"] == "hello"
    assert sorted(panel[0].data["device_id"]) == sorted(devices)


async def test_no_panel_devices_no_panel_call(hass: HomeAssistant):
    panel = async_mock_service(hass, "nspanel_companion", "notify")
    asker, _ = await make(hass)
    await asker.ask(q(), "t", "Keep AC on?", targets(phones=[], ha=False))
    assert panel == []


async def test_a_hanging_target_is_given_up_on(hass: HomeAssistant):
    import asyncio
    from unittest.mock import patch

    async def hang(call):
        await asyncio.Event().wait()

    hass.services.async_register("notify", "mobile_app_iphone", hang)
    pn = async_mock_service(hass, "persistent_notification", "create")
    asker, _ = await make(hass)
    with patch("custom_components.backup_power.asking.CALL_TIMEOUT_S", 0.05):
        await asyncio.wait_for(asker.ask(q(), "t", "m", targets(panels=False)), 2)
    assert len(pn) == 1


async def test_action_event_calls_on_answer(hass: HomeAssistant):
    asker, answers = await make(hass)
    hass.bus.async_fire(
        "mobile_app_notification_action",
        {"action": "BACKUP_POWER_OFF_q1", "sourceDeviceName": "Alex's iPhone"},
    )
    await hass.async_block_till_done()
    assert answers == [("q1", "off", "Alex's iPhone")]
    hass.bus.async_fire("mobile_app_notification_action", {"action": "SOMETHING_ELSE"})
    hass.bus.async_fire("mobile_app_notification_action", {"action": "BACKUP_POWER_KEEP_q2"})
    await hass.async_block_till_done()
    assert answers[1:] == [("q2", "keep", "phone")]
    asker.async_stop()
    hass.bus.async_fire("mobile_app_notification_action", {"action": "BACKUP_POWER_KEEP_q3"})
    await hass.async_block_till_done()
    assert len(answers) == 2


async def test_single_phone_names_the_answerer(hass: HomeAssistant):
    asker, answers = await make(hass)
    async_mock_service(hass, "notify", "mobile_app_iphone")
    await asker.ask(q(), "t", "m", targets(ha=False, panels=False))
    hass.bus.async_fire("mobile_app_notification_action", {"action": "BACKUP_POWER_KEEP_q1"})
    await hass.async_block_till_done()
    assert answers == [("q1", "keep", "mobile_app_iphone")]


async def test_close_clears_by_tag_and_dismisses(hass: HomeAssistant):
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    dismiss = async_mock_service(hass, "persistent_notification", "dismiss")
    panel = async_mock_service(hass, "nspanel_companion", "notify")
    add_panels(hass, "kitchen")
    asker, _ = await make(hass)
    await asker.close(q(), "Kept on - answered on Alex's iPhone", targets())
    assert notify[0].data["message"] == "clear_notification"
    assert notify[0].data["data"] == {"tag": "backup_power_q1"}
    assert notify[1].data["title"] == "Backup power"
    assert notify[1].data["message"] == "Kept on - answered on Alex's iPhone"
    assert dismiss[0].data == {"notification_id": "backup_power_question"}
    assert panel[0].data["importance"] == "normal"
    assert panel[0].data["message"] == "Kept on - answered on Alex's iPhone"


async def test_notice_goes_everywhere_plain(hass: HomeAssistant):
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    pn = async_mock_service(hass, "persistent_notification", "create")
    asker, _ = await make(hass)
    await asker.notice("Backup power", "Running on battery", targets(panels=False))
    assert "actions" not in notify[0].data.get("data", {})
    assert pn[0].data["notification_id"] == "backup_power_notice"


async def test_failing_phone_does_not_block_ha(hass: HomeAssistant):
    async def boom(call):
        raise HomeAssistantError("down")

    hass.services.async_register("notify", "mobile_app_a", boom)
    pn = async_mock_service(hass, "persistent_notification", "create")
    asker, _ = await make(hass)
    await asker.ask(q(), "t", "m", targets(phones=["mobile_app_a", "mobile_app_missing"], panels=False))
    assert len(pn) == 1


async def test_on_answer_exception_is_logged_not_raised(hass: HomeAssistant, caplog):
    async def bad(qid, answer, by):
        raise RuntimeError("flow exploded")

    asker = Asker(hass, bad)
    asker.async_start()
    hass.bus.async_fire("mobile_app_notification_action", {"action": "BACKUP_POWER_KEEP_q1"})
    await hass.async_block_till_done()
    assert "flow exploded" in caplog.text


async def test_close_with_keep_action_offers_keep_ac_on(hass: HomeAssistant):
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    asker, answers = await make(hass)
    await asker.close(q(), "Couldn’t turn AC off", targets(ha=False, panels=False), keep_action=True)
    result = notify[1].data
    assert result["message"] == "Couldn’t turn AC off"
    assert result["data"]["tag"] == "backup_power_q1"
    assert result["data"]["actions"] == [{"action": "BACKUP_POWER_KEEP_q1", "title": "Keep AC on"}]


async def test_only_the_chosen_panels_are_asked(hass: HomeAssistant):
    panel = async_mock_service(hass, "nspanel_companion", "notify")
    kitchen, hall = add_panels(hass, "kitchen", "hall")
    asker, _ = await make(hass)
    await asker.ask(q(), "t", "m", targets(phones=[], ha=False, panel_devices=[hall]))
    assert panel[0].data["device_id"] == [hall]
    panel.clear()
    await asker.ask(q(), "t", "m", targets(phones=[], ha=False, panel_devices=[]))
    assert panel == []
