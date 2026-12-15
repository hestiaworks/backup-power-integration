"""The Backup power page: an admin-only sidebar panel, its module served with a cache key."""

import json
from pathlib import Path

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, DATA_PANELS

from custom_components.backup_power.const import DOMAIN, PAGE_COMPONENT, PAGE_MODULE_URL, PAGE_URL_PATH, VERSION

from .test_coordinator import at_t0, house, start, storage, Switches  # noqa: F401

ROOT = Path(__file__).resolve().parents[1] / "custom_components/backup_power"


async def _setup(hass, hass_storage, at_t0):
    storage(hass_storage)
    Switches(hass)
    house(hass)
    return await start(hass, at_t0)


def test_the_cache_key_follows_the_manifest():
    manifest = json.loads((ROOT / "manifest.json").read_text())
    assert VERSION == manifest["version"]
    assert PAGE_MODULE_URL == f"/{DOMAIN}/frontend/backup-power-page.js?v={manifest['version']}"


def test_it_defines_the_element_home_assistant_looks_for():
    assert f'"ha-panel-{PAGE_COMPONENT}"' in (ROOT / "frontend/backup-power-page.js").read_text()


async def test_page_registered_admin_only(hass, hass_storage, at_t0):
    entry, _ = await _setup(hass, hass_storage, at_t0)
    panel = hass.data[DATA_PANELS][PAGE_URL_PATH]
    assert PAGE_URL_PATH == "backup-power"
    assert panel.component_name == PAGE_COMPONENT == "backup-power-page"
    assert panel.require_admin is True
    assert panel.sidebar_title == "Backup power" and panel.sidebar_icon == "mdi:home-battery"
    assert PAGE_MODULE_URL in hass.data[DATA_EXTRA_MODULE_URL].urls
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert PAGE_URL_PATH not in hass.data[DATA_PANELS]
    # set up again in the same run: the static path is not registered twice
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert PAGE_URL_PATH in hass.data[DATA_PANELS]


async def test_static_path_served(hass, hass_storage, at_t0, hass_client):
    await _setup(hass, hass_storage, at_t0)
    client = await hass_client()
    res = await client.get(PAGE_MODULE_URL)
    assert res.status == 200
    assert 'customElements.define("ha-panel-backup-power-page"' in await res.text()
    font = await client.get(f"/{DOMAIN}/frontend/fonts/barlow-400.woff2")
    assert font.status == 200


def test_fonts_are_the_shared_ones():
    ufh = ROOT.parents[2] / "underfloor-heating-integration/custom_components/underfloor_heating/frontend/fonts"
    names = sorted(p.name for p in (ROOT / "frontend/fonts").iterdir())
    assert {"barlow-400.woff2", "barlow-500.woff2", "barlow-600.woff2", "barlow-700.woff2", "roboto-mono-latin.woff2", "OFL.txt"} <= set(names)
    if ufh.exists():  # the sibling is only there on a development machine
        for n in names:
            assert (ROOT / "frontend/fonts" / n).read_bytes() == (ufh / n).read_bytes(), n


def test_what_s_drawing_sets_draws_on_its_devices_view():
    """0.5.0: every draw shows (no 20 W limit, no "?" rows); draws on and off, per device and per
    model, devices on plain sockets and hidden devices are set on the tab's Devices view; Settings
    points there."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ('data-act="dw-view"', "Devices · ${n}", "Set once for a model", "At full brightness", "dw:on:${x.id}",
                 "dwm:off:${m.key}", 'data-act="dw-hide"', 'data-act="dw-show"', "Left out automatically", "Hide from What’s drawing",
                 "Set their draws", "Open Devices", "this._dd(`manual:${i}:unit`", "data-nullable", "Not listed:"):
        assert here in js, here
    for gone in ("typical_w", "drawing_min_w", "draw-all", "Show all", "<select"):
        assert gone not in js, gone


def test_the_next_check_and_a_grid_still_being_read_after_a_restart():
    """0.4.8: Now shows the module's own next read; right after Home Assistant starts, the grid tile
    and the planned outage say the grid is being checked instead of "Not read yet" / "power still on"."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ("sch.next_at", "Checking", "Home Assistant started at", "Planned · checking the grid"):
        assert here in js, here
    assert "next check ${this._hm(fetched + (s.refresh_min ?? 30) * 60)}" not in js


