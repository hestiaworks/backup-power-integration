# Backup power

A Home Assistant integration for a house with a backup battery (a portable
power station that can run an air conditioner, or anything else on the reserve
line) and a grid that is switched off on a schedule.

It reads the planned outage schedule for your address from Volynoblenergo,
turns the battery's AC output on shortly before a planned outage, notices when
the grid really goes away and comes back, keeps the battery charged between two
levels, and remembers every outage. It adds a sidebar page, *Backup power*,
with the situation now, the history and the settings.

## What it does

- **Schedule.** It looks up the planned outages for your city, street and house
  on the Volynoblenergo site every 30 minutes. If the site cannot be reached or
  answers with something unexpected, the last good schedule is kept and the page
  says how old it is. A failed look-up is never taken as "no outages".
- **AC on before a planned outage.** Ten minutes before a planned window (change
  it in Settings), the battery's AC output is switched on, so the reserve line
  is live when the grid goes. It checks that the switch really changed and tries
  again if it did not.
- **Three questions.** The integration can ask you, on your phones, in Home
  Assistant and on NSPanel panels:
  - *Keep AC on?* when the power goes out while AC is on. You have 5 minutes.
    With no answer AC is turned off, and Home Assistant, which runs on the
    battery's AC, goes off with it.
  - *Turn AC off?* when a planned window passed without the grid going away (the
    outage was cancelled or shifted). You have 10 minutes after waiting 30
    minutes. With no answer, AC is turned off.
  - *Turn AC off?* when the power is back, if you switch that question on (see
    After the outage).
  Each of the three has the same settings: ask or not; when (minutes into the
  outage, minutes of steady grid, minutes past the planned start), which is when
  the question goes out or, not asking, when its answer applies; how long to wait
  for an answer; and what happens if nobody answers. Not asking about the power
  going, with "Turn AC off after 3 min", lets a shorter cut pass with AC as it
  was. "When the power goes" stays a danger zone: each change is confirmed first.
  The defaults, the waiting times and which places ask are all settings. If Home
  Assistant restarts while a question is open, it picks up where it was: a
  question whose time ran out meanwhile gets its default, the others carry on.
