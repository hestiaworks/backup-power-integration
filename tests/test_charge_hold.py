"""When charging waits for the battery's AC (coordinator.charge_hold)."""

import pytest

from custom_components.backup_power.coordinator import charge_hold
from custom_components.backup_power.flow import State


@pytest.mark.parametrize("state,ac,wait,kept,want", [
    (State.RESTORING, True, True, "anyway", True),      # grid back, AC still on: AC off and charging go together
    (State.ASKING_BACK, True, True, "anyway", True),    # a question waiting holds charging
    (State.ASKING_OFF, True, True, "anyway", True),     # the planned outage didn't come: asked to turn AC off
    (State.STANDBY, True, True, "anyway", False),       # kept on (answered Keep, or by hand): charge anyway
    (State.STANDBY, True, True, "wait", True),          # ... or wait for AC off
    (State.STANDBY, False, True, "wait", False),        # AC off: nothing to wait for
    (State.ARMED, True, True, "wait", False),           # AC on for a planned outage: the top-up goes on
    (State.WAITING_FOR_CUT, True, True, "wait", False),
    (State.ASKING_BACK, True, False, "wait", False),    # the setting off: as before
    (State.STANDBY, None, True, "wait", False),         # AC not read: no hold on a guess
])
def test_charge_hold(state, ac, wait, kept, want):
    assert charge_hold(state, ac, {"charge_wait_ac": wait, "charge_ac_kept": kept}) is want
