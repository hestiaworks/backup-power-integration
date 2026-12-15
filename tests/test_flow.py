"""The outage flow: planned cuts, questions, restore."""

from datetime import datetime, timedelta, timezone

from custom_components.backup_power.const import EVENT_OUTAGE_STARTED, EVENT_RESTORED
from custom_components.backup_power.flow import (
    AcOff,
    AcOn,
    AcAlreadyOff,
    Ask,
    CloseQuestion,
    FireEvent,
    Flow,
    FlowSettings,
    Notice,
    RecordOutage,
    State,
    WriteNote,
)
from custom_components.backup_power.grid import GridReading
from custom_components.backup_power.volyn import Window

T0 = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def m(minutes, base=T0):
    return base + timedelta(minutes=minutes)


def present(since=T0, rebooted=False):
    return GridReading("present", since, rebooted, False)


def lost(since):
    return GridReading("lost", since, False, False)


UNKNOWN = GridReading("unknown", T0, False, False)

# A planned cut 14:00-16:00 (two hours after T0).
W = Window(m(120), m(240), frozenset({"1.1"}))
W2 = Window(m(400), m(520), frozenset({"1.1"}))


def of(actions, kind):
    return [a for a in actions if isinstance(a, kind)]


def armed_flow(settings=None):
    f = Flow(settings or FlowSettings())
    acts = f.step(m(110), present(), False, 80.0, [W])
    assert of(acts, AcOn)
    f.step(m(111), present(), True, 80.0, [W])
    return f


def on_battery_flow(windows=()):
    f = Flow(FlowSettings())
    f.step(T0, present(), True, 80.0, list(windows))
    f.step(m(1), lost(m(1)), True, 80.0, list(windows))
    f.answer(m(2), f.question.id, "keep", "Alex")
    assert f.state is State.ON_BATTERY
    return f


# --- planned cuts -----------------------------------------------------------


def test_arms_lead_minutes_before_window():
    f = Flow(FlowSettings())
    assert f.step(m(109), present(), False, 80.0, [W]) == []
    assert f.state is State.STANDBY
    acts = f.step(m(110), present(), False, 80.0, [W])
    assert acts == [AcOn("planned")]
    assert f.state is State.ARMED


def test_arms_with_ac_already_on_sends_nothing():
    f = Flow(FlowSettings())
    assert f.step(m(115), present(), True, 80.0, [W]) == []
    assert f.state is State.ARMED


def test_use_schedule_off_never_arms():
    f = Flow(FlowSettings(use_schedule=False))
    for t in (110, 120, 160, 200):
        assert f.step(m(t), present(), False, 80.0, [W]) == []
    assert f.state is State.STANDBY


def test_ac_reading_off_while_armed_is_never_switched_back_but_still_waited_for():
    """3 Dec: the battery's cloud said AC off at 17:52, 2 min after it went on; it was on until 18:50."""
    f = armed_flow()
    assert f.step(m(112), present(), False, 80.0, [W]) == []
    assert f.state is State.ARMED  # still waiting for the outage
    for t in (113, 120, 130):  # never switched back on
        assert not of(f.step(m(t), present(), False, 80.0, [W, W2]), AcOn)
    assert f.state is State.WAITING_FOR_CUT
    # the cloud catches up: AC reads on, and the outage goes on as usual
    f.step(m(131), present(), True, 80.0, [W, W2])
    acts = f.step(m(150), present(), True, 80.0, [W, W2])
    assert of(acts, Ask) and acts[0].question.kind == "off"


def test_ac_off_until_the_off_question_closes_the_window_quietly():
    f = armed_flow()
    f.step(m(112), present(), False, 80.0, [W])
    assert not of(f.step(m(149), present(), False, 80.0, [W]), AcAlreadyOff)
    acts = f.step(m(150), present(), False, 80.0, [W, W2])  # start + 30 min: nothing to ask
    assert acts == [AcAlreadyOff(W.start, W.end)] and f.state is State.STANDBY
    for t in (151, 200):
        assert f.step(m(t), present(), False, 80.0, [W, W2]) == []
    # the next window arms again
    assert f.step(m(390), present(), False, 80.0, [W, W2]) == [AcOn("planned")]


def test_ac_off_and_taken_off_the_schedule_closes_quietly_and_can_come_back():
    f = armed_flow()
    f.step(m(112), present(), False, 80.0, [W])
    assert f.step(m(113), present(), False, 80.0, []) == []  # the off reading is doubted for 10 min first
    acts = f.step(m(122), present(), False, 80.0, [])
    assert acts == [AcAlreadyOff(W.start, W.end, True)] and f.state is State.STANDBY
    assert f.step(m(123), present(), False, 80.0, [W]) == [AcOn("planned")]  # put back: armed again


# --- 4 Dec: a doubted off reading, a cloud recheck, the AC timer -------------------------------------


def test_4_dec_off_glitch_then_taken_off_is_still_ours_and_asked():
    """AC on 07:50; cloud said off 07:54:40, on 07:59:30; the window was gone at 07:58:54."""
    f = armed_flow()  # on at m(110), read on at m(111)
    assert f.step(m(114.5), present(), False, 80.0, [W]) == []  # the glitch
    assert f.step(m(118.9), present(), False, 80.0, []) == []  # taken off while AC reads off: held
    acts = f.step(m(119.5), present(), True, 80.0, [])  # reads on again: ours, asked
    assert of(acts, Ask) and acts[0].question.reason == "removed"
    acts = f.step(m(130), present(), True, 80.0, [])
    assert of(acts, AcOff) and f.state is State.STANDBY  # nobody answered: AC off


def test_a_cloud_recheck_shortens_the_doubt_to_90_s():
    f = armed_flow()
    f.recheck_ready = True
    from custom_components.backup_power.flow import Recheck
    assert f.step(m(112), present(), False, 80.0, []) == [Recheck("off")]
    f.recheck_ready = False  # just pressed
    assert f.step(m(113), present(), False, 80.0, []) == []
    acts = f.step(m(113.6), present(), False, 80.0, [])
    assert acts == [AcAlreadyOff(W.start, W.end, True)]


def test_the_cloud_is_asked_again_before_turn_ac_off():
    from custom_components.backup_power.flow import Recheck
    f = armed_flow()
    f.recheck_ready = True
    acts = f.step(m(150), present(), True, 80.0, [W])
    assert acts == [Recheck("before_ask")] and f.question is None
    f.recheck_ready = False
    assert not of(f.step(m(151), present(), True, 80.0, [W]), Ask)
    assert of(f.step(m(151.6), present(), True, 80.0, [W]), Ask)


def test_the_recheck_shows_ac_off_before_turn_ac_off_closes_quietly_at_once():
    from custom_components.backup_power.flow import Recheck
    f = armed_flow()
    f.recheck_ready = True
    assert f.step(m(150), present(), True, 80.0, [W]) == [Recheck("before_ask")]
    acts = f.step(m(151.6), present(), False, 80.0, [W])  # the fresh reading: off
    assert acts == [AcAlreadyOff(W.start, W.end, False)] and not of(acts, Ask)


def test_timer_reset_is_off_by_default():
    from custom_components.backup_power.flow import ResetTimer
    f = armed_flow()
    for t in range(112, 240, 5):
        assert not of(f.step(m(t), present(), True, 80.0, [W]), ResetTimer)


def test_timer_reset_every_50_min_while_waiting_and_kept_on():
    from custom_components.backup_power.flow import ResetTimer
    f = armed_flow(FlowSettings(timer_reset=True))
    resets = []
    for t in range(112, 240):
        acts = f.step(m(t), present(), True, 80.0, [W])
        if f.question is not None:
            f.answer(m(t), f.question.id, "keep", "Alex")  # kept on: still waited for until 16:00
        resets += [t for a in acts if isinstance(a, ResetTimer)]
    assert resets == [160, 210]


def test_no_timer_reset_with_the_power_out():
    from custom_components.backup_power.flow import ResetTimer
    f = armed_flow(FlowSettings(timer_reset=True))
    f.step(m(125), lost(m(125)), True, 80.0, [W])
    f.answer(m(126), f.question.id, "keep", "Alex")
    for t in range(127, 240, 3):
        assert not of(f.step(m(t), lost(m(125)), True, 80.0, [W]), ResetTimer)


def test_power_goes_while_ac_reads_off_is_handled_as_ac_off():
    f = armed_flow()
    f.step(m(112), present(), False, 80.0, [W])
    acts = f.step(m(121), lost(m(121)), False, 80.0, [W])
    assert not of(acts, Ask) and f.state is State.STANDBY and f.note is not None


