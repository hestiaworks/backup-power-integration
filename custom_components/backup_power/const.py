"""Names and defaults for Backup power."""

DOMAIN = "backup_power"
VERSION = "0.3.0"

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
DEFAULT_STALE_HOURS = 3
DEFAULT_LEAD_MIN = 10  # AC on this long before a planned outage
DEFAULT_KEEP_ANSWER_MIN = 5  # time to answer "keep AC on?"
DEFAULT_KEEP_ANSWER = "off"
DEFAULT_ASK_KEEP = True  # off: the keep answer above applies at once, nobody is asked
DEFAULT_OFF_WAIT_MIN = 30  # wait with no cut before asking whether to turn AC off
DEFAULT_OFF_ANSWER_MIN = 10  # time to answer "turn AC off?"
DEFAULT_OFF_ANSWER = "off"
DEFAULT_STEADY_GRID_MIN = 5
DEFAULT_LOSS_DEBOUNCE_S = 30
DEFAULT_GRID_VOLTAGE_THRESHOLD = 100  # volts
DEFAULT_GRID_UNDETECTABLE_MIN = 5
DEFAULT_STARTUP_GRACE_MIN = 2

DEFAULT_CHARGE_START_BELOW = 88  # percent
DEFAULT_CHARGE_STOP_AT = 95  # percent
DEFAULT_TOPUP_HOURS = 2  # top up from this long before a planned outage
DEFAULT_AC_OFF_AFTER_RESTORE = False
DEFAULT_MANAGE_CHARGING = True  # off: the charger outlet is never switched by the module

DEFAULT_BATTERY_HOT_C = 45
DEFAULT_BATTERY_COLD_C = 0
DEFAULT_BATTERY_HEALTH_PCT = 80

DEFAULT_DRAWING_SHOW = True  # the What's drawing table on Now, during an outage
DEFAULT_DRAWING_MIN_W = 20  # devices drawing less fold into one line

DEFAULT_COMMAND_VERIFY_S = 30
DEFAULT_COMMAND_TRIES = 3

EVENT_RESTORED = "backup_power_restored"
EVENT_OUTAGE_STARTED = "backup_power_outage_started"

SEVERITIES = ("critical", "warning", "info")