def test_devices_added_by_hand_show_on_the_tab_and_are_edited_on_devices():
    """0.4.9: devices on plain sockets of the battery line, with a W or a monthly or yearly energy
    (edited on What's drawing › Devices since 0.5.0; the row's text comes from drawing.py)."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ('r.id.startsWith("manual:")', "On plain sockets", 'data-act="manual-add"',
                 'data-act="manual-rm"', 'key.startsWith("manual:")', "kwh_year", "Name each device", "t.over"):
        assert here in js, here


def test_a_hand_added_device_picks_its_room_from_home_assistant_areas():
    """0.5.4: the room is a dropdown of Home Assistant's areas (or No area), not typed text; a room
    typed before stays listed until another is picked."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ("this._dd(`manual:${i}:area`", '"No area"', "this._hass?.areas"):
        assert here in js, here
    assert 'data-field="manual:${i}:area"' not in js


def test_settings_when_the_power_comes_back_asks_like_when_it_goes():
    """0.4.11: ask / wait for an answer / if nobody answers, as under When the power goes."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ("When the power comes back", 'this._tog("back_ask"', 'this._num("back_answer_min"', 'this._seg("back_answer"',
                 'back_ask: "Ask whether to turn the battery’s AC off"', 'q.reason === "back"', "Power is back. Turn the battery’s AC off?"):
        assert here in js, here
    assert "ac_off_after_outage" not in js and "ac_off_after_restore" not in js


def test_if_nobody_answers_stays_changeable_with_asking_off():
    """With asking off, "If nobody answers" is what applies, so only the wait is dimmed (it was all dimmed, and locked)."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    assert '<div class="form${d.ask_keep !== false ? "" : " dim"}">' not in js
    # since 0.5.3 all three sections: only "Wait for an answer" dims
    assert "waitHint(askK), !askK)" in js and "waitHint(askB), !askB)" in js and "waitHint(askO), !askO)" in js


def test_today_and_tomorrow_shows_times_on_the_blocks():
    """0.4.11: each block has its times on it, a details box on tap or hover, and a time under the mouse."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ('data-act="tl-pick"', 'act === "tl-pick"', "tl-labs", "tl-pop", "tl-cur", "<span>now ${this._hm(now)}</span>",
                 "Power was off ${hmIn(a, b, x.d1)} · ${dur((b - a) / 60)}", "@container (max-width:${w - 1}px){.tl-lab.hw-${w}"):
        assert here in js, here


def test_settings_takes_a_flaresolverr_address_and_now_says_when_it_was_used():
    """0.4.12: with the site behind a Cloudflare check, the schedule is read through FlareSolverr."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ('data-field="flaresolverr_url"', 'flaresolverr_url: "FlareSolverr address"', 'sch.via === "flaresolverr"', "through FlareSolverr"):
        assert here in js, here


def test_settings_charging_waits_for_ac_off():
    """Charging starts once the battery's AC is off; kept on: charge anyway or wait (owner, 8 Dec 2026)."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ("Start only once the battery’s AC is off", "If AC is kept on", 'data-v="charge_ac_kept|${v}"',
                 '"Charge anyway"', '"Wait for AC off"', 'this._tog("charge_wait_ac"', "ch.waits_for_ac",
                 "Waits for the battery’s AC to go off"):
        assert here in js, here


def test_the_three_moments_have_one_shape():
    """Ask or not, ask or act after a time, wait for an answer, then: the same in all three sections."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ('this._num("keep_after_min"', 'this._num("back_after_min"', 'this._tog("off_ask"', '"Act after"', '"Ask after"',
                 "Only when asking is on.", "DZ_MIN", 'key === "keep_after_min"', "min into the outage", "min of steady grid"):
        assert here in js, here
    assert "(set under Charging)" not in js


def test_the_battery_bar_keys_its_two_charging_marks():
    """0.5.4: the marks are told apart by colour and named on a key line under the bar."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ('class="mk a"', 'class="mk b"', 'class="mkey"', "charging starts below ${startBelow} %", "stops at ${stopAt} %"):
        assert here in js, here


def test_old_battery_readings_say_how_old_they_are():
    """0.5.4: EcoFlow's cloud went quiet for an hour on 9 Dec; the page showed 82 % as current."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ("b.old", "Read at ${", "nothing new from EcoFlow’s cloud since", "from then", "Reading ${", 'class="oldtag"'):
        assert here in js, here


def test_a_planned_outage_that_ended_early_says_so():
    """0.5.8: 11 Dec 2026 the power was out 10:05–11:15 of a planned 10:00–13:30, and the card said
    "Planned · hasn't started" / "Didn't come yet" for the rest of the window."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ("Planned · power back early", "Back early", "d.actual_today", "It may go off again before ",
                 'cls: "nx back"', ".nx.back{"):
        assert here in js, here


def test_a_planned_outage_running_past_its_end_stays_planned():
    """0.5.9: 15 Dec 2026 the 08:30–12:00 cut lasted until 12:10, and from 12:00 the Outage now card
    said "Unplanned · Not on the schedule" and the Grid tile "not planned": both only looked at the
    next window. The outage's own window (planned_window) still names it."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "custom_components/backup_power/frontend/backup-power-page.js").read_text()
    for here in ("d.planned_window", "${dur(overMin)} over", "Planned · since taken off the schedule", 'd.note?.planned ? "planned"'):
        assert here in js, here
