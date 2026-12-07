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
    assert data["push"] == {"interruption-level": "time-sensitive"} and "channel" not in data


async def test_phone_alert_is_time_sensitive_by_default_for_both_questions(hass: HomeAssistant):
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    asker, _ = await make(hass)
    for kind in ("keep", "off"):
        notify.clear()
        await asker.ask(q(kind), "t", "m", targets(ha=False, panels=False))
        data = notify[0].data["data"]
        assert data["push"] == {"interruption-level": "time-sensitive"}, kind
        assert "channel" not in data, kind


async def test_critical_phone_alert_sounds_through_mute(hass: HomeAssistant):
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    asker, _ = await make(hass)
    await asker.ask(q("keep"), "t", "m", targets(ha=False, panels=False, phone_alert="critical"))
    data = notify[0].data["data"]
    assert data["push"] == {
        "interruption-level": "critical",
        "sound": {"name": "default", "critical": 1, "volume": 1.0},
    }
    assert data["channel"] == "alarm_stream"


async def test_normal_phone_alert_is_an_ordinary_notification(hass: HomeAssistant):
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    asker, _ = await make(hass)
    await asker.ask(q("off"), "t", "m", targets(ha=False, panels=False, phone_alert="normal"))
    data = notify[0].data["data"]
    assert data["push"] == {"interruption-level": "active"}
    assert "channel" not in data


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


# --- the new panel integration: buttons, a countdown, a tag --------------------------------------


def new_panels(hass):
    """nspanel_companion with clear_notification: questions get buttons; returns (notify, clear) calls."""
    return (async_mock_service(hass, "nspanel_companion", "notify"),
            async_mock_service(hass, "nspanel_companion", "clear_notification"))


async def test_new_integration_gets_buttons_countdown_and_tag(hass: HomeAssistant):
    await hass.config.async_set_time_zone("Europe/Kyiv")  # the test default is US/Pacific
    panel, _ = new_panels(hass)
    asker, _ = await make(hass)
    await asker.ask(q("keep"), "Power is out", "Keep AC on?", targets(phones=[], ha=False))
    d = panel[0].data
    assert d["tag"] == "backup_power_q1" and "device_id" not in d and d["message"] == "Keep AC on?"
    assert d["title"] == "Power is out" and d["importance"] == "important"
    assert d["actions"] == [{"action": "KEEP", "title": "Keep on", "style": "primary"},
                            {"action": "OFF", "title": "Turn off", "style": "destructive"}]
    assert d["countdown"] == {"until": "2026-12-02T18:05:00+02:00", "label": "AC turns off in"}


async def test_off_question_buttons_on_panels(hass: HomeAssistant):
    panel, _ = new_panels(hass)
    asker, _ = await make(hass)
    await asker.ask(q("off"), "t", "Turn AC off?", targets(phones=[], ha=False))
    assert panel[0].data["actions"] == [{"action": "KEEP", "title": "Keep on", "style": "normal"},
                                        {"action": "OFF", "title": "Turn off now", "style": "destructive"}]


async def test_countdown_label_when_no_answer_keeps_ac_on(hass: HomeAssistant):
    panel, _ = new_panels(hass)
    asker, _ = await make(hass)
    await asker.ask(Question("off-1", "off", T0, T0 + timedelta(minutes=5), "keep"), "t", "m",
                    targets(phones=[], ha=False))
    assert panel[0].data["countdown"]["label"] == "Answer within"


async def test_countdown_until_has_no_fraction_of_a_second(hass: HomeAssistant):
    panel, _ = new_panels(hass)
    asker, _ = await make(hass)
    late = T0 + timedelta(minutes=5, microseconds=123456)
    await asker.ask(Question("q1", "keep", T0, late, "off"), "t", "m", targets(phones=[], ha=False))
    until = datetime.fromisoformat(panel[0].data["countdown"]["until"])
    assert until.microsecond == 0 and until.utcoffset() is not None and until == late.replace(microsecond=0)


async def test_only_these_panels(hass: HomeAssistant):
    panel, _ = new_panels(hass)
    kitchen, hall = add_panels(hass, "kitchen", "hall")
    asker, _ = await make(hass)
    await asker.ask(q(), "t", "m", targets(phones=[], ha=False, panel_devices=[hall]))
    assert panel[0].data["device_id"] == [hall] and panel[0].data["actions"]
    panel.clear()
    await asker.ask(q(), "t", "m", targets(phones=[], ha=False, panel_devices=[]))
    assert panel == []  # an empty target would reach every panel
    await asker.ask(q(), "t", "m", targets(phones=[], ha=False, panel_devices=["removed-panel"]))
    assert panel == []