def test_ac_reading_lagging_after_ac_on_is_not_a_manual_off():
    f = Flow(FlowSettings())
    f.step(m(110), present(), False, 80.0, [W])
    # the battery's cloud entity has not caught up yet
    assert f.step(m(110.25), present(), False, 80.0, [W]) == []
    assert f.state is State.ARMED


def test_planned_start_passed_waits_for_cut():
    f = armed_flow()
    f.step(m(120), present(), True, 80.0, [W])
    assert f.state is State.WAITING_FOR_CUT


def test_no_cut_after_30_min_asks_off():
    f = armed_flow()
    f.step(m(120), present(), True, 80.0, [W])
    assert f.step(m(149), present(), True, 80.0, [W]) == []
    acts = f.step(m(150), present(), True, 80.0, [W])
    q = f.question
    assert acts == [Ask(q)]
    assert f.state is State.ASKING_OFF
    assert q.kind == "off" and q.default == "off"
    assert q.asked_at == m(150) and q.deadline == m(160)
    assert q.id == f"off-{int(m(150).timestamp())}"


def test_off_answer_turns_ac_off_and_window_done():
    f = armed_flow()
    f.step(m(120), present(), True, 80.0, [W])
    f.step(m(150), present(), True, 80.0, [W])
    qid = f.question.id
    acts = f.step(m(160), present(), True, 80.0, [W])  # deadline: default off
    assert acts == [CloseQuestion(qid, "off", None), AcOff("no_cut")]
    assert f.state is State.STANDBY
    assert f.step(m(170), present(), False, 80.0, [W]) == []


def test_off_question_closed_when_grid_goes():
    f = armed_flow()
    f.step(m(120), present(), True, 80.0, [W])
    f.step(m(150), present(), True, 80.0, [W])
    qid = f.question.id
    acts = f.step(m(152), lost(m(151.5)), True, 80.0, [W])
    assert acts[0] == CloseQuestion(qid, "cancelled", None)
    assert of(acts, FireEvent)[0].data["planned"] is True
    assert len(of(acts, Ask)) == 1 and of(acts, Ask)[0].question.kind == "keep"
    assert f.state is State.ASKING_KEEP


def test_keep_on_no_cut_holds_until_window_end():
    f = armed_flow()
    f.step(m(120), present(), True, 80.0, [W])
    f.step(m(150), present(), True, 80.0, [W])
    acts = f.answer(m(151), f.question.id, "keep", "Alex")
    assert acts == [CloseQuestion(f"off-{int(m(150).timestamp())}", "keep", "Alex")]
    for t in (152, 200, 239):
        assert f.step(m(t), present(), True, 80.0, [W]) == []
        assert f.state is State.WAITING_FOR_CUT
    assert f.step(m(240), present(), True, 80.0, [W]) == []  # AC left as is
    assert f.state is State.STANDBY
    assert f.step(m(241), present(), True, 80.0, [W]) == []


# --- grid lost ----------------------------------------------------------------


def test_grid_lost_fires_outage_started():
    f = armed_flow()
    acts = f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    ev = of(acts, FireEvent)
    assert ev == [
        FireEvent(EVENT_OUTAGE_STARTED, {"started": m(120.5).isoformat(), "planned": True})
    ]
    assert f.note.started == m(120.5) and f.note.level_at_start == 80.0


def test_grid_lost_with_ac_on_asks_keep():
    f = armed_flow()
    acts = f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    q = f.question
    assert isinstance(acts[0], WriteNote)
    assert acts[-1] == Ask(q)
    assert f.state is State.ASKING_KEEP
    assert q.kind == "keep" and q.default == "off"
    assert q.deadline == m(126)


def test_manual_ac_on_then_grid_lost_asks_keep_unplanned():
    f = Flow(FlowSettings())
    f.step(T0, present(), True, 80.0, [])
    acts = f.step(m(5), lost(m(4.5)), True, 80.0, [])
    assert of(acts, FireEvent)[0].data["planned"] is False
    assert of(acts, Ask)
    assert f.state is State.ASKING_KEEP


def test_planned_when_cut_comes_within_30_min_of_window():
    f = Flow(FlowSettings())
    f.step(T0, present(), False, 80.0, [W])
    acts = f.step(m(95), lost(m(94)), False, 80.0, [W])  # 26 min early
    assert of(acts, FireEvent)[0].data["planned"] is True


def test_grid_lost_with_ac_off_opens_note_without_question():
    f = Flow(FlowSettings())
    f.step(T0, present(), False, 80.0, [])
    acts = f.step(m(5), lost(m(4.5)), False, 80.0, [])
    assert of(acts, FireEvent) and of(acts, WriteNote) and not of(acts, Ask)
    assert f.state is State.STANDBY and f.note is not None
    assert f.step(m(6), lost(m(4.5)), False, 80.0, []) == []


def test_keep_answer_goes_on_battery():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    qid = f.question.id
    acts = f.answer(m(122), qid, "keep", "Alex")
    assert acts[0] == CloseQuestion(qid, "keep", "Alex")
    assert of(acts, WriteNote)[0].note.decision == "keep"
    assert not of(acts, AcOff)
    assert f.state is State.ON_BATTERY and f.question is None
    assert f.step(m(130), lost(m(120.5)), True, 70.0, [W]) == []


def test_no_answer_turns_ac_off_after_writing_note():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    qid = f.question.id
    assert f.step(m(125.9), lost(m(120.5)), True, 80.0, [W]) == []
    acts = f.step(m(126), lost(m(120.5)), True, 80.0, [W])
    assert acts[0] == CloseQuestion(qid, "off", None)
    i_note = next(i for i, a in enumerate(acts) if isinstance(a, WriteNote))
    i_off = next(i for i, a in enumerate(acts) if isinstance(a, AcOff))
    assert i_note < i_off
    note = acts[i_note].note
    assert note.ac_off_by_module is True and note.decision == "off"
    assert acts[i_off] == AcOff("outage")
    assert f.state is State.STANDBY


def test_keep_default_keep_setting():
    f = armed_flow(FlowSettings(keep_default="keep"))
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    assert f.question.default == "keep"
    acts = f.step(m(126), lost(m(120.5)), True, 80.0, [W])
    assert not of(acts, AcOff)
    assert f.state is State.ON_BATTERY


def test_off_decision_is_not_asked_again_when_ac_reading_lags():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.answer(m(122), f.question.id, "off", "Alex")
    assert f.step(m(122.25), lost(m(120.5)), True, 80.0, [W]) == []
    assert f.state is State.STANDBY


def test_grid_back_while_asking_keep_cancels_question():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    qid = f.question.id
    acts = f.step(m(123), present(m(123)), True, 80.0, [W])
    assert acts == [CloseQuestion(qid, "cancelled", None)]
    assert f.state is State.RESTORING and f.question is None


def test_grid_unknown_holds_but_deadline_applies():
    f = armed_flow()
    assert f.step(m(130), UNKNOWN, True, 80.0, [W]) == []  # would be waiting_for_cut
    assert f.state is State.ARMED
    f.step(m(131), lost(m(130.5)), True, 80.0, [W])
    qid = f.question.id
    acts = f.step(m(136), UNKNOWN, True, 80.0, [W])
    assert acts[0] == CloseQuestion(qid, "off", None)
    assert of(acts, AcOff)


def test_ac_unknown_never_commands():
    f = Flow(FlowSettings())
    assert f.step(m(115), present(), None, 80.0, [W]) == []
    assert f.state is State.STANDBY
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    # default "off" while the battery entity is unknown: decided, not sent
    acts = f.step(m(126), lost(m(120.5)), None, 80.0, [W])
    assert of(acts, CloseQuestion) and not of(acts, AcOff)
    assert f.note.decision == "off"
    # sent once the entity is back
    acts = f.step(m(127), lost(m(120.5)), True, 80.0, [W])
    assert of(acts, AcOff) == [AcOff("outage")]
    assert isinstance(acts[0], WriteNote) and acts[0].note.ac_off_by_module


# --- restore ------------------------------------------------------------------


