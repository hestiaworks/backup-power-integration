"""Names and defaults for Backup power."""

DOMAIN = "backup_power"
VERSION = "0.5.3"

# The sidebar page.
PAGE_COMPONENT = "backup-power-page"
PAGE_URL_PATH = "backup-power"
PAGE_MODULE_URL = f"/{DOMAIN}/frontend/backup-power-page.js?v={VERSION}"

# Volyn oblenergo outage schedule.
BASE_URL = "https://energy.volyn.ua/spozhyvacham/perervy-u-elektropostachanni/hrafik-vidkliuchen/"
SEARCH_URL = BASE_URL + "pagephp.php"
FIELD_DATE = "formGpvDate"
FIELD_CITY = "formCity"
FIELD_STREET = "formStreet"
FIELD_SEARCH = "searchForm"
SEARCH_FORM_VALUE = "searchFromForm"

# Address defaults are empty on purpose: the owner enters them on the page.
DEFAULT_CITY = ""
DEFAULT_STREET = ""
DEFAULT_HOUSE = ""

DEFAULT_REFRESH_MIN = 30
DEFAULT_NEAR_CHECKS = True  # also read the schedule 15/10/5 min before and 5/10/15 min after a planned start
DEFAULT_NEAR_REMOVED_EVERY_MIN = 10  # taken off near its start: read this often until its old end
DEFAULT_STALE_HOURS = 3
DEFAULT_LEAD_MIN = 10  # AC on this long before a planned outage
DEFAULT_KEEP_ANSWER_MIN = 5  # time to answer "keep AC on?"
DEFAULT_KEEP_ANSWER = "off"
DEFAULT_ASK_KEEP = True  # off: the keep answer above applies at once, nobody is asked
DEFAULT_OFF_WAIT_MIN = 30  # wait with no cut before asking whether to turn AC off
DEFAULT_OFF_ANSWER_MIN = 10  # time to answer "turn AC off?"
DEFAULT_OFF_ANSWER = "off"
DEFAULT_STEADY_GRID_MIN = 5
DEFAULT_BACK_AFTER_MIN = 5  # when the power comes back: steady grid this long, then AC is decided
DEFAULT_KEEP_AFTER_MIN = 0  # when the power goes: asked (or acted) this long into the outage
DEFAULT_OFF_ASK = True  # when a planned outage doesn't come: ask whether to turn AC off
DEFAULT_LOSS_DEBOUNCE_S = 30
DEFAULT_GRID_VOLTAGE_THRESHOLD = 100  # volts
DEFAULT_GRID_UNDETECTABLE_MIN = 5
DEFAULT_STARTUP_GRACE_MIN = 2

DEFAULT_CHARGE_START_BELOW = 88  # percent
DEFAULT_CHARGE_STOP_AT = 95  # percent
DEFAULT_CHARGE_WAIT_AC = True  # charging waits for the battery's AC to go off (coordinator.charge_hold)
DEFAULT_CHARGE_AC_KEPT = "anyway"  # AC kept on by an answer or by hand: charge anyway | wait
DEFAULT_TOPUP_HOURS = 2  # top up from this long before a planned outage
DEFAULT_FLARESOLVERR_URL = ""  # a FlareSolverr add-on, used only when the site answers with a Cloudflare check
DEFAULT_BACK_ASK = False  # when the power comes back: off, the answer below applies once the grid is steady
DEFAULT_BACK_ANSWER_MIN = 5  # time to answer "power is back, turn AC off?"
DEFAULT_BACK_ANSWER = "off"  # only AC the module turned on for the outage
DEFAULT_MANAGE_CHARGING = True  # off: the charger outlet is never switched by the module

DEFAULT_BATTERY_HOT_C = 45
DEFAULT_BATTERY_COLD_C = 0
DEFAULT_BATTERY_HEALTH_PCT = 80


DEFAULT_QUICK_CHECK = True  # ask the grid plug directly through Zigbee2MQTT (quickcheck.py)
DEFAULT_QUICK_EVERY_S = 30  # while the battery's AC is on
DEFAULT_QUICK_ON_DRAW = True  # off: only the regular asks, the battery's output never asks sooner
DEFAULT_QUICK_DRAW_W = 30  # the battery giving more than this: ask at once

DEFAULT_CLOUD_RECHECK = True  # in doubt, press the battery integration's Reconnect for a fresh reading
DEFAULT_DOUBT_MIN = 10  # without a recheck, AC reading off by itself is trusted after this
DEFAULT_TIMER_RESET = False  # switch AC off and on while a cut is waited for: its own timeout starts over
DEFAULT_TIMER_RESET_MIN = 50

DEFAULT_COMMAND_VERIFY_S = 30
DEFAULT_COMMAND_TRIES = 3

EVENT_RESTORED = "backup_power_restored"
EVENT_OUTAGE_STARTED = "backup_power_outage_started"

SEVERITIES = ("critical", "warning", "info")