- **After the outage.** Once the grid has been steady for 5 minutes (its own
  setting, `back_after_min`; Charging's steady grid only decides charging), AC that the
  integration turned on for the outage can be turned off again (never with another
  planned window due within the hour; AC you turned on yourself is left alone).
  Under Settings › When the power comes back, as for when it goes: ask or not, how
  long to wait, and what happens if nobody answers. By default nobody is asked and
  AC is turned off.
- **Charging.** The charger outlet is switched on when the battery drops below a
  start level (88 % by default) and off at a stop level (95 %), and it tops the
  battery up for the two hours before a planned window.
- **History.** Every outage, planned or not: when it started and ended, how long
  it lasted, whether AC was kept on and who decided, and (if you add the battery
  details) how much battery it used. Pick 24 h, 7 d, 30 d or custom days.
- **Problems.** Each problem is shown on the page and is also a `binary_sensor`
  with device class `problem` and a `severity` attribute (`critical`, `warning`,
  `info`), for example the schedule being stale, the battery not answering or
  AC not turning off.

## Events

Two events go onto the Home Assistant event bus, for your own automations.

| Event | When | Data |
| --- | --- | --- |
| `backup_power_outage_started` | The grid went away | `started`, `planned` |
| `backup_power_restored` | The grid is back and steady | `started`, `ended`, `minutes_out`, `planned`, `ac_kept_on`, `answered_by`, `battery_used`, `approximate` |

For example, to tell the family when the power is back:

```yaml
automation:
  - alias: Power is back
    triggers:
      - trigger: event
        event_type: backup_power_restored
    actions:
      - action: notify.notify
        data:
          message: >-
            Power is back after {{ trigger.event.data.minutes_out }} minutes.
```

## Choosing the devices

Open *Backup power* in the sidebar, Settings, Devices. The devices are grouped
as Power line, Battery and Battery details (folded until you open it); the ⓘ
beside each one says what to pick and why.

- **Grid plug.** A device that is powered only from the grid: something on a
  circuit that goes dead when the grid goes (a Zigbee plug or a socket with
  voltage reporting works well). When it stops answering, that is the first sign
  of an outage. Do not pick anything on the battery's reserve line.
- **Reference** (optional). A device that stays on
  the battery during an outage, and is on the **same Zigbee network** as the grid
  plug. If the grid plug stops answering but this one still does, the power
  is really out. If neither answers, the Zigbee network itself is down and the
  integration assumes nothing. Without a reference device it cannot tell these
  two cases apart, so it is worth adding.
- **Grid voltage** (optional). A voltage sensor on the same circuit. Below 100 V
  the grid counts as gone.
- **AC output.** The switch that turns the battery's AC output on and off.
- **Level.** The battery's charge in percent.
- **Charger plug.** The switch that feeds the charger. It may be the same
  device as the grid plug.
- **Battery details** (optional). Temperatures, health, cycles, power in and
  out, time to full and time left, and so on. They enable the battery warnings
  (too hot, too cold, health below 80 %) and the "battery used" figure in the
  history.

Also fill in your city, street and house in Settings, and pick the phones that
should be asked. *Send a test question* under Who is asked sends the saved
phones, Home Assistant and panels a Keep on / Turn off question that switches
nothing: the first answer clears the other copies and shows on the page, and a
test nobody answers is cleared after 10 minutes. It can't be sent while a real
question is open.

### How quickly an outage is noticed

The grid is declared lost when the grid device has been unavailable for the
Zigbee2MQTT availability timeout (set in Zigbee2MQTT, for a mains-powered device
it is typically 10 minutes by default; lower it for the grid device if you want
a faster answer) plus a further 30 seconds of debounce. A voltage sensor reports
faster than a plug going quiet.

When the grid plug and the reference are both Zigbee2MQTT devices, there is a
faster check on top (Settings › Devices › Ask the grid plug directly, on by
default): while the battery's AC is on, Backup power asks both of them for
their state through Zigbee2MQTT every 30 seconds, and again at once while the
battery gives more than 30 W. The interval, the output threshold, and whether
the battery's output asks sooner at all are set there. If the
grid plug doesn't answer twice in a row and the reference does, the grid is
lost from the first unanswered ask, usually within half a minute of the cut.
If neither answers, the Zigbee network is down and the check counts for
nothing. The usual detection keeps working as above either way. Power is
considered back after the grid has been steady for 5 minutes.

## Charging and the battery's AC

After an outage, the battery's AC goes off and charging starts at the same
moment, once the grid has been steady (5 minutes by default). With **Start only
once the battery's AC is off** (`charge_wait_ac`, on by default), charging that
is due while AC is still on waits for AC to go off: while a "Turn AC off?"
question is waiting, it starts with the answer, or when nobody answers and AC
goes off. **If AC is kept on** (`charge_ac_kept`) decides what happens when
someone answered Keep AC on or turned AC on by hand: **Charge anyway** (the
default; fine with an ATS) or **Wait for AC off**. AC on for a planned outage
still to come never holds the top-up back. While charging waits, Now says so and
the log notes it once.

## What's drawing

The What's drawing tab. During an outage, while the battery's AC carries the
house, it shows what the battery is feeding: its total output, every device on the reserve line that is
on, and "not accounted for", the rest (ordinary sockets, chargers, a lamp on no
smart switch). Nothing to pick: a device counts as on the reserve line when it
stays reachable while the grid is off. Three minutes into an outage the list is
worked out and remembered, and each outage corrects it.

Every draw shows, however small. A device with its own power sensor shows what
it measures. One without (a TV, an LED strip, a valve switch) shows the figures
set for it on the tab's **Devices** view: a draw when on and one when off. A
Zigbee LED controller stays on its network with the light off, so it always
takes a little. A dimmable light's "when on" is at full brightness and counts
at the brightness it has now, plus its "when off". Figures can be set once for
a model (every Gledopto controller, say) and per device over that. With no
"when on" set, a draw learned in an outage stands in: the jump in the battery's
output when the device switched while the rest stayed put, scaled to full
brightness for a dimmed light. A device with no number at all isn't a row; it
is named under "not accounted for". Controllers of one model that are off show
as one row, opened with the arrow.

The same TV kept by several integrations (Google Cast, Android TV Remote,
Sony Bravia, DLNA) is one device: entries with the same name in the same room,
or with a network address in common, are joined. Any device can be hidden from
the tab (⋯ on its row, or the eye on Devices); its draw then stays in "not
accounted for". Zigbee2MQTT's own bridge is left out without asking.

Devices on plain sockets of the battery line (a fridge, routers, a camera) are
added by hand on Devices, each with watts or the energy from its label and a
room picked from Home Assistant's areas (or no area), and count as always on. With the grid on, the tab lists what the battery line draws
now and what would move to the battery if the power went.

## When the battery's readings go quiet

The battery's cloud sometimes stops sending for a while (EcoFlow's does until its
app is opened). While the battery gives or takes power its level and watts
change every few minutes, so when neither has changed for 10 min the page greys
the level out and says when it was read ("Read at 16:55, 55 min ago"), gives the
time left as an end time from that reading, and adds the reading's time to the
What's drawing count. "Battery won't last" stays quiet on such readings. During an
outage, readings 15 min old are a problem ("The battery's readings are 55 min
old", also the Readings old problem sensor); it clears with the next reading.
With the battery idle, numbers that stand still are normal and nothing is marked.

The time left is the battery's own figure, as it reports it. It drops for as long
as something big runs (a kettle), so "Battery won't last" shows only once it has
held for 5 minutes.

On the battery bar, the orange mark is where charging starts and the white one
where it stops; the line under the bar names both.

## When the schedule changes

If the provider takes a planned outage off the schedule after the battery's AC
was turned on for it, Backup power asks at once: "The planned outage was taken
off the schedule. Turn AC off?", with the same answer time and default as a
planned outage that didn't come. Put back on the schedule before anyone
answers, the question goes and the outage is waited for again.

The provider often changes plans minutes before an outage. With **Check more
often near a planned outage** (`near_checks`, on by default) the schedule is
also read 15, 10 and 5 minutes before each planned start and 5, 10 and 15
minutes after it. When an outage is taken off within 30 minutes of its start,
the schedule is read every `near_removed_every_min` minutes (10) until its old
end. When the power comes back after a cut, the schedule is read at once and
again 15 minutes later: the provider often corrects it after a cut that ended
early. The log says what each read changed: a new outage, one taken off, one
with a new end.

## When the site asks for a browser check

At times energy.volyn.ua puts the whole site behind Cloudflare's browser check:
a browser passes it unseen, but Home Assistant gets HTTP 403 and the last
schedule read is kept. Install the
[FlareSolverr](https://github.com/FlareSolverr/FlareSolverr) add-on and put its
address under Settings › Outage schedule › **FlareSolverr address** (the
add-on's hostname and port 8191, for example `http://<hostname>:8191`). Each read
still goes to the site directly first; only when the check answers, the same
read is made through FlareSolverr's browser. Now says "through FlareSolverr"
while that is so, and the log notes when it starts and ends.

## When the battery's readings are in doubt

The battery's cloud can report AC on or off wrongly for half an hour. When AC
reads off by itself while a planned outage is waited for, nothing is decided
on that reading until it holds. With **Ask the battery's cloud again when in
doubt** (`cloud_recheck`, on by default) Backup power presses the battery
integration's Reconnect button (picked as Cloud reconnect in Battery details,
or found on the AC switch's device) and trusts what comes back 90 seconds
later; it does the same just before asking "Turn AC off?". It presses at most
once every 15 minutes. Without it, an off reading is trusted after `doubt_min`
minutes (10). If AC reads on again in the meantime, the outage is still
Backup power's: a window taken off the schedule meanwhile asks "Turn AC off?".
A window closed because AC was already off still gets a row in Outages.

**Restart the battery's AC timer while waiting** (`timer_reset`, off by
default): with the grid on, AC carries nothing, so the battery's own AC
timeout can switch it off before the outage comes. When on, Backup power
switches AC off and on again every `timer_reset_min` minutes (50) while it
waits for a planned outage, and only while the grid is on. Keep it shorter
than the battery's AC timeout.

## The log

Now shows today's log, History the log of the picked period, a heading per
day. "What mattered" (the default) leaves out schedule reads and fired events;
"Everything" shows them. AC switched by anything else (the battery's app, its
own AC timeout, by hand, or its cloud reporting late) is logged as "not by
Backup power". When AC reads off while a planned outage is being waited
for, Backup power never switches it back on, but it keeps waiting for the
outage: the battery's cloud can report AC wrongly for half an hour. If AC still
reads off when "Turn AC off?" would be asked, there is nothing to ask and the
outage is closed quietly. Four or more of the same thing in a row fold into one
line with Show each. Now shows at most 10 lines; "Whole day in History" opens
the rest.

## Settings switches

- **Ask whether to keep AC on** (`ask_keep`) turns the questions above on or
  off. Off means the defaults are used without asking anyone.
- **Manage charging** (`manage_charging`) lets the integration switch the charger
  outlet. Turn it off if something else charges the battery.

If you already have an automation that charges the battery only while the grid
is up (a "grid-gated charger"), turn it off once this integration manages
charging, or the two will fight over the same outlet.

## Services

| Service | What it does |
| --- | --- |
| `backup_power.answer` | Answer an open question (`keep` or `off`) (admin) |
| `backup_power.check_schedule` | Fetch the schedule now (admin) |
| `backup_power.link` / `unlink` | Link or unlink another module (admin) |

All four refuse a non-admin user. Automations (which call
with no user) and admins may call them.

## Install

In Home Assistant's Marketplace (HACS), add
`hestiaworks/backup-power-integration` as a custom repository of type
*Integration*, install *Backup power*, restart, then add the integration under
Settings → Devices & services. There is nothing to fill in; open *Backup power*
in the sidebar and set the devices, your address and your phones there.

## Development

```sh
python -m pytest -q
```