def test_restore_waits_steady_then_records_and_fires():
    f = on_battery_flow()
    assert f.step(m(60), present(m(60)), True, 60.0, []) == []
    assert f.state is State.RESTORING
    assert f.step(m(64.9), present(m(60)), True, 58.0, []) == []
    acts = f.step(m(65), present(m(60)), True, 57.0, [])
    rec = of(acts, RecordOutage)[0]
    assert rec.started == m(1) and rec.ended == m(60)
    assert rec.ac_kept_on is True and rec.answered_by == "Alex"
    assert rec.approximate is False and rec.planned is False
    assert rec.level_at_start == 80.0 and rec.level_at_end == 57.0
    assert of(acts, FireEvent) == [
        FireEvent(
            EVENT_RESTORED,
            {
                "started": m(1).isoformat(),
                "ended": m(60).isoformat(),
                "minutes_out": 59,
                "planned": False,
                "ac_kept_on": True,
                "answered_by": "Alex",
                "battery_used": 23.0,
                "approximate": False,
            },
        )
    ]
    assert acts[-1] == WriteNote(None)
    assert not of(acts, AcOff)  # AC left on
    assert f.state is State.STANDBY and f.note is None


def test_restore_battery_used_unknown_is_none():
    f = on_battery_flow()
    f.step(m(60), present(m(60)), True, None, [])
    acts = f.step(m(65), present(m(60)), True, None, [])
    assert of(acts, FireEvent)[0].data["battery_used"] is None


def test_reboot_during_restore_restarts_wait():
    f = on_battery_flow()
    f.step(m(60), present(m(60)), True, 60.0, [])
    assert f.step(m(63), present(m(60), rebooted=True), True, 60.0, []) == []
    assert f.step(m(66), present(m(60)), True, 60.0, []) == []
    assert f.state is State.RESTORING
    assert of(f.step(m(68), present(m(60)), True, 60.0, []), RecordOutage)


def test_grid_lost_again_while_restoring_keeps_same_outage():
    f = on_battery_flow()
    f.step(m(60), present(m(60)), True, 60.0, [])
    assert f.step(m(62), lost(m(61.5)), True, 60.0, []) == []
    assert f.state is State.ON_BATTERY


def test_next_window_within_lead_rearms_after_restore():
    near = Window(m(70), m(150), frozenset({"1.1"}))
    f = Flow(FlowSettings())
    f.step(T0, present(), False, 80.0, [near])
    f.step(m(1), lost(m(1)), False, 80.0, [near])  # AC off: HA alive anyway
    f.step(m(55), present(m(55)), False, 80.0, [near])
    acts = f.step(m(60), present(m(55)), False, 80.0, [near])
    assert of(acts, RecordOutage)
    assert acts[-1] == AcOn("planned")
    assert f.state is State.ARMED


def test_outage_window_is_not_rearmed_after_restore():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.answer(m(122), f.question.id, "keep", None)
    f.step(m(180), present(m(180)), True, 60.0, [W])
    acts = f.step(m(185), present(m(180)), False, 60.0, [W])
    assert of(acts, RecordOutage) and not of(acts, AcOn)
    assert f.state is State.STANDBY
    assert f.step(m(190), present(m(180)), False, 60.0, [W]) == []


def test_ac_off_after_restore_setting():
    f = armed_flow(FlowSettings())
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.answer(m(122), f.question.id, "keep", None)
    f.step(m(180), present(m(180)), True, 60.0, [W, W2])
    acts = f.step(m(185), present(m(180)), True, 60.0, [W, W2])
    assert acts[-2:] == [WriteNote(None), AcOff("after_restore")]


def test_ac_off_after_restore_not_when_owner_turned_ac_on():
    f = on_battery_flow()
    f.step(m(60), present(m(60)), True, 60.0, [])
    assert not of(f.step(m(65), present(m(60)), True, 60.0, []), AcOff)


# --- restart ------------------------------------------------------------------


def test_boot_with_open_note_records_approximate_outage():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.step(m(126), lost(m(120.5)), True, 80.0, [W])  # default off; HA dies
    g = Flow(FlowSettings(), f.snapshot())
    acts = g.boot(m(300), present(m(299)), False, 40.0)
    rec = of(acts, RecordOutage)[0]
    assert rec.approximate is True and rec.started == m(120.5) and rec.ended == m(300)
    assert rec.ac_kept_on is False and rec.planned is True
    ev = of(acts, FireEvent)[0]
    assert ev.event_type == EVENT_RESTORED and ev.data["approximate"] is True
    assert ev.data["battery_used"] == 40.0
    assert acts[-1] == WriteNote(None)
    assert g.state is State.STANDBY and g.note is None


def kept_on_battery_then_restart():
    """15 Dec: AC on for the window, kept at the cut; the grid's return blinks the reserve line, HA restarts."""
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W, W2])
    f.answer(m(122), f.question.id, "keep", "Phone")
    return Flow(FlowSettings(), f.snapshot())


def test_boot_with_ac_on_after_the_power_came_back_waits_steady_then_turns_ac_off():
    g = kept_on_battery_then_restart()
    acts = g.boot(m(300), present(m(299)), True, 40.0, [W, W2])
    assert not of(acts, RecordOutage) and not of(acts, AcOff)
    assert g.state is State.RESTORING
    assert not of(g.step(m(302), present(m(299)), True, 40.0, [W, W2]), AcOff)
    acts = g.step(m(305), present(m(299)), True, 40.0, [W, W2])
    [rec] = of(acts, RecordOutage)
    assert rec.approximate is True and rec.ended == m(300) and rec.ac_kept_on is True
    assert of(acts, AcOff) == [AcOff("after_restore")]
    assert g.state is State.STANDBY and g.note is None


def test_boot_with_ac_on_keeps_ac_when_a_planned_cut_is_near():
    near = Window(m(330), m(400), frozenset({"1.1"}))
    g = kept_on_battery_then_restart()
    g.boot(m(300), present(m(299)), True, 40.0, [W, near])
    acts = g.step(m(305), present(m(299)), True, 40.0, [W, near])
    assert of(acts, RecordOutage) and not of(acts, AcOff)


def test_boot_with_ac_on_then_the_grid_goes_again_is_back_on_battery():
    g = kept_on_battery_then_restart()
    g.boot(m(300), present(m(299)), True, 40.0, [W, W2])
    acts = g.step(m(302), lost(m(301.5)), True, 40.0, [W, W2])
    assert not of(acts, RecordOutage) and not of(acts, AcOff)
    assert g.state is State.ON_BATTERY and g.note is not None


def test_restart_during_the_steady_wait_resumes_it():
    g = kept_on_battery_then_restart()
    g.boot(m(300), present(m(299)), True, 40.0, [W, W2])
    h = Flow(FlowSettings(), g.snapshot())
    assert not of(h.boot(m(303), present(m(302)), True, 40.0, [W, W2]), AcOff)
    acts = h.step(m(308), present(m(302)), True, 40.0, [W, W2])
    [rec] = of(acts, RecordOutage)
    assert rec.approximate is True and rec.ended == m(300)
    assert of(acts, AcOff) == [AcOff("after_restore")]


def test_boot_with_grid_unknown_then_present_with_ac_on_waits_steady_too():
    g = kept_on_battery_then_restart()
    g.boot(m(300), UNKNOWN, True, 40.0, [W, W2])
    assert not of(g.step(m(300.25), present(m(299)), True, 40.0, [W, W2]), RecordOutage)
    assert g.state is State.RESTORING
    acts = g.step(m(305.25), present(m(299)), True, 40.0, [W, W2])
    [rec] = of(acts, RecordOutage)
    assert rec.approximate is True and rec.ended == m(300.25)
    assert of(acts, AcOff) == [AcOff("after_restore")]


def test_boot_on_battery_with_ac_on_accepts_option_a():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.step(m(126), lost(m(120.5)), True, 80.0, [W])  # off; HA dies
    g = Flow(FlowSettings(), f.snapshot())
    # someone turned AC on at the battery; HA starts
    acts = g.boot(m(140), lost(m(138)), True, 78.0)
    assert not of(acts, Ask) and not of(acts, AcOff)
    assert of(acts, Notice) == [Notice("running_on_battery", {"level": 78.0})]
    assert g.state is State.ON_BATTERY and g.note.decision == "keep"
    assert g.step(m(141), lost(m(138)), True, 78.0, [W]) == []


def test_boot_on_battery_without_note_opens_one():
    g = Flow(FlowSettings())
    acts = g.boot(m(10), lost(m(8)), True, 78.0, [])
    assert of(acts, Notice)
    assert of(acts, FireEvent)[0].event_type == EVENT_OUTAGE_STARTED
    assert g.state is State.ON_BATTERY and g.note.decision == "keep"


def test_question_deadline_passed_during_restart():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    qid = f.question.id
    g = Flow(FlowSettings(), f.snapshot())
    acts = g.boot(m(130), lost(m(120.5)), True, 78.0)
    assert acts[0] == CloseQuestion(qid, "off", None)
    assert of(acts, AcOff) == [AcOff("outage")]
    assert g.state is State.STANDBY


