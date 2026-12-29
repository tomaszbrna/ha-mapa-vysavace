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
INTERVAL_ACTIVE = timedelta(seconds=20)
INTERVAL_IDLE = timedelta(minutes=10)
# Map links are reused, because only asking for new links counts as a Tuya API call.
LINK_LIFETIME = 50 * 60
