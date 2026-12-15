// A stand-in Home Assistant for tools/preview/preview.mjs: a made-up house on Ковельська 12, Lutsk,
// queue 2.1, a DELTA 2 Max on a reserve line. window.PREVIEW_STATE picks what the module is doing:
//   later        a planned outage later today (orange)          armed     AC on, the outage within the hour (red)
//   asking-keep  the power is out, asking whether to keep AC on  on-battery  out for an hour, AC kept on by you
//   asking-off   the planned outage didn't come, asking to turn AC off
//   retrying     out, turning AC off failed and is being retried  after     back after the outage, charging
//   nothing      nothing planned today or tomorrow                stale     the schedule site doesn't answer
//   unconfigured the devices are not picked yet          back-early  out 75 min of a planned cut, back 3 min ago, AC on
// window.PREVIEW_PROBLEMS = "all" shows every problem in the catalogue; window.PREVIEW_RETRY picks
// the reason of the retried turn-off (outage, no_cut, after_restore). window.PREVIEW_TEST is the
// test question under Settings › Who is asked: idle, waiting, answered, cancelled or expired.
(() => {
  // What's drawing, as drawing.py makes it for a house like the one it was built for (tools: regenerate from drawing.py).
  const DRAW_IDLE = {"mode": "idle", "rows": [{"id": "tv1", "name": "Living Room TV", "area": "Living Room", "w": 125.0, "kind": "figure", "how": "your figure when on", "sub": "one device, joined from 4 entries", "state": "On", "members": null}, {"id": "manual:m2", "name": "Underfloor Heater Pump", "area": "Utility Room", "w": 50.0, "kind": "manual", "how": "your estimate", "sub": "on a plain socket", "state": "Always on", "members": null}, {"id": "m2", "name": "Living Room Switch", "area": "Living Room", "w": 40, "kind": "measured", "how": "measured", "sub": "", "state": "On", "members": null}, {"id": "manual:m1", "name": "Fridge", "area": "Kitchen", "w": 34.2, "kind": "manual", "how": "your estimate", "sub": "on a plain socket", "state": "Always on", "members": null}, {"id": "m1", "name": "Boiler Outlet", "area": "Utility Room", "w": 20, "kind": "measured", "how": "measured", "sub": "", "state": "On", "members": null}, {"id": "l1", "name": "Living Room Led", "area": "Living Room", "w": 14.9, "kind": "figure", "how": "24 W at full × 60 % + 0.5 W off", "sub": "dimmable · at 60 %", "state": "On · 60 %", "members": null}, {"id": "model:Gledopto|Zigbee LED Controller W (pro)", "name": "Gledopto Zigbee LED Controller W (pro) · 13", "area": "8 rooms", "w": 6.5, "kind": "figure", "state": "Off", "how": "0.5 W each, set once for the model", "sub": "off, on standby", "members": ["Bathroom Led", "Bathroom Mirror Led", "Bedroom Led", "Entryway Led", "Hallway Led", "Handrail Led", "Kitchen Led", "Kitchen Sink Led", "Office Ceiling Led", "Office Wall Led", "Staircase LED", "Toilet Led", "Wardrobe Led"], "model": "Gledopto|Zigbee LED Controller W (pro)"}, {"id": "m3", "name": "Kitchen Switch", "area": "Kitchen", "w": 3, "kind": "measured", "how": "measured", "sub": "", "state": "On", "members": null}, {"id": "pnl", "name": "Living Room", "area": "Living Room", "w": 3.0, "kind": "figure", "how": "your figure when on", "sub": "", "state": "On", "members": null}], "on_w": 297, "learned_at": "2026-12-07T16:40:00+00:00", "no_draw": ["Bedroom Battery 1", "Homepod", "Office Battery"], "quiet": 4, "devices": [{"id": "l4", "ids": ["l4"], "name": "Bathroom Led", "area": "Bathroom", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l5", "ids": ["l5"], "name": "Bathroom Mirror Led", "area": "Bathroom", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "v1", "ids": ["v1"], "name": "Bedroom Battery 1", "area": "Bedroom", "kind": "Switch", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": false, "level": null, "model": "SONOFF|Zigbee smart switch", "sources": [], "learned_w": null, "outages": null}, {"id": "v2", "ids": ["v2"], "name": "Bedroom Battery 2", "area": "Bedroom", "kind": "Switch", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": false, "level": null, "model": "SONOFF|Zigbee smart switch", "sources": [], "learned_w": null, "outages": null}, {"id": "l6", "ids": ["l6"], "name": "Bedroom Led", "area": "Bedroom", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "m4", "ids": ["m4"], "name": "Bedroom Switch", "area": "Bedroom", "kind": "Switch with meter", "metered": true, "w": 0, "on": false, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "bt1", "ids": ["bt1", "bt2"], "name": "Bedroom TV", "area": "Bedroom", "kind": "TV", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": ["Android TV Remote", "Google Cast"], "learned_w": null, "outages": null}, {"id": "l14", "ids": ["l14"], "name": "Wardrobe Led", "area": "Bedroom", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l10", "ids": ["l10"], "name": "Entryway Led", "area": "Entryway", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l9", "ids": ["l9"], "name": "Hallway Led", "area": "Hallway", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l2", "ids": ["l2"], "name": "Kitchen Led", "area": "Kitchen", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l3", "ids": ["l3"], "name": "Kitchen Sink Led", "area": "Kitchen", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "m3", "ids": ["m3"], "name": "Kitchen Switch", "area": "Kitchen", "kind": "Switch with meter", "metered": true, "w": 3, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "m5", "ids": ["m5"], "name": "Kitchen Work-zone Switch", "area": "Kitchen", "kind": "Switch with meter", "metered": true, "w": 0, "on": false, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "pod", "ids": ["pod"], "name": "Homepod", "area": "Living Room", "kind": "Speaker", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "pnl", "ids": ["pnl"], "name": "Living Room", "area": "Living Room", "kind": "Panel", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "l1", "ids": ["l1"], "name": "Living Room Led", "area": "Living Room", "kind": "Dimmable light", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": true, "level": 60, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": 23.0, "outages": 2}, {"id": "m2", "ids": ["m2"], "name": "Living Room Switch", "area": "Living Room", "kind": "Switch with meter", "metered": true, "w": 40, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "tv1", "ids": ["tv1", "tv2", "tv3", "tv4"], "name": "Living Room TV", "area": "Living Room", "kind": "TV", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": ["Android TV Remote", "DLNA", "Google Cast", "Sony Bravia (BRAVIA KD-75X75WL)"], "learned_w": null, "outages": null}, {"id": "v3", "ids": ["v3"], "name": "Office Battery", "area": "Office", "kind": "Switch", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": false, "level": null, "model": "SONOFF|Zigbee smart switch", "sources": [], "learned_w": null, "outages": null}, {"id": "l7", "ids": ["l7"], "name": "Office Ceiling Led", "area": "Office", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l8", "ids": ["l8"], "name": "Office Wall Led", "area": "Office", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l12", "ids": ["l12"], "name": "Handrail Led", "area": "Stairs", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l13", "ids": ["l13"], "name": "Staircase LED", "area": "Stairs", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l11", "ids": ["l11"], "name": "Toilet Led", "area": "Toilet", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "m1", "ids": ["m1"], "name": "Boiler Outlet", "area": "Utility Room", "kind": "Switch with meter", "metered": true, "w": 20, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}], "models": [{"key": "Gledopto|Zigbee LED Controller W (pro)", "name": "Gledopto Zigbee LED Controller W (pro)", "n": 14, "dimmable": true, "names": ["Bathroom Led", "Bathroom Mirror Led", "Bedroom Led", "Entryway Led", "Hallway Led", "Handrail Led", "Kitchen Led", "Kitchen Sink Led", "Living Room Led", "Office Ceiling Led", "Office Wall Led", "Staircase LED", "Toilet Led", "Wardrobe Led"]}, {"key": "SONOFF|Zigbee smart switch", "name": "SONOFF Zigbee smart switch", "n": 3, "dimmable": false, "names": ["Bedroom Battery 1", "Bedroom Battery 2", "Office Battery"]}], "left_out": [{"name": "Zigbee2MQTT Bridge", "why": "Zigbee2MQTT’s own entry, not a device on a socket"}]};
  const DRAW_OUT = {"mode": "outage", "total_w": 481, "known_w": 331, "other_w": 150, "rows": [{"id": "tv1", "name": "Living Room TV", "area": "Living Room", "w": 125.0, "kind": "figure", "how": "your figure when on", "sub": "one device, joined from 4 entries", "state": "On", "members": null}, {"id": "manual:m2", "name": "Underfloor Heater Pump", "area": "Utility Room", "w": 50.0, "kind": "manual", "how": "your estimate", "sub": "on a plain socket", "state": "Always on", "members": null}, {"id": "m1", "name": "Boiler Outlet", "area": "Utility Room", "w": 49, "kind": "measured", "how": "measured", "sub": "", "state": "On", "members": null}, {"id": "m2", "name": "Living Room Switch", "area": "Living Room", "w": 40, "kind": "measured", "how": "measured", "sub": "", "state": "On", "members": null}, {"id": "manual:m1", "name": "Fridge", "area": "Kitchen", "w": 34.2, "kind": "manual", "how": "your estimate", "sub": "on a plain socket", "state": "Always on", "members": null}, {"id": "l1", "name": "Living Room Led", "area": "Living Room", "w": 14.9, "kind": "figure", "how": "24 W at full × 60 % + 0.5 W off", "sub": "dimmable · at 60 %", "state": "On · 60 %", "members": null}, {"id": "l2", "name": "Kitchen Led", "area": "Kitchen", "w": 6.1, "kind": "figure", "how": "14 W at full × 40 % + 0.5 W off", "sub": "dimmable · at 40 %", "state": "On · 40 %", "members": null}, {"id": "model:Gledopto|Zigbee LED Controller W (pro)", "name": "Gledopto Zigbee LED Controller W (pro) · 12", "area": "8 rooms", "w": 6.0, "kind": "figure", "state": "Off", "how": "0.5 W each, set once for the model", "sub": "off, on standby", "members": ["Bathroom Led", "Bathroom Mirror Led", "Bedroom Led", "Entryway Led", "Hallway Led", "Handrail Led", "Kitchen Sink Led", "Office Ceiling Led", "Office Wall Led", "Staircase LED", "Toilet Led", "Wardrobe Led"], "model": "Gledopto|Zigbee LED Controller W (pro)"}, {"id": "m3", "name": "Kitchen Switch", "area": "Kitchen", "w": 3, "kind": "measured", "how": "measured", "sub": "", "state": "On", "members": null}, {"id": "pnl", "name": "Living Room", "area": "Living Room", "w": 3.0, "kind": "figure", "how": "your figure when on", "sub": "", "state": "On", "members": null}], "no_draw": ["Bedroom Battery 1", "Homepod", "Office Battery"], "settled": true, "over": false, "devices": [{"id": "l4", "ids": ["l4"], "name": "Bathroom Led", "area": "Bathroom", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l5", "ids": ["l5"], "name": "Bathroom Mirror Led", "area": "Bathroom", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "v1", "ids": ["v1"], "name": "Bedroom Battery 1", "area": "Bedroom", "kind": "Switch", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": false, "level": null, "model": "SONOFF|Zigbee smart switch", "sources": [], "learned_w": null, "outages": null}, {"id": "v2", "ids": ["v2"], "name": "Bedroom Battery 2", "area": "Bedroom", "kind": "Switch", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": false, "level": null, "model": "SONOFF|Zigbee smart switch", "sources": [], "learned_w": null, "outages": null}, {"id": "l6", "ids": ["l6"], "name": "Bedroom Led", "area": "Bedroom", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "m4", "ids": ["m4"], "name": "Bedroom Switch", "area": "Bedroom", "kind": "Switch with meter", "metered": true, "w": 0, "on": false, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "bt1", "ids": ["bt1", "bt2"], "name": "Bedroom TV", "area": "Bedroom", "kind": "TV", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": ["Android TV Remote", "Google Cast"], "learned_w": null, "outages": null}, {"id": "l14", "ids": ["l14"], "name": "Wardrobe Led", "area": "Bedroom", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l10", "ids": ["l10"], "name": "Entryway Led", "area": "Entryway", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l9", "ids": ["l9"], "name": "Hallway Led", "area": "Hallway", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l2", "ids": ["l2"], "name": "Kitchen Led", "area": "Kitchen", "kind": "Dimmable light", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": true, "level": 40, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l3", "ids": ["l3"], "name": "Kitchen Sink Led", "area": "Kitchen", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "m3", "ids": ["m3"], "name": "Kitchen Switch", "area": "Kitchen", "kind": "Switch with meter", "metered": true, "w": 3, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "m5", "ids": ["m5"], "name": "Kitchen Work-zone Switch", "area": "Kitchen", "kind": "Switch with meter", "metered": true, "w": 0, "on": false, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "pod", "ids": ["pod"], "name": "Homepod", "area": "Living Room", "kind": "Speaker", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "pnl", "ids": ["pnl"], "name": "Living Room", "area": "Living Room", "kind": "Panel", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "l1", "ids": ["l1"], "name": "Living Room Led", "area": "Living Room", "kind": "Dimmable light", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": true, "level": 60, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": 23.0, "outages": 2}, {"id": "m2", "ids": ["m2"], "name": "Living Room Switch", "area": "Living Room", "kind": "Switch with meter", "metered": true, "w": 40, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}, {"id": "tv1", "ids": ["tv1", "tv2", "tv3", "tv4"], "name": "Living Room TV", "area": "Living Room", "kind": "TV", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": ["Android TV Remote", "DLNA", "Google Cast", "Sony Bravia (BRAVIA KD-75X75WL)"], "learned_w": null, "outages": null}, {"id": "v3", "ids": ["v3"], "name": "Office Battery", "area": "Office", "kind": "Switch", "metered": false, "w": null, "on": true, "reachable": true, "dimmable": false, "level": null, "model": "SONOFF|Zigbee smart switch", "sources": [], "learned_w": null, "outages": null}, {"id": "l7", "ids": ["l7"], "name": "Office Ceiling Led", "area": "Office", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l8", "ids": ["l8"], "name": "Office Wall Led", "area": "Office", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l12", "ids": ["l12"], "name": "Handrail Led", "area": "Stairs", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l13", "ids": ["l13"], "name": "Staircase LED", "area": "Stairs", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "l11", "ids": ["l11"], "name": "Toilet Led", "area": "Toilet", "kind": "Dimmable light", "metered": false, "w": null, "on": false, "reachable": true, "dimmable": true, "level": null, "model": "Gledopto|Zigbee LED Controller W (pro)", "sources": [], "learned_w": null, "outages": null}, {"id": "m1", "ids": ["m1"], "name": "Boiler Outlet", "area": "Utility Room", "kind": "Switch with meter", "metered": true, "w": 49, "on": true, "reachable": true, "dimmable": false, "level": null, "model": null, "sources": [], "learned_w": null, "outages": null}], "models": [{"key": "Gledopto|Zigbee LED Controller W (pro)", "name": "Gledopto Zigbee LED Controller W (pro)", "n": 14, "dimmable": true, "names": ["Bathroom Led", "Bathroom Mirror Led", "Bedroom Led", "Entryway Led", "Hallway Led", "Handrail Led", "Kitchen Led", "Kitchen Sink Led", "Living Room Led", "Office Ceiling Led", "Office Wall Led", "Staircase LED", "Toilet Led", "Wardrobe Led"]}, {"key": "SONOFF|Zigbee smart switch", "name": "SONOFF Zigbee smart switch", "n": 3, "dimmable": false, "names": ["Bedroom Battery 1", "Bedroom Battery 2", "Office Battery"]}], "left_out": [{"name": "Zigbee2MQTT Bridge", "why": "Zigbee2MQTT’s own entry, not a device on a socket"}]};
  const DRAW_SETTINGS = {"draws": {"tv2": {"on": 125, "off": 0.5}, "l1": {"on": 24, "off": null}, "l2": {"on": 14, "off": null}, "pnl": {"on": 3, "off": null}}, "model_draws": {"Gledopto|Zigbee LED Controller W (pro)": {"on": null, "off": 0.5}}, "hidden": [], "manual_devices": [{"id": "m1", "name": "Fridge", "area": "Kitchen", "value": 300, "unit": "kwh_year"}, {"id": "m2", "name": "Underfloor Heater Pump", "area": "Utility Room", "value": 50, "unit": "w"}]};
  const STATE = window.PREVIEW_STATE || "later";
  const RETRY = window.PREVIEW_RETRY || "outage";  // why the failing off was decided: outage, no_cut, after_restore
  const TEST = window.PREVIEW_TEST || "idle";  // the test question: idle, waiting, answered, cancelled, expired
  const now = Math.floor(Date.now() / 1000);
  const iso = (t) => (t == null ? null : new Date(t * 1000).toISOString());
  const min = 60, hour = 3600, day = 86400;
  const midnight = (t) => { const d = new Date(t * 1000); d.setHours(0, 0, 0, 0); return d.getTime() / 1000; };
  const at = (dayStart, h, m = 0) => dayStart + h * hour + m * min;
  const today = midnight(now), tomorrow = midnight(today + 36 * hour);
  const win = (a, b) => ({ start: iso(a), end: iso(b), queues: ["2.1"] });

  // The planned outages, placed around now so each state holds whatever time it is.
  let next, windowsToday, windowsTomorrow;
  const W = {
    later: [now + 100 * min, now + 310 * min], armed: [now + 6 * min, now + 216 * min], "asking-keep": [now - 4 * min, now + 206 * min],
    "on-battery": [now - 70 * min, now + 140 * min], retrying: [now - 20 * min, now + 190 * min], "asking-off": [now - 31 * min, now + 179 * min], restarted: [now - 87 * min, now + 123 * min],
    after: [now + 17 * hour, now + 20.5 * hour], "back-early": [now - 80 * min, now + 130 * min], stale: [now + 100 * min, now + 310 * min], over: [now + 200 * min, now + 410 * min], unconfigured: [now + 100 * min, now + 310 * min],
  }[STATE];
  const morning = [at(today, 9), at(today, 11, 30)];
  // "over": a planned outage still out 10 min past its planned end (15 Dec 2026).
  const OVER = win(now - 220 * min, now - 10 * min);
  if (STATE === "nothing") { windowsToday = []; windowsTomorrow = []; next = null; }
  else {
    const [a, b] = W;
    next = win(a, b);
    windowsToday = [win(...morning), ...(STATE === "over" ? [OVER] : []), ...(midnight(a) === today ? [next] : [])];
    windowsTomorrow = [win(at(tomorrow, 13), at(tomorrow, 16, 30)), win(at(tomorrow, 20), at(tomorrow, 23, 30))];
    if (midnight(a) === tomorrow) next = windowsTomorrow[0];
  }
  const out = ["asking-keep", "on-battery", "retrying", "over"].includes(STATE) && !(STATE === "retrying" && RETRY !== "outage");
  const outSince = { "asking-keep": now - 60, "on-battery": now - 67 * min, retrying: now - 18 * min, over: now - 215 * min }[STATE];
  const log = (t, kind, text, why) => ({ at: iso(t), kind, text, why });
  const L = [
    log(at(today, 8, 50), "Schedule", "Battery AC turned on", "Planned outage 09:00–11:30 in 10 min"),
    log(at(today, 9, 7), "Grid", "Power went out", "Asked whether to keep AC on"),
    log(at(today, 9, 12), "No answer", "Battery AC turned off — nobody answered", "Home Assistant went off with it, as set"),
    log(at(today, 11, 34), "Grid", "Power back · Home Assistant started", "Out 2 h 27 min. Recorded from when Home Assistant stopped and started"),
    log(at(today, 11, 39), "Event", "backup_power_restored fired", "Grid steady for 5 min"),
  ].filter((e) => Date.parse(e.at) / 1000 < now - 30 * min);
  if (STATE !== "nothing") {
    // the top-up that switched every minute before 0.3.1: a run the log folds
    for (let i = 0; i < 6; i++) L.push(log(now - (90 - i) * min, "Charging", "Charging started", "Topping up before the outage · battery 94 %"),
      log(now - (90 - i) * min + 30, "Charging", "Charging stopped at 95 %", "Reached the stop level"));
    L.push(log(now - 85 * min, "Schedule", "Schedule read", "2 planned outages known"));
    L.push(log(now - 80 * min, "Charging", "Charging started", "Topping up before the outage · battery 91 %"));
  }
  L.sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  if (["armed", "asking-off"].includes(STATE)) L.push(log(W[0] - 10 * min, "Schedule", "Battery AC turned on", "Planned outage in 10 min"));
  if (STATE === "asking-off") L.push(log(now - min, "Schedule", "Asked whether to turn AC off", "The power is still on 30 min after the planned start"));
  if (out) L.push(log(outSince, "Grid", "Power went out", "Asked whether to keep AC on"));
  if (STATE === "on-battery") L.push(log(outSince + min, "You", "You kept AC on", "Answered on Living room panel"));
  if (STATE === "retrying") L.push(log(outSince + 5 * min, "No answer", "No answer — turning AC off", "As set"), log(outSince + 6 * min, "Battery", "Couldn’t turn AC off", "The battery didn’t confirm it in 30 s"));
  if (STATE === "after") L.push(log(now - 18 * min, "Grid", "Power back", "Out 3 h 19 min · battery 62 %"), log(now - 13 * min, "Event", "backup_power_restored fired", "Grid steady for 5 min"),
    log(now - 13 * min, "Charging", "Charging started", "Battery 61 %"));
  L.sort((a, b) => Date.parse(a.at) - Date.parse(b.at));

  const P = {
    grid_undetectable: { severity: "critical", title: "Grid can’t be detected", detail: "Neither the grid device nor the reference device on the reserve line can be reached — the radio network is down — so outages can’t be noticed and nobody is asked when the power goes. Planned outages still turn AC on.", since: now - 40 * min },
    battery_unreachable: { severity: out ? "critical" : "warning", title: `Battery not reachable · last seen ${new Date((now - 8 * min) * 1000).toTimeString().slice(0, 5)}`, detail: out ? "The house is on the battery and Home Assistant can’t switch its AC. Answers can’t be carried out — use the battery’s own app or buttons." : "Home Assistant can’t switch its AC until it is back. Check the battery’s Wi-Fi and its app. Becomes Critical during an outage.", since: now - 8 * min },
    wont_last: { severity: "warning", title: "Battery won’t last the next planned outage", detail: "At the current 290 W it has about 2 h 10 min; the outage is 3 h 30 min.", since: now - 5 * min },
    ac_timeout_on: { severity: "warning", title: "Battery’s own AC timeout is on (30 min)", detail: "The battery turns AC off by itself when little is drawn for 30 min — it could do that during an outage, whatever you answered. Set AC timeout to Never on the battery.", since: now - 26 * hour },
    schedule_stale: { severity: "warning", title: "Schedule not updated for 3 h 15 min", detail: "energy.volyn.ua hasn’t answered since 12:05. The schedule read at 11:35 is still used. Trying every 30 min.", since: now - 195 * min },
    battery_hot: { severity: "warning", title: "Battery hot · 47 °C", detail: "Above 45 °C it stops charging and may limit what it gives. Give it air and keep it away from heaters.", since: now - 70 * min },
    battery_cold: { severity: "warning", title: "Battery too cold to charge · −2 °C", detail: "Below 0 °C it won’t take a charge. Charging starts again by itself when it warms up.", since: now - 8 * hour },
    charger_not_charging: { severity: "warning", title: "Charger outlet on, but the battery isn’t charging", detail: "The outlet has been on for 10 min and the battery takes 0 W. Check the cable and the battery’s AC charging setting.", since: now - 10 * min },
    outlet_turns_on: { severity: "info", title: "Charger outlet turns itself on after a power cut", detail: "Its power-on behaviour is Previous, not Off, so after an outage it may start charging before the grid is steady. Set it to Off.", since: now - 26 * hour },
    health_low: { severity: "info", title: "Battery health 78 %", detail: "Below 80 % it holds noticeably less. Times on this page already allow for it.", since: now - 18 * day },
    nobody_answered: { severity: "info", title: "Last outage: nobody answered, AC was turned off", detail: "At 09:07 the question went unanswered for 5 min, so AC turned off and Home Assistant went off with it. The power came back at 11:34. Clears itself after a day.", since: at(today, 9, 12) },
  };
  const keys = window.PREVIEW_PROBLEMS === "all" ? Object.keys(P) : window.PREVIEW_PROBLEMS === "none" ? []
    : { stale: ["schedule_stale", "ac_timeout_on", "nobody_answered"], retrying: ["battery_unreachable", "ac_timeout_on"], "on-battery": ["ac_timeout_on"], after: ["ac_timeout_on"], nothing: ["ac_timeout_on"] }[STATE] || ["ac_timeout_on", "nobody_answered"];
  P.readings_old = { severity: "warning", title: "The battery’s readings are 55 min old", detail: `EcoFlow’s cloud has sent nothing new since ${new Date((now - 55 * min) * 1000).toTimeString().slice(0, 5)}, so the level, the draw and the time left are from then. Opening the EcoFlow app usually gets it sending again. Clears by itself with the next reading.`, since: now - 40 * min };
  if (window.PREVIEW_OLD && !keys.includes("readings_old")) keys.unshift("readings_old");
  const problems = keys.map((k) => ({ key: k, ...P[k], since: iso(P[k].since) }));

  const level = { "on-battery": 76, after: 61, "asking-keep": 95, armed: 95, "asking-off": 95, retrying: 88, nothing: 93 }[STATE] ?? 93;
  const pin = ["later", "stale", "after"].includes(STATE) ? 600 : 0, pout = out ? (STATE === "on-battery" ? 175 : 180) : 0;
  const question = STATE === "asking-keep" ? { id: `keep-${now - 28}`, kind: "keep", title: "Power is out", message: "Keep the battery’s AC on?", asked_at: iso(now - 28), deadline: iso(now + 272), default: "off" }
    : STATE === "asking-off" ? { id: `off-${now - 50}`, kind: "off", title: "The planned outage didn’t come", message: "Turn AC off?", asked_at: iso(now - 50), deadline: iso(now + 550), default: "off" } : null;
  const state = { later: "standby", armed: "armed", "asking-keep": "asking_keep", "on-battery": "on_battery", over: "on_battery", "asking-off": "asking_off", retrying: "on_battery", after: "standby", nothing: "standby", stale: "standby", unconfigured: "standby" }[STATE];
  const data = {
    configured: STATE !== "unconfigured", state, state_since: iso(STATE === "armed" ? W[0] - 10 * min : STATE === "asking-off" ? W[0] - 10 * min : now - 2 * hour),
    question,
    quick_check: { on: true, grid: true, reference: true },
    reconnect_found: "button.delta_2_max_reconnect",
    drawing: STATE === "on-battery" ? DRAW_OUT : DRAW_IDLE,
    grid: { state: STATE === "unconfigured" || STATE === "restarted" ? "unknown" : out ? "lost" : "present", since: iso(out ? outSince : STATE === "after" ? now - 18 * min : at(today, 11, 34)), undetectable: false, outage: out, outage_since: out ? iso(outSince) : null },
    planned_window: STATE === "over" ? { start: OVER.start, end: OVER.end } : null,
    note: ["on-battery", "over"].includes(STATE) ? { started: iso(outSince), planned: true, decision: "keep", answered_by: "Living room panel" } : null,
    battery: { level, ac_on: ["armed", "asking-keep", "on-battery", "over", "asking-off", "retrying", "back-early"].includes(STATE), runtime_min: out ? (STATE === "on-battery" ? 260 : 365) : pin ? null : 350,
      power_in: pin, power_out: pout, battery_temp: STATE === "on-battery" ? 33 : 29, inverter_temp: out ? 41 : 31, health: 100, cycles: 20,
      time_to_full: pin ? (STATE === "after" ? 65 : 25) : null, time_left: null, max_charge: 95, min_discharge: 0, ac_timeout: "30", connection: STATE === "retrying" ? "offline" : "online",
      reachable: STATE !== "retrying", unreachable_since: STATE === "retrying" ? iso(now - 8 * min) : null, last_seen: iso(STATE === "retrying" ? now - 8 * min : now - 40),
      off_retrying: STATE === "retrying", off_retry_question_id: STATE === "retrying" && RETRY !== "after_restore" ? `${RETRY === "no_cut" ? "off" : "keep"}-${outSince}` : null,
      off_retry_reason: STATE === "retrying" ? RETRY : null,
      // window.PREVIEW_OLD: the battery's cloud has sent nothing for 55 min (9 Dec 2026).
      read_at: iso(window.PREVIEW_OLD ? now - 55 * min : now - 40), old: !!window.PREVIEW_OLD },
    charging: { entity: "switch.charger_outlet", outlet_on: pin > 0, commanding: false, last_commanded: "on", override: null, prev_level: level },
    next_window: next, windows_today: windowsToday, windows_tomorrow: windowsTomorrow,
    actual_today: STATE === "back-early" ? [{ start: iso(now - 75 * min), end: iso(now - 3 * min) }] : [],
    schedule: { use: true, ok: STATE !== "stale", fetched_at: iso(now - 15 * min), updated_at: iso(at(today, 14)), error: STATE === "stale" ? "energy.volyn.ua didn’t answer in 30 s" : null,
      stale: STATE === "stale", stale_since: STATE === "stale" ? iso(now - 195 * min) : null, last_good_at: iso(STATE === "stale" ? now - 225 * min : now - 15 * min), rows_found: 66, queues: ["2.1"] },
    problems, counts: { outages_today: out ? 2 : 1, outages_this_month: 6, hours_off_this_month: 14.5 }, log: L,
    test: {
      status: TEST, sent_at: TEST === "idle" ? null : iso(now - (TEST === "expired" ? 14 : 2) * min),
      answered_by: TEST === "answered" ? "Alex’s iPhone" : null, answer: TEST === "answered" ? "keep" : null,
      answered_at: TEST === "answered" ? iso(now - min) : null,
      ...(TEST === "cancelled" ? { reason: "A real question was asked" } : {}),
      ...(TEST === "waiting" ? { question_id: "test_1", deadline: iso(now + 8 * min) } : {}),
    },
    diagnostics: { ha_off_gap_min: 147, lines: ["Home Assistant was off 147 min"], started_at: iso(STATE === "restarted" ? now - 6 * min : at(today, 11, 34)), booted: true, clean_stop: false, last_seen: iso(at(today, 9, 12)) },
  };

  // ---- History: a made-up record of outages over 60 days, newest first in answers ------------------
  const ent = { grid: "binary_sensor.grid_power", ac: "switch.delta_2_max_ac_enabled", lvl: "sensor.delta_2_max_battery_level" };
  const recs = [];
  const add = (t0, mins, kind, extra = {}) => recs.push({ kind, started: t0, ended: t0 + mins * min, minutes_out: kind === "no_cut" ? 0 : mins, planned: kind !== "unplanned", ...extra });
  for (let k = 0; k < 60; k++) {
    const d0 = midnight(today - k * day + 3600);
    if (k === 0) { add(at(d0, 9, 7), 147, "planned", { decision: "off", ac_kept_on: false, approximate: true, level_at_start: 93, level_at_end: 92, planned_start: at(d0, 9) }); continue; }
    if (k === 1) { add(at(d0, 18), 210, "no_cut", { decision: "off" }); add(at(d0, 7, 58), 153, "planned", { decision: "keep", ac_kept_on: true, answered_by: "iPhone", level_at_start: 94, level_at_end: 70, planned_start: at(d0, 8) }); continue; }
    if (k === 2) { add(at(d0, 2, 14), 37, "unplanned", { approximate: true }); continue; }
    if (k === 5) { add(at(d0, 11), 210, "no_cut", { decision: "keep", ac_kept_on: true, answered_by: "Kitchen panel" }); continue; }
    if (k % 7 === 6) { add(at(d0, 6, 40), 35, "unplanned", { approximate: true }); continue; }
    add(at(d0, k % 2 ? 13 : 20) + 2 * min, 200 + (k % 4) * 6, "planned", { decision: k % 3 ? "keep" : "off", ac_kept_on: !!(k % 3), answered_by: "iPhone", level_at_start: 94, level_at_end: k % 3 ? 60 : 92, planned_start: at(d0, k % 2 ? 13 : 20) });
  }
  if (STATE === "after") add(now - 217 * min, 199, "planned", { decision: "keep", ac_kept_on: true, answered_by: "Living room panel", level_at_start: 95, level_at_end: 62, planned_start: now - 220 * min });
  const dayOf = (s) => new Date(s + "T00:00").getTime() / 1000;
  const bucket = (t, g) => { const d = new Date(t * 1000); d.setHours(0, 0, 0, 0); if (g === "week") d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); if (g === "month") d.setDate(1); return d.getTime() / 1000; };
  const nextB = (t, g) => { const d = new Date(t * 1000); if (g === "day") d.setDate(d.getDate() + 1); else if (g === "week") d.setDate(d.getDate() + 7); else d.setMonth(d.getMonth() + 1); return d.getTime() / 1000; };
  const levelAt = (t, list) => {
    // 94 % waiting, a drift of about 2 % a day, down during outages it ran the house, charged back after.
    let v = 94;
    for (const r of list) {
      if (r.kind === "no_cut" || r.started > t) continue;
      if (t < r.ended) return Math.max(5, (r.level_at_start ?? 94) - (((r.level_at_start ?? 94) - (r.level_at_end ?? 93)) * (t - r.started)) / (r.ended - r.started));
      if (t < r.ended + 2 * hour) return Math.min(95, (r.level_at_end ?? 93) + ((t - r.ended) / (2 * hour)) * (95 - (r.level_at_end ?? 93)));
    }
    return v - ((t % day) / day) * 2;
  };
  const history = (msg) => {
    const start = dayOf(msg.start), end = dayOf(msg.end) + day, g = msg.group || "day";
    const inR = recs.filter((r) => r.started >= start && r.started < end && r.started <= now);
    const real = inR.filter((r) => r.kind !== "no_cut");
    const bars = [];
    for (let b = bucket(start, g); b < end; b = nextB(b, g)) {
      const e = nextB(b, g), x = { start: iso(b), planned_min: 0, unplanned_min: 0, no_cut: 0 };
      for (const r of inR) {
        if (r.kind === "no_cut") { if (r.started >= b && r.started < e) x.no_cut++; continue; }
        const part = Math.max(0, Math.min(r.ended, e) - Math.max(r.started, b)) / 60;
        x[r.planned ? "planned_min" : "unplanned_min"] += Math.round(part);
      }
      bars.push(x);
    }
    const total = real.reduce((a, r) => a + r.minutes_out, 0);
    const longest = real.reduce((a, r) => (!a || r.minutes_out > a.minutes_out ? r : a), null);
    const answered = real.concat(inR.filter((r) => r.kind === "no_cut" && r.decision));
    const kept = answered.filter((r) => r.ac_kept_on).length;
    const gone = answered.filter((r) => !r.ac_kept_on);
    const days = Math.max(1, Math.ceil((Math.min(end, now) - start) / day));
    const pts = [];
    for (let t = start; t <= Math.min(end, now); t += 900) pts.push([t, Math.round(levelAt(t, recs) * 10) / 10]);
    const step = Math.max(1, Math.ceil(pts.length / 1500));
    return {
      range: [iso(start), iso(end)], group: g,
      outages: [...inR].sort((a, b) => b.started - a.started).map((r) => ({ kind: r.kind, started: iso(r.started), ended: iso(r.ended), minutes_out: r.minutes_out, planned: r.planned,
        ac_kept_on: !!r.ac_kept_on, answered_by: r.answered_by || null, decision: r.decision || null, approximate: !!r.approximate, level_at_start: r.level_at_start ?? null,
        level_at_end: r.level_at_end ?? null, battery_used: r.level_at_start != null ? r.level_at_start - r.level_at_end : null, planned_start: iso(r.planned_start) })),
      bars,
      log: L.filter((e) => Date.parse(e.at) / 1000 >= start && Date.parse(e.at) / 1000 < end),
      kpis: {
        outages: { count: real.length, planned: real.filter((r) => r.planned).length, unplanned: real.filter((r) => !r.planned).length },
        total_minutes: total, per_day_min: real.length ? Math.round(total / days) : null,
        no_cut: { count: inR.filter((r) => r.kind === "no_cut").length, dates: inR.filter((r) => r.kind === "no_cut").map((r) => iso(r.started)) },
        longest: longest ? { minutes: longest.minutes_out, started: iso(longest.started), ended: iso(longest.ended) } : null,
        ac_kept_on: answered.length ? { kept, total: answered.length, off_no_answer: gone.filter((r) => r.decision && !r.answered_by).length, off_by_you: gone.filter((r) => r.answered_by).length, already_off: gone.filter((r) => !r.decision).length } : null,
        from_battery_kwh: real.length ? Math.round(real.filter((r) => r.ac_kept_on).length * 0.42 * 100) / 100 : null,
        charged: { kwh: Math.round(real.length * 0.38 * 10) / 10, count: real.length, after_outage: Math.max(0, real.length - 2), top_up: Math.min(2, real.length), level: 0 },
        planned_vs_real_start_min: real.some((r) => r.planned_start) ? 5 : null,
      },
      battery: { level: pts.filter((_, i) => i % step === 0), grid_off: real.map((r) => ({ start: iso(r.started), end: iso(r.ended), planned: r.planned, ac_kept_on: !!r.ac_kept_on })) },
    };
  };

  const settings = {
    refresh_min: 30, near_checks: true, near_removed_every_min: 10, cloud_recheck: true, doubt_min: 10, timer_reset: false, timer_reset_min: 50, stale_hours: 3, lead_min: 10, keep_answer_min: 5, keep_answer: "off", off_wait_min: 30, off_answer_min: 10, off_answer: "off",
    steady_grid_min: 5, loss_debounce_s: 30, grid_voltage_threshold: 100, grid_undetectable_min: 5, startup_grace_min: 2,
    charge_start_below: 88, charge_stop_at: 95, topup_hours: 2, flaresolverr_url: "", back_ask: false, back_answer_min: 5, back_answer: "off", battery_hot_c: 45, battery_cold_c: 0, battery_health_pct: 80,
    command_verify_s: 30, command_tries: 3, city: "Луцьк", street: "Ковельська", house: "12", use_schedule: true,
    grid_entity: ent.grid, grid_voltage_entity: null, reference_entity: "switch.washing_machine_outlet", ac_entity: ent.ac, level_entity: ent.lvl, charger_entity: "switch.charger_outlet",
    battery_temp_entity: "sensor.delta_2_max_battery_temperature", inverter_temp_entity: "sensor.delta_2_max_inv_out_temperature", health_entity: "sensor.delta_2_max_state_of_health",
    cycles_entity: "sensor.delta_2_max_cycles", power_in_entity: "sensor.delta_2_max_total_in_power", power_out_entity: "sensor.delta_2_max_total_out_power",
    time_to_full_entity: null, time_left_entity: null, max_charge_entity: "number.delta_2_max_max_charge_level", min_discharge_entity: "number.delta_2_max_min_discharge_level",
    ac_timeout_entity: "select.delta_2_max_ac_timeout", connection_entity: "sensor.delta_2_max_status",
    phones: ["mobile_app_iphone_taras"], ask_ha: true, ask_keep: true, manage_charging: true, ...DRAW_SETTINGS, keep_after_min: 0, back_after_min: 5, off_ask: true, charge_wait_ac: true, charge_ac_kept: "anyway", quick_check: true, quick_on_draw: true, quick_every_s: 30, quick_draw_w: 30, ask_panels: true, panels: "all", phone_alert: "time_sensitive", capacity_wh: 2048,
  };
  if (STATE === "unconfigured") for (const k of Object.keys(settings)) if (k.endsWith("_entity")) settings[k] = null;
  const st = (id, name, state, attrs = {}) => [id, { entity_id: id, state, attributes: { friendly_name: name, ...attrs }, last_changed: iso(now - 3 * hour) }];
  const states = Object.fromEntries([
    st(ent.grid, "Grid Power", out ? "off" : "on"), st(ent.ac, "DELTA 2 Max AC Enabled", data.battery.ac_on ? "on" : "off"),
    st("switch.delta_2_max_ac_always_on", "DELTA 2 Max AC Always On", "off"), st("switch.delta_2_max_x_boost_enabled", "DELTA 2 Max X-Boost Enabled", "on"),
    st(ent.lvl, "DELTA 2 Max Battery Level", String(level), { unit_of_measurement: "%", device_class: "battery" }),
    st("sensor.delta_2_max_main_battery_level", "DELTA 2 Max Main Battery Level", String(level), { unit_of_measurement: "%", device_class: "battery" }),
    st("switch.charger_outlet", "Charger Outlet", pin ? "on" : "off"), st("switch.boiler_outlet", "Boiler Outlet", "on"),
    st("switch.washing_machine_outlet", "Washing Machine Outlet", out ? "on" : "on"),
    st("sensor.delta_2_max_total_out_power", "DELTA 2 Max Total Out Power", String(pout), { unit_of_measurement: "W", device_class: "power" }),
    st("sensor.delta_2_max_total_in_power", "DELTA 2 Max Total In Power", String(pin), { unit_of_measurement: "W", device_class: "power" }),
    st("sensor.delta_2_max_battery_temperature", "DELTA 2 Max Battery Temperature", "29", { unit_of_measurement: "°C", device_class: "temperature" }),
    st("sensor.delta_2_max_inv_out_temperature", "DELTA 2 Max Inv Out Temperature", "31", { unit_of_measurement: "°C", device_class: "temperature" }),
    st("sensor.delta_2_max_state_of_health", "DELTA 2 Max State of Health", "100", { unit_of_measurement: "%" }),
    st("sensor.delta_2_max_cycles", "DELTA 2 Max Cycles", "20"),
    st("number.delta_2_max_max_charge_level", "DELTA 2 Max Max Charge Level", "95", { unit_of_measurement: "%" }),
    st("number.delta_2_max_min_discharge_level", "DELTA 2 Max Min Discharge Level", "0", { unit_of_measurement: "%" }),
    st("select.delta_2_max_ac_timeout", "DELTA 2 Max AC Timeout", "30 min"), st("sensor.delta_2_max_status", "DELTA 2 Max Status", "online"),
  ]);
  const cands = {};
  const fits = { grid_entity: /^(switch|binary_sensor)\./, ac_entity: /^switch\./, charger_entity: /^switch\./, reference_entity: /^(switch|binary_sensor|sensor)\./, level_entity: /battery_level$/ };
  for (const k of Object.keys(settings).filter((x) => x.endsWith("_entity"))) {
    cands[k] = Object.values(states).filter((s) => (fits[k] || /^(sensor|number|select)\./).test(s.entity_id)).map((s) => ({ entity_id: s.entity_id, name: s.attributes.friendly_name })).sort((a, b) => a.name.localeCompare(b.name));
  }
  let linked = new Set();
  window.PREVIEW_DATA = data;
  window.PREVIEW_ANSWERS = {
    "backup_power/settings/get": () => ({ settings: JSON.parse(JSON.stringify(settings)), candidates: cands }),
    "backup_power/settings/save": (msg) => { Object.assign(settings, msg.settings); return { ok: true }; },
    "backup_power/history": history,
    "backup_power/find_queue": () => ({ ok: true, error: null, updated_at: iso(at(today, 14)), rows: [{ street: "Ковельська", houses: "2-40", queue: "2.1", day: "", windows: [] }], queues: ["2.1"],
      today: windowsToday, tomorrow: windowsTomorrow }),
    "backup_power/check_schedule": () => ({ ok: true, error: null, rows_found: 66 }),
    "backup_power/answer": () => ({ ok: true }),
    "backup_power/test_question": () => {
      if (data.question) throw { code: "question_open", message: "A real question is open — answer that first." };
      data.test = { status: "waiting", sent_at: iso(Math.floor(Date.now() / 1000)), answered_by: null, answer: null, answered_at: null,
        question_id: "test_2", deadline: iso(Math.floor(Date.now() / 1000) + 600) };
      return { ok: true, test: data.test };
    },
    "backup_power/test_question/cancel": () => { data.test = { status: "idle", sent_at: null, answered_by: null, answer: null, answered_at: null }; return { ok: true }; },
    "backup_power/links": () => ({ self: "backup_power", version: "0.1.3", modules: [{ domain: "nspanel_companion", state: "none", version: "0.81.2", needs: null, newer: null, facts: { at: null }, panels: 3, panel_devices: [{ id: "d1", name: "Living room" }, { id: "d2", name: "Kitchen" }, { id: "d3", name: "Bedroom upstairs corridor" }] }] }),
    "backup_power/link": (m) => { linked.add(m.domain); return { linked: m.domain }; },
    "backup_power/unlink": (m) => { linked.delete(m.domain); return { unlinked: m.domain }; },
  };
  window.PREVIEW_HASS = {
    states,
    entities: { [ent.ac]: { entity_id: ent.ac, device_id: "dev_battery" } },
    devices: { dev_battery: { id: "dev_battery", name: "DELTA 2 Max", name_by_user: null }, dev_phone: { id: "dev_phone", name: "iPhone Taras", name_by_user: null }, dev_pixel: { id: "dev_pixel", name: "Pixel Kitchen", name_by_user: null } },
    areas: Object.fromEntries(["Kitchen", "Living Room", "Bedroom", "Hallway", "Utility room"].map((n) => [n.toLowerCase().replace(/ /g, "_"), { area_id: n.toLowerCase().replace(/ /g, "_"), name: n }])),
    services: { notify: { mobile_app_iphone_taras: {}, mobile_app_pixel_kitchen: {} }, nspanel_companion: { notify: {} } },
    connection: { subscribeMessage: async (cb) => { window.__push = (patch) => cb({ ...data, ...(patch || {}) }); setTimeout(() => cb(data), 0); const keep = setInterval(() => cb(data), 15000); return () => clearInterval(keep); } },
    config: { time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone },
    callWS: async (msg) => { const a = window.PREVIEW_ANSWERS?.[msg.type]; return typeof a === "function" ? a(msg) : a ?? {}; },
  };
})();