def test_question_resumes_after_restart():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    q = f.question
    g = Flow(FlowSettings(), f.snapshot())
    assert g.boot(m(123), lost(m(120.5)), True, 79.0) == []
    assert g.question == q and g.state is State.ASKING_KEEP
    assert g.step(m(124), lost(m(120.5)), True, 79.0, [W]) == []  # not asked again
    assert of(g.step(m(126), lost(m(120.5)), True, 79.0, [W]), AcOff)


def test_answer_for_closed_question_ignored():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    qid = f.question.id
    f.answer(m(122), qid, "keep", "Alex")
    assert f.answer(m(123), qid, "off", "Alex") == []
    assert f.answer(m(123), "keep-1", "off", "Alex") == []
    assert f.state is State.ON_BATTERY


def test_snapshot_round_trip():
    import json

    f = armed_flow()
    f.step(m(120), present(), True, 80.0, [W])
    f.step(m(150), present(), True, 80.0, [W])
    f.answer(m(151), f.question.id, "keep", "Alex")  # keep until window end
    f.step(m(152), lost(m(151.5)), True, 80.0, [W])  # keep question, note open
    snap = json.loads(json.dumps(f.snapshot()))
    g = Flow(FlowSettings(), snap)
    assert g.snapshot() == f.snapshot()
    assert g.state is f.state and g.question == f.question and g.note == f.note
    assert g.since == f.since
    # resumes the same way
    assert g.step(m(157), lost(m(151.5)), True, 80.0, [W]) == f.step(
        m(157), lost(m(151.5)), True, 80.0, [W]
    )


def test_snapshot_round_trip_restoring_and_done_windows():
    f = armed_flow()
    f.step(m(112), present(), False, 80.0, [W])  # manual off: W done
    f.step(m(113), present(), True, 80.0, [W])  # owner turns AC on again
    f.step(m(114), lost(m(113.5)), True, 80.0, [W])  # asks keep
    f.step(m(115), present(m(115)), True, 80.0, [W])  # cancelled, restoring
    assert f.state is State.RESTORING
    g = Flow(FlowSettings(), f.snapshot())
    assert g.step(m(119), present(m(115)), False, 70.0, [W]) == []
    acts = g.step(m(120), present(m(115)), False, 70.0, [W])
    assert of(acts, RecordOutage)[0].ended == m(115)
    assert not of(acts, AcOn)  # W stays done across the restart


def test_grid_lost_while_ac_unknown_holds_then_asks():
    f = armed_flow()
    acts = f.step(m(121), lost(m(120.5)), None, 80.0, [W])
    assert of(acts, FireEvent) and not of(acts, Ask)
    assert f.state is State.ARMED
    acts = f.step(m(122), lost(m(120.5)), True, 80.0, [W])
    assert not of(acts, FireEvent) and of(acts, Ask)
    assert f.state is State.ASKING_KEEP


# --- fix round 1 ----------------------------------------------------------------


def asking_off_flow():
    f = armed_flow()
    f.step(m(120), present(), True, 80.0, [W])
    f.step(m(150), present(), True, 80.0, [W])
    assert f.state is State.ASKING_OFF
    return f


def test_boot_off_question_with_grid_lost_cancels_and_opens_note():
    f = asking_off_flow()
    qid = f.question.id
    g = Flow(FlowSettings(), f.snapshot())
    # HA was down past the deadline; the cut came meanwhile; AC is on
    acts = g.boot(m(170), lost(m(165)), True, 70.0, [W])
    assert acts[0] == CloseQuestion(qid, "cancelled", None)
    assert not of(acts, AcOff) and not of(acts, Ask)
    assert of(acts, FireEvent) == [
        FireEvent(EVENT_OUTAGE_STARTED, {"started": m(165).isoformat(), "planned": True})
    ]
    assert of(acts, WriteNote)[-1].note.decision == "keep"
    assert of(acts, Notice)
    assert g.state is State.ON_BATTERY and g.question is None
    assert g.step(m(171), lost(m(165)), True, 70.0, [W]) == []


def test_boot_off_question_with_grid_lost_and_ac_off_left_to_step():
    f = asking_off_flow()
    g = Flow(FlowSettings(), f.snapshot())
    acts = g.boot(m(170), lost(m(165)), False, 70.0, [W])
    assert of(acts, CloseQuestion)[0].result == "cancelled" and not of(acts, AcOff)
    acts = g.step(m(170.25), lost(m(165)), False, 70.0, [W])
    assert of(acts, FireEvent) and g.state is State.STANDBY and g.note is not None


def test_pending_off_dropped_when_outage_closes():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.step(m(122), lost(m(120.5)), None, 80.0, [W])
    f.answer(m(123), f.question.id, "off", "Alex")  # AC unknown: pending
    f.step(m(130), present(m(130)), None, 80.0, [W])
    acts = f.step(m(135), present(m(130)), None, 80.0, [W])
    assert of(acts, RecordOutage)
    acts = f.step(m(136), present(m(130)), True, 80.0, [W])
    assert not of(acts, AcOff)
    assert f.snapshot()["pending_off"] is None


def test_pending_no_cut_off_dropped_on_new_arm():
    near = Window(m(200), m(260), frozenset({"1.1"}))
    f = asking_off_flow()
    f.step(m(151), present(), None, 80.0, [W, near])
    f.answer(m(152), f.question.id, "off", "Alex")  # AC unknown: pending
    assert f.state is State.STANDBY
    # AC reads on again only after the next window armed (owner left it on)
    acts = f.step(m(195), present(), True, 80.0, [W, near])
    assert not of(acts, AcOff)
    assert f.state is State.ARMED


def test_pending_no_cut_off_dropped_when_window_ends():
    f = asking_off_flow()
    f.step(m(151), present(), None, 80.0, [W])
    f.answer(m(152), f.question.id, "off", "Alex")
    assert not of(f.step(m(241), present(), True, 80.0, [W]), AcOff)


def test_pending_no_cut_off_sent_within_window():
    f = asking_off_flow()
    f.step(m(151), present(), None, 80.0, [W])
    f.answer(m(152), f.question.id, "off", "Alex")
    assert of(f.step(m(153), present(), True, 80.0, [W]), AcOff) == [AcOff("no_cut")]


def test_unknown_gap_restarts_steady_wait():
    f = on_battery_flow()
    f.step(m(60), present(m(60)), True, 60.0, [])
    f.step(m(62), UNKNOWN, True, 60.0, [])
    assert f.step(m(63), present(m(63)), True, 60.0, []) == []
    assert f.step(m(66), present(m(63)), True, 60.0, []) == []
    acts = f.step(m(68), present(m(63)), True, 60.0, [])
    assert of(acts, RecordOutage)[0].ended == m(60)


def test_reboot_blip_does_not_move_outage_end():
    f = on_battery_flow()
    f.step(m(60), present(m(60)), True, 60.0, [])
    f.step(m(63), present(m(60), rebooted=True), True, 60.0, [])
    g = Flow(FlowSettings(), f.snapshot())  # survives a restart too
    assert g.step(m(67), present(m(60)), True, 60.0, []) == []
    rec = of(g.step(m(68), present(m(60)), True, 60.0, []), RecordOutage)[0]
    assert rec.ended == m(60)


def test_boot_on_battery_after_keep_no_repeat_notice():
    f = on_battery_flow()
    g = Flow(FlowSettings(), f.snapshot())
    assert g.boot(m(30), lost(m(1)), True, 70.0) == []
    assert g.state is State.ON_BATTERY


# --- a failed AC off is retried -------------------------------------------------


def failed_off_flow():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    acts = f.step(m(126), lost(m(120.5)), True, 80.0, [W])
    assert of(acts, AcOff)
    acts = f.ac_off_failed(m(126), "outage")
    assert [a.note.ac_off_by_module for a in of(acts, WriteNote)] == [False]
    assert f.note.decision == "off"
    return f


def test_failed_off_retried_every_2_min_while_grid_lost():
    f = failed_off_flow()
    assert f.retrying
    assert not of(f.step(m(127), lost(m(120.5)), True, 80.0, [W]), AcOff)
    acts = f.step(m(128), lost(m(120.5)), True, 80.0, [W])
    i_note = next(i for i, a in enumerate(acts) if isinstance(a, WriteNote))
    assert acts[i_note].note.ac_off_by_module is True
    assert acts[i_note + 1] == AcOff("outage")
    assert not f.retrying