async def test_panels_unticked_are_not_asked(hass: HomeAssistant):
    panel, _ = new_panels(hass)
    asker, _ = await make(hass)
    await asker.ask(q(), "t", "m", targets(phones=[], ha=False, panels=False))
    assert panel == []


async def test_close_clears_by_tag_without_a_target(hass: HomeAssistant):
    async_mock_service(hass, "notify", "mobile_app_iphone")
    panel, clear = new_panels(hass)
    add_panels(hass, "kitchen")
    asker, _ = await make(hass)
    await asker.close(q(), "Kept on — answered on iPhone", targets())
    assert [c.data for c in clear] == [{"tag": "backup_power_q1", "result": "Kept on — answered on iPhone"}]
    assert panel == []


async def test_close_result_fits_the_panel(hass: HomeAssistant):
    _, clear = new_panels(hass)
    asker, _ = await make(hass)
    await asker.close(q(), "x" * 200, targets(phones=[], ha=False))
    assert len(clear[0].data["result"]) == 120


async def test_notice_goes_to_the_chosen_panels_plain(hass: HomeAssistant):
    panel, _ = new_panels(hass)
    kitchen, hall = add_panels(hass, "kitchen", "hall")
    asker, _ = await make(hass)
    await asker.notice("t", "hello", targets(phones=[], ha=False, panel_devices=[kitchen]))
    d = panel[0].data
    assert d["device_id"] == [kitchen] and d["importance"] == "normal" and "actions" not in d


def press_panel(hass, tag, action, name="Kitchen panel"):
    hass.bus.async_fire("nspanel_companion_notification_action",
                        {"tag": tag, "action": action, "notification_id": "n1", "panel_id": "p1",
                         "panel_name": name, "device_id": "d1"})


async def test_a_panel_answer_reaches_on_answer(hass: HomeAssistant):
    asker, answers = await make(hass)
    press_panel(hass, "backup_power_q1", "OFF")
    await hass.async_block_till_done()
    assert answers == [("q1", "off", "Kitchen panel")]
    press_panel(hass, "backup_power_keep-1796", "KEEP", name="")
    await hass.async_block_till_done()
    assert answers[1:] == [("keep-1796", "keep", "panel")]


async def test_other_tags_are_not_ours(hass: HomeAssistant):
    asker, answers = await make(hass)
    press_panel(hass, "washer_1", "OFF")
    press_panel(hass, "backup_power_", "OFF")
    press_panel(hass, "backup_power_q1", "MAYBE")
    hass.bus.async_fire("nspanel_companion_notification_action", {"action": "OFF"})
    await hass.async_block_till_done()
    assert answers == []


async def test_panel_listener_starts_once_and_stops(hass: HomeAssistant):
    asker, answers = await make(hass)
    asker.async_start()  # a second start does not listen twice
    press_panel(hass, "backup_power_q1", "KEEP")
    await hass.async_block_till_done()
    assert answers == [("q1", "keep", "Kitchen panel")]
    asker.async_stop()
    press_panel(hass, "backup_power_q2", "KEEP")
    await hass.async_block_till_done()
    assert len(answers) == 1


async def test_panel_devices_does_not_read_the_whole_registry(hass: HomeAssistant, monkeypatch):
    """Reading device_registry.devices is deprecated and stops working in Home Assistant 2027.9."""
    from homeassistant.helpers import device_registry as dr
    from custom_components.backup_power.asking import panel_devices

    ids = add_panels(hass, "hall", "kitchen")
    reg = dr.async_get(hass)
    real = reg.devices

    class NoMapping:
        """Only the supported lookups Home Assistant's own helpers use; reading it as a dict fails."""
        def get_devices_for_config_entry_id(self, entry_id):
            return real.get_devices_for_config_entry_id(entry_id)

    with monkeypatch.context() as m:  # back before teardown, which saves the registry
        m.setattr(reg, "devices", NoMapping())
        found = panel_devices(hass)
    assert sorted(d.id for d in found) == sorted(ids)


def test_texts_for_the_power_back_question():
    from datetime import datetime, timedelta, timezone

    from custom_components.backup_power.flow import CloseQuestion, Question
    from custom_components.backup_power.view import answer_log, ask_text, nobody_answered_off_log

    t = datetime(2026, 12, 7, 16, 32, tzinfo=timezone.utc)
    q = Question("off-1", "off", t, t + timedelta(minutes=5), "off", "back")
    assert ask_text(q) == ("The power is back", "Turn the battery’s AC off? AC turns off in 5 min unless you answer.")
    assert answer_log(CloseQuestion("off-1", "keep", None), "off", 30, "back") == (
        "AC kept on — nobody answered", "As set", "No answer")
    assert nobody_answered_off_log("off", 30, reason="back")[1] == "The power was back and the grid steady"
