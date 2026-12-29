"""Constants."""

from datetime import timedelta

DOMAIN = "tuya_mapa_vysavace"

CONF_SERVER = "server"
CONF_VACUUM = "vacuum_entity"

DEFAULT_SERVER = "https://openapi.tuyaeu.com"
SERVERS = {
    "https://openapi.tuyaeu.com": "Central Europe",
    "https://openapi-weaz.tuyaeu.com": "Western Europe",
    "https://openapi.tuyaus.com": "Western America",
    "https://openapi-ueaz.tuyaus.com": "Eastern America",
    "https://openapi.tuyacn.com": "China",
    "https://openapi.tuyain.com": "India",
    "https://openapi-sg.iotbing.com": "Singapore",
}

ACTIVE_STATES = {"cleaning", "returning"}
# Tuya robot_state -> Home Assistant vacuum activity
ACTIVITIES = {
    "idle": "idle",
    "dormant": "idle",
    "pointing": "cleaning",
    "curpointing": "cleaning",
    "areaing": "cleaning",
    "totaling": "cleaning",
    "selectroom": "cleaning",
    "sweep": "cleaning",
    "mop": "cleaning",
    "remotectl": "cleaning",
    "pause": "paused",
    "tocharge": "returning",
    "chargring": "docked",
    "fullcharge": "docked",
    "dustcenterworking": "docked",
    "fault": "error",
}
FAN_MODES = ["quiet", "auto", "strong", "max", "mop"]
WATER_MODES = ["low", "mid", "high"]
MAX_ROOMS = 12
# A room counts as cleaned when this share of its floor lies along the driven path.
ROOM_DONE = 0.6
# The room where the vacuum stopped has to be cleaned nearly whole.
LAST_ROOM_DONE = 0.9
JOB_LIFETIME = 12 * 3600
INTERVAL_ACTIVE = timedelta(seconds=20)
INTERVAL_IDLE = timedelta(minutes=5)
# Map links are reused, because only asking for new links counts as a Tuya API call.
LINK_LIFETIME = 50 * 60