def test_failed_off_retry_now_skips_the_wait():
    f = failed_off_flow()
    f.retry_now()
    assert of(f.step(m(126.5), lost(m(120.5)), True, 80.0, [W]), AcOff) == [AcOff("outage")]


def test_failed_off_held_while_ac_unknown():
    f = failed_off_flow()
    assert not of(f.step(m(129), lost(m(120.5)), None, 80.0, [W]), AcOff)
    assert of(f.step(m(129.5), lost(m(120.5)), True, 80.0, [W]), AcOff)


def test_failed_off_abandoned_when_owner_switches_ac():
    f = failed_off_flow()
    f.step(m(126.5), lost(m(120.5)), False, 80.0, [W])  # off by hand (or late)
    assert not f.retrying
    assert not of(f.step(m(130), lost(m(120.5)), True, 80.0, [W]), AcOff)  # then on: never fought


def test_failed_off_not_retried_once_grid_back_and_kept_on_recorded():
    f = failed_off_flow()
    f.settings.back_default = "keep"
    assert not of(f.step(m(130), present(m(130)), True, 80.0, [W]), AcOff)
    acts = f.step(m(136), present(m(130)), True, 70.0, [W])
    assert not of(acts, AcOff)
    rec = of(acts, RecordOutage)[0]
    assert rec.ac_kept_on is True
    assert not f.retrying


def test_failed_off_gives_way_to_the_after_outage_off_by_default():
    # 0.4.10: on by default. The outage's off stops retrying; once the grid is steady AC goes off.
    f = failed_off_flow()
    assert not of(f.step(m(130), present(m(130)), True, 80.0, [W]), AcOff)
    acts = f.step(m(136), present(m(130)), True, 70.0, [W])
    assert of(acts, AcOff) == [AcOff("after_restore")]
    assert of(acts, RecordOutage)[0].ac_kept_on is True


def test_failed_off_survives_snapshot():
    f = failed_off_flow()
    g = Flow(FlowSettings(), f.snapshot())
    assert g.retrying
    assert not of(g.step(m(127), lost(m(120.5)), True, 80.0, [W]), AcOff)
    assert of(g.step(m(128), lost(m(120.5)), True, 80.0, [W]), AcOff)


def test_failed_no_cut_off_expires_with_the_window():
    f = armed_flow()
    f.step(m(150), present(), True, 80.0, [W])
    f.answer(m(151), f.question.id, "off", "Alex")
    f.ac_off_failed(m(151), "no_cut")
    assert of(f.step(m(153), present(), True, 80.0, [W]), AcOff) == [AcOff("no_cut")]
    f.ac_off_failed(m(153), "no_cut")
    assert not of(f.step(m(241), present(), True, 80.0, [W]), AcOff)
    assert not f.retrying


# --- a retry never fights a keep --------------------------------------------------


def test_boot_during_retry_with_ac_on_clears_retry_no_ac_off():
    f = failed_off_flow()  # HA died before a pass saw the owner's off → on
    g = Flow(FlowSettings(), f.snapshot())
    acts = g.boot(m(140), lost(m(120.5)), True, 70.0, [W])
    assert g.note.decision == "keep" and not g.retrying
    assert of(acts, Notice)
    for k in range(0, 20, 2):
        assert not of(g.step(m(141 + k), lost(m(120.5)), True, 70.0, [W]), AcOff)


def test_boot_during_retry_with_ac_unknown_still_keeps():
    # HA runs on the battery's AC: if it is up while the grid is lost, AC is on
    g = Flow(FlowSettings(), failed_off_flow().snapshot())
    g.boot(m(140), lost(m(120.5)), None, 70.0, [W])
    assert not g.retrying
    assert not of(g.step(m(145), lost(m(120.5)), True, 70.0, [W]), AcOff)


def test_keep_answer_during_retry_stops_it():
    f = failed_off_flow()
    qid = f.off_question_id
    assert qid is not None
    assert f.answer(m(126.5), "someone-else", "keep", "Alex") == []
    acts = f.answer(m(126.5), qid, "keep", "Alex")
    assert acts[0] == CloseQuestion(qid, "keep", "Alex")
    assert of(acts, WriteNote)[0].note.decision == "keep"
    assert f.state is State.ON_BATTERY and not f.retrying
    assert not of(f.step(m(130), lost(m(120.5)), True, 80.0, [W]), AcOff)


def test_closed_question_still_ignored_without_retry():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    qid = f.question.id
    f.step(m(126), lost(m(120.5)), True, 80.0, [W])  # off went out fine
    assert f.answer(m(127), qid, "keep", "Alex") == []


def test_retry_question_survives_snapshot():
    f = failed_off_flow()
    g = Flow(FlowSettings(), f.snapshot())
    assert g.off_question_id == f.off_question_id
    assert g.off_answered_by is None


def test_boot_during_retry_with_grid_unknown_keeps_then_never_turns_off():
    g = Flow(FlowSettings(), failed_off_flow().snapshot())
    acts = g.boot(m(140), UNKNOWN, True, 70.0, [W])  # grid device not loaded yet
    assert g.note.decision == "keep" and not g.retrying
    assert g.state is State.ON_BATTERY and of(acts, Notice)
    for k in range(0, 10, 2):  # the grid device loads and reads lost
        assert not of(g.step(m(141 + k), lost(m(120.5)), True, 70.0, [W]), AcOff)


def test_boot_with_held_outage_off_keeps():
    # an off held while AC read unknown: HA up during the outage means AC is on
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.step(m(125), lost(m(120.5)), None, 80.0, [W])
    f.step(m(126), lost(m(120.5)), None, 80.0, [W])  # default off, held
    g = Flow(FlowSettings(), f.snapshot())
    g.boot(m(140), lost(m(120.5)), None, 70.0, [W])
    assert g.note.decision == "keep"
    assert not of(g.step(m(141), lost(m(120.5)), True, 70.0, [W]), AcOff)


def test_record_keeps_the_planned_window_it_was_resolved_to_at_the_start():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.answer(m(122), f.question.id, "keep", "Alex")
    acts = f.step(m(300), present(m(250)), True, 50.0, [])  # the window is long gone from the schedule
    rec = of(acts, RecordOutage)[0]
    assert rec.planned and rec.planned_start == W.start
    assert f.armed_window is None


def test_unplanned_record_has_no_planned_start():
    f = on_battery_flow()
    f.step(m(60), present(m(60)), True, 60.0, [])
    rec = of(f.step(m(65), present(m(60)), True, 57.0, []), RecordOutage)[0]
    assert rec.planned_start is None


# --- asking switched off (Settings › When the power goes) --------------------------------------------


def test_ask_keep_off_applies_the_default_at_once_note_before_ac_off():
    from custom_components.backup_power.flow import NotAsked

    f = armed_flow(FlowSettings(ask_keep=False))
    acts = f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    assert not of(acts, Ask) and f.question is None
    assert NotAsked("off") in acts
    writes = [i for i, a in enumerate(acts) if isinstance(a, WriteNote)]
    off = acts.index(AcOff("outage"))
    assert writes and writes[-1] < off  # the note is written before HA loses its power
    assert acts[writes[-1]].note.decision == "off" and acts[writes[-1]].note.ac_off_by_module is True
    assert f.state is State.STANDBY
    assert f.step(m(121.25), lost(m(120.5)), True, 80.0, [W]) == []  # not asked later either


def test_ask_keep_off_with_default_keep_stays_on_battery():
    from custom_components.backup_power.flow import NotAsked

    f = armed_flow(FlowSettings(ask_keep=False, keep_default="keep"))
    acts = f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    assert NotAsked("keep") in acts and not of(acts, AcOff) and not of(acts, Ask)
    assert f.state is State.ON_BATTERY and f.note.decision == "keep"


def test_unasked_off_is_marked_on_the_note_and_the_record():
    f = armed_flow(FlowSettings(ask_keep=False))
    acts = f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    assert of(acts, WriteNote)[-1].note.not_asked is True
    f.step(m(121.25), lost(m(120.5)), False, 80.0, [W])
    acts = f.step(m(140), present(m(139)), False, 70.0, [W])
    acts += f.step(m(145), present(m(139)), False, 70.0, [W])
    [rec] = of(acts, RecordOutage)
    assert rec.not_asked is True and rec.answered_by is None


