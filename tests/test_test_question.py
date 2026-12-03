"""Settings › Who is asked › Send a test question: a question that switches nothing."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.backup_power.flow import Question

from .test_coordinator import AC, GRID, PHONE, T0, Switches, advance, at_t0, house, notify, start, storage  # noqa: F401
from .test_entities import _asking

MESSAGE = "Test — nothing will be switched. Keep the battery’s AC on?"


async def ask(client, n, type_, **data):
    await client.send_json({"id": n, "type": f"backup_power/{type_}", **data})
    return await client.receive_json()


async def ready(hass, hass_storage, freezer, settings=None, ac="off"):
    storage(hass_storage, settings)
    sw = Switches(hass)
    house(hass, ac=ac)
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)  # past the startup grace
    return sw, c


def qid_of(notify_calls) -> str:
    action = notify_calls[-1].data["data"]["actions"][0]["action"]
    return action.split("_", 3)[-1]


def press(hass, qid, answer="KEEP", by="Alex’s iPhone"):
    hass.bus.async_fire("mobile_app_notification_action",
                        {"action": f"BACKUP_POWER_{answer}_{qid}", "sourceDeviceName": by})


async def test_send_asks_the_saved_targets_with_a_test_id(hass, hass_storage, at_t0, notify, hass_ws_client):
    pn = async_mock_service(hass, "persistent_notification", "create")
    sw, c = await ready(hass, hass_storage, at_t0, {"ask_ha": True})
    client = await hass_ws_client(hass)
    res = await ask(client, 1, "test_question")
    assert res["success"], res
    sent = notify[-1].data
    assert sent["title"] == "Test question" and sent["message"] == MESSAGE
    titles = [a["title"] for a in sent["data"]["actions"]]
    assert titles == ["Keep on", "Turn off"]
    qid = qid_of(notify)
    assert qid.startswith("test-") and qid == f"test-{int(T0.timestamp()) + 150}"
    assert sent["data"]["tag"] == f"backup_power_{qid}"
    assert pn[-1].data["title"] == "Test question" and pn[-1].data["message"].startswith(MESSAGE)
    assert pn[-1].data["notification_id"] != "backup_power_question"  # a real question keeps its own
    t = c.data["test"]
    assert t["status"] == "waiting" and t["sent_at"] and t["answered_by"] is None and t["answer"] is None
    assert res["result"]["test"] == t
    assert c.flow.question is None and c.data["question"] is None
    assert sw.calls == []


async def test_idle_before_any_test(hass, hass_storage, at_t0, notify):
    sw, c = await ready(hass, hass_storage, at_t0)
    assert c.data["test"] == {"status": "idle", "sent_at": None, "answered_by": None, "answer": None,
                              "answered_at": None}


async def test_an_answer_closes_the_test_and_never_reaches_the_flow(hass, hass_storage, at_t0, notify):
    sw, c = await ready(hass, hass_storage, at_t0, ac="on")
    log_before = list(c.data["log"])
    await c.send_test()
    qid = qid_of(notify)
    calls = len(notify)
    press(hass, qid, "OFF")
    await hass.async_block_till_done(wait_background_tasks=True)
    t = c.data["test"]
    assert t["status"] == "answered" and t["answer"] == "off" and t["answered_by"] == "Alex’s iPhone"
    assert t["answered_at"]
    after = [n.data for n in notify[calls:]]
    assert {"message": "clear_notification", "data": {"tag": f"backup_power_{qid}"}} in after
    assert after[-1]["message"] == "Test answered on Alex’s iPhone · Turn off"
    assert sw.calls == []  # AC stays on: nothing is switched
    assert c.data["state"] == "standby" and c.data["question"] is None
    assert c.data["log"] == log_before  # no history line
    assert c.data["problems"] == [] or all("test" not in p["key"] for p in c.data["problems"])
    assert c.history.outages(T0 - timedelta(days=1), T0 + timedelta(days=1)) == []
    # a second answer to the same test does nothing
    assert await c.answer(qid, "keep", "Pixel") is False
    assert c.data["test"]["answer"] == "off"


async def test_keep_answer_reads_keep_on(hass, hass_storage, at_t0, notify):
    sw, c = await ready(hass, hass_storage, at_t0)
    await c.send_test()
    assert await c.answer(qid_of(notify), "keep", "Living room panel") is True
    assert notify[-1].data["message"] == "Test answered on Living room panel · Keep on"
    assert c.data["test"]["answer"] == "keep"


async def test_refused_while_a_real_question_is_open(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await _asking(hass, hass_storage, at_t0)
    assert c.data["question"] is not None
    calls = len(notify)
    res = await ask(await hass_ws_client(hass), 1, "test_question")
    assert not res["success"]
    assert res["error"]["message"] == "A real question is open — answer that first."
    assert len(notify) == calls and c.data["test"]["status"] == "idle"


async def test_only_one_test_at_a_time(hass, hass_storage, at_t0, notify, hass_ws_client):
    sw, c = await ready(hass, hass_storage, at_t0)
    client = await hass_ws_client(hass)
    assert (await ask(client, 1, "test_question"))["success"]
    calls = len(notify)
    res = await ask(client, 2, "test_question")
    assert not res["success"] and res["error"]["code"] == "test_waiting"
    assert len(notify) == calls


async def test_cancel_clears_every_copy(hass, hass_storage, at_t0, notify, hass_ws_client):
    dismiss = async_mock_service(hass, "persistent_notification", "dismiss")
    async_mock_service(hass, "persistent_notification", "create")
    sw, c = await ready(hass, hass_storage, at_t0, {"ask_ha": True})
    client = await hass_ws_client(hass)
    assert (await ask(client, 1, "test_question"))["success"]
    qid = qid_of(notify)
    calls = len(notify)
    res = await ask(client, 2, "test_question/cancel")
    assert res["success"], res
    after = [n.data for n in notify[calls:]]
    assert {"message": "clear_notification", "data": {"tag": f"backup_power_{qid}"}} in after
    assert dismiss and dismiss[-1].data["notification_id"] != "backup_power_question"
    assert c.data["test"]["status"] == "idle"
    assert await c.answer(qid, "keep", "Alex’s iPhone") is False  # too late: nothing waits
    res = await ask(client, 3, "test_question/cancel")
    assert not res["success"] and res["error"]["code"] == "no_test"
    assert (await ask(client, 4, "test_question"))["success"]  # a new one may go out


async def test_no_answer_in_ten_minutes_expires_it(hass, hass_storage, at_t0, notify):
    sw, c = await ready(hass, hass_storage, at_t0)
    await c.send_test()
    qid = qid_of(notify)
    await advance(hass, at_t0, 9 * 60)
    assert c.data["test"]["status"] == "waiting"
    await advance(hass, at_t0, 75)
    assert c.data["test"]["status"] == "expired"
    assert {"message": "clear_notification", "data": {"tag": f"backup_power_{qid}"}} in [n.data for n in notify]
    assert notify[-1].data["message"] == "Test question: no answer in 10 min"
    assert await c.answer(qid, "keep", "Alex’s iPhone") is False
    assert sw.calls == []


async def test_a_real_question_clears_a_waiting_test(hass, hass_storage, at_t0, notify):
    dismissed = async_mock_service(hass, "persistent_notification", "dismiss")
    async_mock_service(hass, "persistent_notification", "create")
    sw, c = await ready(hass, hass_storage, at_t0, {"ask_ha": True}, ac="on")
    await c.send_test()
    qid = qid_of(notify)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, at_t0, 45)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["state"] == "asking_keep"
    assert c.data["test"]["status"] == "cancelled" and c.data["test"]["reason"] == "A real question was asked"
    assert {"message": "clear_notification", "data": {"tag": f"backup_power_{qid}"}} in [n.data for n in notify]
    # once at start-up, once for the test closed by the real question
    assert [d.data["notification_id"] for d in dismissed] == ["backup_power_test_question"] * 2
    titles = [n.data.get("title") for n in notify]
    assert "Power is out" in titles


async def test_the_test_close_waits_for_its_send(hass, hass_storage, at_t0, notify):
    order, gate = [], asyncio.Event()

    async def slow_notify(call):
        first = "notify" not in order
        order.append("notify")
        if first:
            await gate.wait()
            order.append("notify done")

    async def clear(call):
        order.append("clear")

    hass.services.async_register("nspanel_companion", "notify", slow_notify)
    hass.services.async_register("nspanel_companion", "clear_notification", clear)
    sw, c = await ready(hass, hass_storage, at_t0, {"ask_panels": True}, ac="on")
    send = hass.async_create_task(c.send_test())
    while "notify" not in order:
        await asyncio.sleep(0)
    now = dt_util.utcnow()
    await c._ask(now, Question("keep-1", "keep", now, now + timedelta(minutes=2), "off"))
    assert "clear" not in order  # the test's send has not finished
    gate.set()
    await send
    await hass.async_block_till_done(wait_background_tasks=True)
    assert order.index("clear") > order.index("notify done")
    assert c.data["test"]["status"] == "cancelled"


async def test_start_up_dismisses_a_leftover_test_notification(hass, hass_storage, at_t0, notify):
    dismissed = async_mock_service(hass, "persistent_notification", "dismiss")
    sw, c = await ready(hass, hass_storage, at_t0, {"ask_ha": True})
    assert [d.data["notification_id"] for d in dismissed] == ["backup_power_test_question"]


async def test_nobody_to_ask_is_refused(hass, hass_storage, at_t0, notify, hass_ws_client):
    sw, c = await ready(hass, hass_storage, at_t0, {"phones": [], "ask_ha": False, "ask_panels": False})
    res = await ask(await hass_ws_client(hass), 1, "test_question")
    assert not res["success"] and res["error"]["code"] == "nobody"
    assert c.data["test"]["status"] == "idle"


# --- panels with buttons (nspanel_companion with clear_notification) ------------------------------


def new_panels(hass):
    return (async_mock_service(hass, "nspanel_companion", "notify"),
            async_mock_service(hass, "nspanel_companion", "clear_notification"))


def press_panel(hass, tag, action, name="Kitchen panel"):
    hass.bus.async_fire("nspanel_companion_notification_action",
                        {"tag": tag, "action": action, "notification_id": "n1", "panel_id": "p1",
                         "panel_name": name, "device_id": "d1"})


async def test_the_test_question_goes_to_panels_with_buttons(hass, hass_storage, at_t0, notify, hass_ws_client):
    panel, clear = new_panels(hass)
    sw, c = await ready(hass, hass_storage, at_t0, {"ask_panels": True})
    client = await hass_ws_client(hass)
    assert (await ask(client, 1, "test_question"))["success"]
    qid = qid_of(notify)
    d = panel[-1].data
    assert d["tag"] == f"backup_power_{qid}" and qid.startswith("test-") and "device_id" not in d
    assert d["message"] == MESSAGE and [a["action"] for a in d["actions"]] == ["KEEP", "OFF"]
    assert d["countdown"]["label"] == "Answer within"  # nothing is switched, whatever the default says
    assert (await ask(client, 2, "test_question/cancel"))["success"]
    assert clear[-1].data == {"tag": f"backup_power_{qid}", "result": "Test question cancelled"}
    assert sw.calls == []


async def test_a_panel_answers_the_test_question_once(hass, hass_storage, at_t0, notify):
    panel, clear = new_panels(hass)
    sw, c = await ready(hass, hass_storage, at_t0, {"ask_panels": True}, ac="on")
    await c.send_test()
    qid = qid_of(notify)
    assert panel[-1].data["tag"] == f"backup_power_{qid}"
    press_panel(hass, f"backup_power_{qid}", "OFF")
    await hass.async_block_till_done(wait_background_tasks=True)
    t = c.data["test"]
    assert t["status"] == "answered" and t["answer"] == "off" and t["answered_by"] == "Kitchen panel"
    assert clear[-1].data == {"tag": f"backup_power_{qid}", "result": "Test answered on Kitchen panel · Turn off"}
    clears = len(clear)
    press_panel(hass, f"backup_power_{qid}", "KEEP", name="Hall panel")  # a late answer does nothing
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["test"]["answer"] == "off" and len(clear) == clears
    assert sw.calls == [] and c.flow.question is None


async def test_a_panel_answers_only_the_open_question(hass, hass_storage, at_t0, notify):
    panel, clear = new_panels(hass)
    entry, c = await _asking(hass, hass_storage, at_t0, {"ask_panels": True})
    q = c.data["question"]
    assert q["kind"] == "keep" and panel[-1].data["tag"] == f"backup_power_{q['id']}"
    log_before = list(c.data["log"])
    for tag, action in (("backup_power_keep-1", "OFF"),          # an older question
                        (f"backup_power_{q['id']}", "MAYBE"),    # not a button we sent
                        (f"washer_{q['id']}", "OFF")):           # someone else's question
        press_panel(hass, tag, action)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["question"] is not None and c.data["state"] == "asking_keep" and clear == []
    assert c.data["log"] == log_before
    press_panel(hass, f"backup_power_{q['id']}", "KEEP")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["question"] is None
    assert clear[-1].data == {"tag": f"backup_power_{q['id']}", "result": "Kept on — answered on Kitchen panel"}
    state, log, clears = c.data["state"], list(c.data["log"]), len(clear)
    press_panel(hass, f"backup_power_{q['id']}", "OFF", name="Hall panel")  # the question is closed
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["state"] == state and c.data["log"] == log and len(clear) == clears


async def test_the_page_gets_the_test_id_and_deadline_while_it_waits(hass, hass_storage, at_t0, notify, hass_ws_client):
    sw, c = await ready(hass, hass_storage, at_t0, ac="on")
    await c.send_test()
    t = c.data["test"]
    assert t["question_id"] == qid_of(notify) and t["deadline"]
    # The Now page answers it the way it answers a real question.
    res = await ask(await hass_ws_client(hass), 1, "answer", question_id=t["question_id"], answer="keep")
    assert res["success"]
    await hass.async_block_till_done(wait_background_tasks=True)
    t = c.data["test"]
    assert t["status"] == "answered" and t["answer"] == "keep"
    assert t["question_id"] is None and t["deadline"] is None
    assert sw.calls == []


async def test_refused_while_a_turn_off_is_being_retried(hass, hass_storage, at_t0, notify, hass_ws_client, monkeypatch):
    sw, c = await ready(hass, hass_storage, at_t0)
    monkeypatch.setattr(type(c.flow), "retrying", property(lambda self: True))
    calls = len(notify)
    res = await ask(await hass_ws_client(hass), 1, "test_question")
    assert not res["success"] and res["error"]["code"] == "off_retrying"
    assert len(notify) == calls and c.data["test"]["status"] == "idle"