def test_keep_without_a_question_stops_an_unasked_off_retry():
    f = armed_flow(FlowSettings(ask_keep=False))
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.ac_off_failed(m(121.5), "outage")
    assert f.retrying and f.off_question_id is None
    assert f.answer(m(122), None, "off", "Alex") == []  # only keep stops it
    acts = f.answer(m(122), None, "keep", "Alex")
    assert of(acts, WriteNote)[0].note.decision == "keep" and not of(acts, CloseQuestion)
    assert f.state is State.ON_BATTERY and not f.retrying
    assert not of(f.step(m(130), lost(m(120.5)), True, 80.0, [W]), AcOff)


def test_keep_without_a_question_is_refused_with_no_retry():
    f = armed_flow()
    assert f.answer(m(115), None, "keep", "Alex") == []


# --- whole-branch review fixes ------------------------------------------------------


def test_not_asked_survives_a_restart():
    f = armed_flow(FlowSettings(ask_keep=False))
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    assert f.note.not_asked is True
    g = Flow(FlowSettings(ask_keep=False), f.snapshot())
    assert g.note.not_asked is True
    acts = g.boot(m(200), present(m(190)), False, 70.0, [W])
    [rec] = of(acts, RecordOutage)
    assert rec.not_asked is True and rec.answered_by is None


def grace_flow():
    """The keep question is open; HA restarts and has not booted the flow yet."""
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    qid = f.question.id
    return Flow(FlowSettings(), f.snapshot()), qid


def test_off_answered_during_the_startup_grace_turns_ac_off_at_once():
    g, qid = grace_flow()
    acts = g.answer(m(122), qid, "off", "Phone", ac_on=True, grid=lost(m(120.5)))
    assert acts[0] == CloseQuestion(qid, "off", "Phone")
    assert of(acts, AcOff) == [AcOff("outage")]
    assert of(acts, WriteNote)[-1].note.ac_off_by_module is True


def test_off_answered_during_the_grace_with_ac_unknown_is_not_turned_into_keep_at_boot():
    g, qid = grace_flow()
    g.answer(m(122), qid, "off", "Phone")  # AC not read yet: held
    acts = g.boot(m(124), lost(m(120.5)), True, 79.0, [W])
    assert not of(acts, Notice) and g.note.decision == "off"
    assert of(g.step(m(124.25), lost(m(120.5)), True, 79.0, [W]), AcOff) == [AcOff("outage")]


def test_off_failed_during_the_grace_is_still_retried_after_boot():
    g, qid = grace_flow()
    g.answer(m(122), qid, "off", "Phone", ac_on=True)
    g.ac_off_failed(m(122), "outage")
    acts = g.boot(m(124), lost(m(120.5)), True, 79.0, [W])
    assert not of(acts, Notice) and g.note.decision == "off" and g.retrying
    assert of(g.step(m(124.25), lost(m(120.5)), True, 79.0, [W]), AcOff) == [AcOff("outage")]


def test_off_answer_during_grace_with_grid_back_never_turns_ac_off():
    g, qid = grace_flow()
    acts = g.answer(m(122), qid, "off", "Phone", ac_on=True, grid=present(m(121.5)))
    assert acts[0] == CloseQuestion(qid, "off", "Phone") and not of(acts, AcOff)
    assert g.note.decision == "off"
    assert not of(g.boot(m(124), present(m(121.5)), True, 79.0, [W]), AcOff)
    assert not of(g.step(m(125), present(m(121.5)), True, 79.0, [W]), AcOff)


def test_off_answer_with_the_grid_unknown_is_held_not_sent():
    g, qid = grace_flow()  # nothing read yet in this run
    acts = g.answer(m(122), qid, "off", "Phone", ac_on=True)
    assert not of(acts, AcOff) and g.note.decision == "off"
    assert not of(g.boot(m(124), UNKNOWN, True, 79.0, [W]), AcOff)
    assert of(g.step(m(124.25), lost(m(120.5)), True, 79.0, [W]), AcOff) == [AcOff("outage")]


def test_off_held_before_the_restart_still_keeps_at_boot():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.answer(m(122), f.question.id, "off", "Phone", ac_on=None)  # held, then HA restarts
    g = Flow(FlowSettings(), f.snapshot())
    g.boot(m(140), lost(m(120.5)), True, 70.0, [W])
    assert g.note.decision == "keep"


def failed_on_flow():
    f = Flow(FlowSettings())
    assert of(f.step(m(110), present(), False, 80.0, [W]), AcOn)
    assert f.ac_on_failed(m(110)) == []
    return f


def test_failed_planned_on_retried_every_2_min():
    f = failed_on_flow()
    assert f.step(m(111), present(), False, 80.0, [W]) == []
    assert f.step(m(112), present(), False, 80.0, [W]) == [AcOn("planned")]
    f.ac_on_failed(m(112))
    assert f.step(m(113), present(), False, 80.0, [W]) == []
    f.retry_now()  # the battery is back from unavailable
    assert f.step(m(113.25), present(), False, 80.0, [W]) == [AcOn("planned")]
    assert f.state is State.ARMED


def test_failed_planned_on_retried_while_waiting_for_cut_until_the_window_ends():
    f = failed_on_flow()
    f.step(m(125), present(), False, 80.0, [W])  # retried; fails again
    f.ac_on_failed(m(125))
    assert f.state is State.WAITING_FOR_CUT
    assert f.step(m(127), present(), False, 80.0, [W]) == [AcOn("planned")]
    f.ac_on_failed(m(239))
    assert not of(f.step(m(241), present(), False, 80.0, [W]), AcOn)
    assert not of(f.step(m(250), present(), False, 80.0, [W]), AcOn)


def test_failed_planned_on_no_off_question_while_ac_is_off():
    f = failed_on_flow()
    for t in range(112, 170, 2):
        acts = f.step(m(t), present(), False, 80.0, [W])
        assert not of(acts, Ask)
        if of(acts, AcOn):
            f.ac_on_failed(m(t))


def test_planned_on_that_finally_works_then_owner_switches_off_is_respected():
    f = failed_on_flow()
    f.step(m(112), present(), False, 80.0, [W])  # this one works
    f.step(m(112.25), present(), True, 80.0, [W])
    assert f.step(m(113), present(), False, 80.0, [W]) == []  # off by hand
    assert f.state is State.ARMED  # still waited for, never switched back on
    for t in (115, 117, 130):
        assert not of(f.step(m(t), present(), False, 80.0, [W]), AcOn)


def test_failed_planned_on_survives_a_restart():
    f = failed_on_flow()
    g = Flow(FlowSettings(), f.snapshot())
    assert g.step(m(111), present(), False, 80.0, [W]) == []
    assert g.step(m(112), present(), False, 80.0, [W]) == [AcOn("planned")]


def failed_no_cut_off_flow():
    f = asking_off_flow()
    qid = f.question.id
    f.answer(m(151), qid, "off", "Alex")
    f.ac_off_failed(m(151), "no_cut")
    return f, qid


def test_keep_stops_a_failing_no_cut_off():
    f, qid = failed_no_cut_off_flow()
    assert f.retrying and f.off_retry_reason == "no_cut" and f.off_question_id == qid
    assert f.answer(m(152), qid, "keep", "Alex") == [CloseQuestion(qid, "keep", "Alex")]
    assert not f.retrying and f.off_retry_reason is None
    assert not of(f.step(m(160), present(), True, 80.0, [W]), AcOff)


def test_keep_without_an_id_stops_a_failing_no_cut_off():
    f, qid = failed_no_cut_off_flow()
    assert f.answer(m(152), None, "keep", "Alex") == [CloseQuestion(qid, "keep", "Alex")]
    assert not f.retrying


def test_keep_stops_a_failing_after_restore_off():
    from custom_components.backup_power.flow import StopRetry

    f = armed_flow(FlowSettings())
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.answer(m(122), f.question.id, "keep", None)
    f.step(m(180), present(m(180)), True, 60.0, [W, W2])
    assert of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), AcOff) == [AcOff("after_restore")]
    f.ac_off_failed(m(185), "after_restore")
    assert f.retrying and f.off_retry_reason == "after_restore" and f.off_question_id is None
    assert f.answer(m(186), None, "keep", "Alex") == [StopRetry("after_restore", "Alex")]
    assert not f.retrying
    assert not of(f.step(m(200), present(m(180)), True, 60.0, [W, W2]), AcOff)


def test_held_outage_off_never_fires_once_the_grid_is_back():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.step(m(122), lost(m(120.5)), None, 80.0, [W])
    f.answer(m(123), f.question.id, "off", "Alex")  # AC unknown: held
    assert not of(f.step(m(130), present(m(130)), True, 80.0, [W]), AcOff)
    assert f.state is State.RESTORING
    assert not of(f.step(m(132), present(m(130)), True, 80.0, [W]), AcOff)


def test_battery_used_is_rounded():
    f = on_battery_flow()
    f.step(m(60), present(m(60)), True, 60.0, [])
    acts = f.step(m(65), present(m(60)), True, 57.3, [])
    assert of(acts, FireEvent)[0].data["battery_used"] == 22.7


def test_boot_with_grid_unknown_closes_the_carried_note_approximate_on_first_present():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.step(m(126), lost(m(120.5)), True, 80.0, [W])  # default off; HA dies
    g = Flow(FlowSettings(), f.snapshot())
    g.boot(m(300), UNKNOWN, False, 40.0, [W])  # grid device not loaded yet
    g = Flow(FlowSettings(), g.snapshot())  # the mark survives a restart too
    acts = g.step(m(300.25), present(m(299)), False, 40.0, [W])
    [rec] = of(acts, RecordOutage)
    assert rec.approximate is True and rec.ended == m(300.25)
    assert g.note is None and g.state is State.STANDBY


def test_boot_with_grid_unknown_then_lost_is_a_live_outage():
    f = armed_flow()
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.step(m(126), lost(m(120.5)), True, 80.0, [W])
    g = Flow(FlowSettings(), f.snapshot())
    g.boot(m(130), UNKNOWN, False, 70.0, [W])
    g.step(m(131), lost(m(120.5)), False, 70.0, [W])
    g.step(m(160), present(m(160)), False, 60.0, [W])
    [rec] = of(g.step(m(165), present(m(160)), False, 60.0, [W]), RecordOutage)
    assert rec.approximate is False and rec.ended == m(160)


def test_ac_on_failing_whole_window_ends_quietly():
    f = failed_on_flow()
    t = 111
    while t < 250:
        acts = f.step(m(t), present(), False, 80.0, [W])
        assert not of(acts, Ask)
        if of(acts, AcOn) and t < 240:
            f.ac_on_failed(m(t))
        t += 1
    assert f.state is State.STANDBY and f.question is None and f.armed_window is None
    assert not of(f.step(m(260), present(), False, 80.0, [W]), AcOn)


def test_late_ac_on_success_skips_off_question():
    f = failed_on_flow()
    ac = False
    for t in range(111, 260):
        acts = f.step(m(t), present(), ac, 80.0, [W])
        assert not of(acts, Ask), t
        if of(acts, AcOn):
            if t < 225:
                f.ac_on_failed(m(t))
            else:
                ac = True  # works 15 min before the end: no time left for "turn AC off?"
    assert f.state is State.STANDBY and f.question is None
    assert not of(f.step(m(261), present(), True, 80.0, [W]), AcOff)  # AC left as it is


def test_ac_on_success_with_time_left_still_asks_off():
    f = failed_on_flow()
    assert of(f.step(m(112), present(), False, 80.0, [W]), AcOn)  # works
    f.step(m(113), present(), True, 80.0, [W])
    assert of(f.step(m(150), present(), True, 80.0, [W]), Ask)


def test_on_failed_cleared_when_grid_lost():
    f = failed_on_flow()
    f.step(m(125), present(), False, 80.0, [W])
    f.ac_on_failed(m(125))
    assert f.on_retrying
    f.step(m(126), lost(m(125.5)), False, 80.0, [W])
    assert not f.on_retrying


def test_planned_off_at_is_when_a_cut_that_does_not_come_ends_ac():
    f = armed_flow()
    assert f.planned_off_at() == m(160)        # start 120 + ask after 30 + answer wait 10
    f.step(m(150), present(), True, 80.0, [W])
    assert f.state is State.ASKING_OFF and f.planned_off_at() == m(160)


def test_no_planned_off_when_nothing_will_turn_ac_off():
    assert Flow(FlowSettings()).planned_off_at() is None   # standby: after an outage, or AC on by hand
    f = armed_flow()
    f.step(m(150), present(), True, 80.0, [W])
    f.answer(m(151), f.question.id, "keep", "Alex")
    assert f.planned_off_at() is None                       # "Keep on"
    assert armed_flow(FlowSettings(off_default="keep")).planned_off_at() is None   # no answer keeps it on


def test_a_window_whose_end_changed_after_its_cut_is_not_armed_again():
    """3 Dec: cut in 16:30–20:00, the site then said 16:30–17:00, and at 17:00 "turn AC off?" came."""
    f = armed_flow()
    f.step(m(121), lost(m(121)), True, 80.0, [W])
    f.answer(m(122), f.question.id, "keep", "Office")
    f.step(m(130), present(m(130)), True, 78.0, [W])
    f.step(m(136), present(m(130)), True, 78.0, [W])
    assert f.state is State.STANDBY
    shorter = Window(W.start, m(150), W.queues)
    for t in (137, 150, 160, 200):
        acts = f.step(m(t), present(m(130)), True, 78.0, [shorter])
        assert not of(acts, Ask) and not of(acts, AcOn) and f.state is State.STANDBY


def test_taken_off_the_schedule_after_ac_went_on_asks_at_once():
    """3 Dec: AC on at 17:50 for 18:00–20:00, and at 17:53 the site took the outage off."""
    f = armed_flow()
    acts = f.step(m(113), present(), True, 80.0, [])
    asks = of(acts, Ask)
    assert asks and asks[0].question.kind == "off" and asks[0].question.reason == "removed"
    assert f.state is State.ASKING_OFF
    acts = f.answer(m(115), f.question.id, "off", "TownHouse")
    assert of(acts, AcOff) and f.state is State.STANDBY
    # put back on the schedule later: armed again (not done, unlike a cut that didn't come)
    acts = f.step(m(116), present(), False, 80.0, [W])
    assert of(acts, AcOn) and f.state is State.ARMED


def test_put_back_while_asking_cancels_the_question():
    f = armed_flow()
    f.step(m(113), present(), True, 80.0, [])
    qid = f.question.id
    acts = f.step(m(114), present(), True, 80.0, [W])
    assert [a for a in of(acts, CloseQuestion) if a.id == qid and a.result == "cancelled"]
    assert f.question is None and f.state is State.ARMED


def test_taken_off_keeps_its_reason_over_a_restart():
    f = armed_flow()
    f.step(m(113), present(), True, 80.0, [])
    g = Flow(FlowSettings(), f.snapshot())
    assert g.question.reason == "removed"


def test_schedule_not_used_never_counts_as_taken_off():
    f = armed_flow()
    f.settings = FlowSettings(use_schedule=False)
    assert not of(f.step(m(113), present(), True, 80.0, []), Ask)


# --- when the power comes back: asked, or the answer applies at once (0.4.11) ----


def back_flow(**kw):
    """Kept on through an outage the module had turned AC on for; the grid back at m(180)."""
    f = armed_flow(FlowSettings(**kw))
    f.step(m(121), lost(m(120.5)), True, 80.0, [W])
    f.answer(m(122), f.question.id, "keep", None)
    f.step(m(180), present(m(180)), True, 60.0, [W, W2])
    return f


def test_back_not_asked_with_keep_leaves_ac_on():
    f = back_flow(back_default="keep")
    acts = f.step(m(185), present(m(180)), True, 60.0, [W, W2])
    assert not of(acts, AcOff) and not of(acts, Ask) and f.state is State.STANDBY


def test_back_asked_once_the_grid_is_steady():
    f = back_flow(back_ask=True, back_answer_min=7)
    acts = f.step(m(185), present(m(180)), True, 60.0, [W, W2])
    assert not of(acts, AcOff)
    q = of(acts, Ask)[0].question
    assert (q.kind, q.reason, q.default, q.deadline) == ("off", "back", "off", m(192))
    assert f.state is State.ASKING_BACK
    assert of(acts, RecordOutage)  # the outage is closed before the question


def test_back_answered_off_turns_ac_off():
    f = back_flow(back_ask=True)
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), Ask)[0].question.id
    acts = f.answer(m(186), qid, "off", "Alex")
    assert acts == [CloseQuestion(qid, "off", "Alex"), AcOff("after_restore")]
    assert f.state is State.STANDBY and f.off_question_id == qid


def test_back_answered_keep_leaves_ac_on():
    f = back_flow(back_ask=True)
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), Ask)[0].question.id
    assert f.answer(m(186), qid, "keep", "Alex") == [CloseQuestion(qid, "keep", "Alex")]
    assert f.state is State.STANDBY
    assert not of(f.step(m(200), present(m(180)), True, 60.0, [W, W2]), AcOff)


def test_back_unanswered_gets_its_default():
    f = back_flow(back_ask=True, back_answer_min=5, back_default="keep")
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), Ask)[0].question.id
    assert not of(f.step(m(189), present(m(180)), True, 60.0, [W, W2]), CloseQuestion)
    acts = f.step(m(190), present(m(180)), True, 60.0, [W, W2])
    assert acts == [CloseQuestion(qid, "keep", None)]
    f = back_flow(back_ask=True, back_answer_min=5)
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), Ask)[0].question.id
    assert f.step(m(190), present(m(180)), True, 60.0, [W, W2]) == [CloseQuestion(qid, "off", None), AcOff("after_restore")]


def test_back_question_closes_when_the_power_goes_again():
    f = back_flow(back_ask=True)
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), Ask)[0].question.id
    acts = f.step(m(187), lost(m(186.5)), True, 59.0, [W, W2])
    assert acts[0] == CloseQuestion(qid, "cancelled", None)
    q = of(acts, Ask)[0].question
    assert q.kind == "keep" and f.state is State.ASKING_KEEP


def test_back_question_closes_when_ac_reads_off():
    f = back_flow(back_ask=True)
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), Ask)[0].question.id
    assert f.step(m(186), present(m(180)), False, 60.0, [W, W2]) == [CloseQuestion(qid, "cancelled", None)]
    assert f.state is State.STANDBY and f.question is None


def test_back_question_closes_when_a_planned_outage_comes_near():
    f = back_flow(back_ask=True, back_answer_min=60)
    soon = Window(m(240), m(300), frozenset({"1.1"}))
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W]), Ask)[0].question.id
    acts = f.step(m(186), present(m(180)), True, 60.0, [W, soon])  # published meanwhile, 54 min away
    assert acts[0] == CloseQuestion(qid, "cancelled", None) and not of(acts, AcOff)
    acts = f.step(m(231), present(m(180)), True, 60.0, [W, soon])  # armed as usual, AC already on
    assert f.armed_window == (soon.start, soon.end) and not of(acts, AcOn)


def test_back_question_survives_a_restart():
    f = back_flow(back_ask=True)
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), Ask)[0].question.id
    g = Flow(FlowSettings(back_ask=True), f.snapshot())
    assert g.state is State.ASKING_BACK and g.question.reason == "back"
    assert g.boot(m(186), present(m(180)), True, 60.0, [W, W2]) == []
    g = Flow(FlowSettings(back_ask=True), f.snapshot())
    assert g.boot(m(186), lost(m(185.5)), True, 60.0, [W, W2])[0] == CloseQuestion(qid, "cancelled", None)
    assert g.state is State.ON_BATTERY  # HA runs on the battery's AC: kept, never a planned-cut wait


def test_back_off_planned_while_asked():
    f = back_flow(back_ask=True, back_answer_min=5)
    f.step(m(185), present(m(180)), True, 60.0, [W, W2])
    assert f.planned_off_at() == m(190)


def test_back_default_waits_for_a_grid_read_present():
    # a Zigbee hiccup at the deadline may be a new outage: AC (and HA with it) is never cut on it
    f = back_flow(back_ask=True, back_answer_min=5)
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), Ask)[0].question.id
    assert f.step(m(190), UNKNOWN, True, 60.0, [W, W2]) == []
    assert f.step(m(191), present(m(180)), True, 60.0, [W, W2]) == [CloseQuestion(qid, "off", None), AcOff("after_restore")]


def test_back_answered_off_with_the_grid_unknown_waits_for_it():
    f = back_flow(back_ask=True)
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), Ask)[0].question.id
    f.step(m(186), UNKNOWN, True, 60.0, [W, W2])
    assert f.answer(m(186.5), qid, "off", "Alex") == [CloseQuestion(qid, "off", "Alex")]
    assert not of(f.step(m(187), UNKNOWN, True, 60.0, [W, W2]), AcOff)
    assert of(f.step(m(188), present(m(180)), True, 60.0, [W, W2]), AcOff) == [AcOff("after_restore")]


def test_back_answered_off_then_the_power_goes_never_cuts_ac():
    f = back_flow(back_ask=True)
    qid = of(f.step(m(185), present(m(180)), True, 60.0, [W, W2]), Ask)[0].question.id
    f.step(m(186), UNKNOWN, True, 60.0, [W, W2])
    f.answer(m(186.5), qid, "off", "Alex")
    acts = f.step(m(187), lost(m(186)), True, 60.0, [W, W2])
    assert not of(acts, AcOff) and of(acts, Ask)[0].question.kind == "keep"


# --- the three moments, one shape (owner, 8 Dec 2026): ask or not, after a time, wait, then ---------

from custom_components.backup_power.flow import NotAsked  # noqa: E402


def test_power_goes_asked_after_the_time_set():
    f = Flow(FlowSettings(keep_after_min=3))
    f.step(T0, present(), True, 80.0, [])
    assert of(f.step(m(1), lost(m(1)), True, 80.0, []), Ask) == []
    assert f.question is None
    acts = f.step(m(4), lost(m(1)), True, 80.0, [])
    assert of(acts, Ask) and f.state is State.ASKING_KEEP


def test_power_goes_unasked_acts_after_the_time_and_a_short_cut_switches_nothing():
    """A 2-minute cut with "turn AC off after 3 min": AC stays as it was, Home Assistant with it."""
    f = Flow(FlowSettings(ask_keep=False, keep_after_min=3))
    f.step(T0, present(), True, 80.0, [])
    acts = f.step(m(1), lost(m(1)), True, 80.0, []) + f.step(m(3), lost(m(1)), True, 80.0, [])
    assert of(acts, AcOff) == [] and of(acts, NotAsked) == []
    acts = f.step(m(3.5), present(m(3.5)), True, 80.0, []) + f.step(m(9), present(m(3.5)), True, 80.0, [])
    assert of(acts, AcOff) == [] and of(acts, RecordOutage)  # the cut is recorded, nothing switched
    g = Flow(FlowSettings(ask_keep=False, keep_after_min=3))
    g.step(T0, present(), True, 80.0, [])
    g.step(m(1), lost(m(1)), True, 80.0, [])
    acts = g.step(m(4), lost(m(1)), True, 80.0, [])
    assert of(acts, NotAsked) == [NotAsked("off")] and of(acts, AcOff) == [AcOff("outage")]


def test_power_back_decided_after_its_own_time_not_charging_s():
    s = FlowSettings(back_after_min=10)
    f = armed_flow(s)
    f.step(m(121), lost(m(121)), True, 80.0, [W])
    f.answer(m(122), f.question.id, "keep", "Alex")
    f.step(m(240), present(m(240)), True, 50.0, [W])
    assert of(f.step(m(246), present(m(240)), True, 50.0, [W]), AcOff) == []  # 6 min: not yet
    acts = f.step(m(250), present(m(240)), True, 50.0, [W])
    assert of(acts, AcOff) == [AcOff("after_restore")]


def test_no_cut_unasked_turns_ac_off_at_the_time():
    f = armed_flow(FlowSettings(off_ask=False))
    f.step(m(120), present(), True, 80.0, [W])
    assert f.step(m(149), present(), True, 80.0, [W]) == []
    acts = f.step(m(150), present(), True, 80.0, [W])
    assert of(acts, Ask) == [] and f.question is None
    assert of(acts, NotAsked) == [NotAsked("off", "no_cut", m(120), m(240))]
    assert of(acts, AcOff) == [AcOff("no_cut")] and f.state is State.STANDBY
    assert f.step(m(151), present(), False, 80.0, [W]) == []


def test_no_cut_unasked_keep_leaves_ac_on_until_the_window_ends():
    f = armed_flow(FlowSettings(off_ask=False, off_default="keep"))
    f.step(m(120), present(), True, 80.0, [W])
    acts = f.step(m(150), present(), True, 80.0, [W])
    assert of(acts, NotAsked) == [NotAsked("keep", "no_cut", m(120), m(240))] and of(acts, AcOff) == []
    assert f.state is State.WAITING_FOR_CUT
    f.step(m(240), present(), True, 80.0, [W])
    assert f.state is State.STANDBY


def test_no_cut_unasked_and_the_outage_comes_first_switches_nothing():
    f = armed_flow(FlowSettings(off_ask=False))
    f.step(m(120), present(), True, 80.0, [W])
    acts = f.step(m(140), lost(m(140)), True, 80.0, [W])
    assert of(acts, AcOff) == [] and of(acts, NotAsked) == []
