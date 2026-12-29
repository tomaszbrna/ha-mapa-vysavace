import base64, hashlib, hmac, json, os, random
from unittest.mock import patch
import lz4.block, pytest
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from custom_components.tuya_mapa_vysavace.const import DOMAIN
from custom_components.tuya_mapa_vysavace.diagnostics import async_get_config_entry_diagnostics
from custom_components.tuya_mapa_vysavace.vacuum_map import MapError, decode, draw, lz4_block, coverage, describe, new_part, room_at, room_command, room_names
from custom_components.tuya_mapa_vysavace.czech import understand

S = "https://openapi.tuyaeu.com"
LAY, ROU = "https://files.example/lay.bin?sig=TAJNE", "https://files.example/rou.bin?sig=TAJNE"
W, H = 180, 150
DATA = {"name": "Mapa vysavače", "server": S, "client_id": "id", "client_secret": "TAJNE", "device_id": "dev", "vacuum_entity": "vacuum.x"}


def cells():
    c = bytearray([127]) * (W * H)
    for room, (x0, y0, x1, y1) in enumerate([(20, 20, 90, 80), (90, 20, 150, 60), (90, 60, 150, 120), (20, 80, 90, 120)], 1):
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                edge = x in (x0, x1) or y in (y0, y1)
                door = (x == 90 and (35 < y < 47 or 88 < y < 100)) or (y == 80 and 45 < x < 60)
                c[y * W + x] = 0 if edge and not door else room
    return bytes(c)


def layout(**extra):
    d = {"width": W, "height": H, "resolution": 0.05, "x_min": -2.0, "y_min": -1.0,
         "map": base64.b64encode(lz4.block.compress(cells(), store_size=False)).decode(),
         "mapId": 1, "chargeHandlePos": [-800, 300],
         "area": [{"active": "forbid", "name": "SOUKROME", "vertexs": [[3500, 3000], [4500, 3000], [4500, 4000], [3500, 4000]]}]}
    return json.dumps({"data": d | extra, "infoType": 20002}).encode()


PATH = json.dumps({"data": {"posArray": [[-800, 300], [-500, 800], [2000, 1000], [4500, 1000], [4500, 1500], [2800, 1100], [1000, 1200], [600, 3500], [1500, 4300]]}}).encode()


def test_lz4():
    rnd = random.Random(1)
    for n in (1, 13, 400, 70000):
        for sample in (bytes(n), bytes(rnd.choices([0, 1, 2, 127], [1, 9, 5, 30], k=n)), rnd.randbytes(n), cells()):
            assert lz4_block(lz4.block.compress(sample, store_size=False), len(sample)) == sample
    for _ in range(3000):
        with pytest.raises(MapError):
            lz4_block(rnd.randbytes(rnd.randint(0, 60)), 5000)


def test_draw():
    m = decode(layout(), PATH)
    assert m.rooms == [1, 2, 3, 4] and len(m.path) == 9
    png = draw(m, {1: "Kuchyně", 2: "Předsíň", 3: "Ložnice", 4: "Žluťoučký"})
    if out := os.environ.get("OUT"):
        open(out, "wb").write(png)
    for bad in (b"\x00\x01", b"[]", b"{}", layout(width=5), layout(map="!!"), layout(resolution=0), layout(x_min=None), layout(width=float("inf"))):
        with pytest.raises(MapError):
            draw(decode(bad))
    decode(layout(area=None, chargeHandlePos=None), b"garbage")
    draw(decode(layout(area=[], chargeHandlePos=None)))
    assert "SOUKROME" not in str(describe(layout()))


def b36(t):
    d = "0123456789abcdefghijklmnopqrstuvwxyz"
    def one(n):
        return (one(n // 36) if n > 35 else "") + d[n % 36]
    return "+".join(one(ord(c)) for c in t)


ROOMS = base64.b64encode(json.dumps({"infoType": 21004, "data": {"autoAreaValue": [{"id": 1, "name": b36("Kuchyně")}, {"id": 2, "name": ""}]}}).encode()).decode()
STATUS = {"robot_state": "fullcharge", "battery": 87, "fan_mode": "auto", "water_mode": "mid", "comm_raw": ROOMS}
PROPS = S + "/v2.0/cloud/thing/dev/shadow/properties"


def test_names():
    assert room_names(ROOMS) == {1: "Kuchyně"}
    for bad in (None, "", "%%%", "e30=", base64.b64encode(b"[1]").decode()):
        assert room_names(bad) == {}


def mock(aio, lay=None, status=200):
    aio.get(S + "/v1.0/token?grant_type=1", json={"success": True, "result": {"access_token": "t", "expire_time": 7200}})
    aio.get(S + "/v1.0/users/sweepers/file/dev/realtime-map", json={"success": True, "result": [{"map_type": 0, "map_url": LAY}, {"map_type": 1, "map_url": ROU}]})
    aio.get(PROPS, json={"success": True, "result": {"properties": [{"code": k, "value": v} for k, v in STATUS.items()]}})
    aio.post(PROPS + "/issue", json={"success": True, "result": {}})
    aio.get(LAY, content=lay or layout(), status=status)
    aio.get(ROU, content=PATH)


async def test_flow_and_polling(hass, aioclient_mock, hass_client):
    mock(aioclient_mock)
    hass.states.async_set("vacuum.x", "docked")
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], DATA)
    await hass.async_block_till_done()
    assert r["type"] == "create_entry"
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    c = entry.runtime_data
    ids = {e.unique_id: e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    assert len(ids) == 11
    img, fan, vac = ids["dev_map"], ids["dev_fan_mode"], ids["dev_vacuum"]
    st = hass.states.get
    assert st(img).attributes["mistnosti"]["1"]["nazev"] == "Kuchyně"
    assert (st(vac).state, st(fan).state, st(ids["dev_battery"]).state, st(ids["dev_water_mode"]).state) == ("docked", "auto", "87", "mid")
    client = await hass_client()
    resp = await client.get(f"/api/image_proxy/{img}")
    assert resp.status == 200 and (await resp.read())[:4] == b"\x89PNG"
    calls = c.client.api_calls
    for _ in range(5):
        await c.async_refresh()
    assert c.client.api_calls == calls + 5 and c.update_interval.seconds == 300

    with patch("custom_components.tuya_mapa_vysavace.coordinator.asyncio.sleep"):
        async def do(domain, service, **data):
            await hass.services.async_call(domain, service, data, blocking=True)
            call = [x for x in aioclient_mock.mock_calls if x[0].upper() == "POST"][-1]
            body, h = call[2].decode(), call[3]
            path = "/v2.0/cloud/thing/dev/shadow/properties/issue"
            text = f"POST\n{hashlib.sha256(body.encode()).hexdigest()}\n\n{path}"
            assert h["sign"] == hmac.new(b"TAJNE", ("id" + "t" + h["t"] + h["nonce"] + text).encode(), hashlib.sha256).hexdigest().upper()
            return json.loads(json.loads(body)["properties"])
        assert await do("select", "select_option", entity_id=fan, option="strong") == {"fan_mode": "strong"}
        assert await do("vacuum", "start", entity_id=vac) == {"clean_switch": True}
        assert c.job.rooms == [1, 2, 3, 4] and st(ids["dev_resume"]).state == "unavailable"
        assert await do("vacuum", "pause", entity_id=vac) == {"pause_switch": True}
        assert await do("vacuum", "return_to_base", entity_id=vac) == {"charge_switch": True}
        def room_cmd(props):
            cmds = json.loads(base64.b64decode(props["comm_raw"]))["data"]["cmds"]
            return cmds[0]["data"]["mapId"], cmds[0]["data"]["segmentId"]
        for r in (1, 3):
            await hass.services.async_call("switch", "turn_on", {"entity_id": ids[f"dev_room_{r}"]}, blocking=True)
        assert st(ids["dev_room_3"]).state == "on"
        assert room_cmd(await do("button", "press", entity_id=ids["dev_clean_selected"])) == (1, [1, 3])
        assert st(ids["dev_room_3"]).state == "off"
        with pytest.raises(Exception, match="aspoň jednu"):
            await do("button", "press", entity_id=ids["dev_clean_selected"])
        assert room_cmd(await do("tuya_mapa_vysavace", "clean_rooms", entity_id=vac, rooms=[2, 4], fan_mode="strong")) == (1, [2, 4])
        posts = [json.loads(json.loads(x[2])["properties"]) for x in aioclient_mock.mock_calls if x[0].upper() == "POST"]
        assert posts[-2] == {"fan_mode": "strong"}
        reply = await hass.services.async_call("tuya_mapa_vysavace", "czech_command", {"entity_id": vac, "text": "kuchyň silně"}, blocking=True, return_response=True)
        assert reply[vac]["odpoved"] == "Jdu na to, uklidím: kuchyně. Sání silné."
        reply = await hass.services.async_call("tuya_mapa_vysavace", "czech_command", {"entity_id": vac, "text": "garáž"}, blocking=True, return_response=True)
        assert "Nerozuměl" in reply[vac]["odpoved"]
        er.async_get(hass).async_update_entity_options(vac, "vacuum", {"area_mapping": {"kuchyne": ["1"]}, "last_seen_segments": []})
        assert room_cmd(await do("vacuum", "clean_area", entity_id=vac, cleaning_area_id=["kuchyne"])) == (1, [1])
        STATUS["robot_state"] = "pause"
        aioclient_mock.clear_requests(); mock(aioclient_mock)
        await c.async_refresh()
        assert st(vac).state == "paused"
        before_posts = sum(x[0].upper() == "POST" for x in aioclient_mock.mock_calls)
        await do("vacuum", "start", entity_id=vac)
        posts = [json.loads(json.loads(x[2])["properties"]) for x in aioclient_mock.mock_calls if x[0].upper() == "POST"]
        assert posts[before_posts] == {"pause_switch": False} and {"clean_switch": True} not in posts
        STATUS["robot_state"] = "sweep"
        aioclient_mock.clear_requests(); mock(aioclient_mock)
        await c.async_refresh()
        assert st(vac).state == "cleaning" and c.update_interval.seconds == 20
        STATUS["robot_state"] = "fullcharge"

    before = c.data.map.png
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert {str(k) for k in r["data_schema"].schema} == {f"room_{i}" for i in (1, 2, 3, 4)}
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"room_1": "", "room_3": "Ložnice"})
    await hass.async_block_till_done()
    assert r["type"] == "create_entry" and c.data.map.png != before
    assert st(img).attributes["mistnosti"]["3"]["nazev"] == "Ložnice"
    assert st(img).attributes["mistnosti"]["1"]["nazev"] == "Kuchyně"
    d = str(await async_get_config_entry_diagnostics(hass, entry))
    assert not any(x in d for x in ("TAJNE", "files.example", "SOUKROME", "Kuchyně", "Ložnice"))
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("kw", [{"lay": b"\x02\x00\x01binary"}, {"status": 403}])
async def test_unreadable_keeps_diagnostics(hass, aioclient_mock, caplog, kw):
    mock(aioclient_mock, **kw)
    data = dict(DATA); data.pop("name")
    entry = MockConfigEntry(domain=DOMAIN, title="Mapa", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    d = await async_get_config_entry_diagnostics(hass, entry)
    assert d["part_errors"]["map"]
    assert "TAJNE" not in caplog.text and "files.example" not in caplog.text


@pytest.mark.parametrize("code,err", [(1004, "invalid_auth"), (28841105, "tuya")])
async def test_flow_errors(hass, aioclient_mock, code, err):
    aioclient_mock.get(S + "/v1.0/token?grant_type=1", json={"success": False, "code": code, "msg": "no"})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], DATA)
    assert r["errors"] == {"base": err}


def test_command_matches_app():
    """The same bytes as the phone app sent for rooms 2 and 6, but for the ids."""
    got = json.loads(base64.b64decode(room_command(77, [2, 6], 5)))
    assert got == {"dInfo": {"ts": "5", "userId": "0"}, "data": {"cmds": [{"data": {"cleanId": [-3], "extraAreas": [], "mapId": 77, "segmentId": [2, 6]}, "infoType": 21023}, {"data": {"mode": "reAppointClean"}, "infoType": 21005}], "mainCmds": [21005]}, "infoType": 30000}


NAMES = {1: "Obývací pokoj", 2: "Chodba", 3: "Dveře", 4: "Ložnice", 6: "Kuchyně", 8: "Kabely"}


@pytest.mark.parametrize("text,rooms,fan,everything", [
    ("kuchyň", [6], None, False),
    ("chodbu a obývací pokoj silný tah", [2, 1], "strong", False),
    ("v obýváku a v kuchyni potichu", [1, 6], "quiet", False),
    ("ložnici na maximum", [4], "max", False),
    ("loznici, chodbu a kuchyn", [4, 2, 6], None, False),
    ("celý byt naplno", [], "max", True),
    ("všechno", [], None, True),
    ("všechno kromě ložnice", [1, 2, 3, 6, 8], None, False),
    ("obývák bez kabelů", [1], None, False),
    ("koupelnu", [], None, False),
])
def test_czech(text, rooms, fan, everything):
    plan = understand(text, NAMES)
    assert (plan.rooms, plan.fan_mode, plan.everything) == (rooms, fan, everything)
    if rooms or everything:
        print(plan.answer(NAMES))


def snake(x0, y0, x1, y1):
    """A path over a room of the test map, given in cells."""
    pts, right = [], True
    for y in range(y0 + 3, y1 - 1, 5):
        pts += [(x0 + 3, y), (x1 - 3, y)] if right else [(x1 - 3, y), (x0 + 3, y)]
        right = not right
    return [[x * 50 - 2000, y * 50 - 1000] for x, y in pts]


R1, R2, HALF3 = snake(20, 20, 90, 80), snake(90, 20, 150, 60), snake(90, 60, 150, 85)


def test_coverage():
    m = decode(layout(), json.dumps({"data": {"posArray": R1 + R2 + HALF3}}).encode())
    done = coverage(m, m.path)
    assert done[1] > 0.85 and done[2] > 0.85 and 0.2 < done[3] < 0.6 and done[4] < 0.1
    assert room_at(m, m.path[-1]) == 3 and room_at(m, (9e9, 0)) is None
    assert coverage(m, []) == dict.fromkeys((1, 2, 3, 4), 0)
    assert new_part([1, 2, 3], [1, 2]) == [3] and new_part([5, 6], [1, 2]) == [5, 6]


@pytest.mark.parametrize("native", [True, False])
async def test_resume(hass, aioclient_mock, native):
    state = {"robot_state": "fullcharge", "path": R1 + [[0, 0]]}
    sent = []

    def cloud():
        STATUS["robot_state"] = state["robot_state"]
        aioclient_mock.clear_requests()
        mock(aioclient_mock)
        for m in list(aioclient_mock._mocks):
            if str(m._url).startswith("https://files.example/rou"):
                aioclient_mock._mocks.remove(m)
        aioclient_mock.get(ROU, content=json.dumps({"data": {"posArray": state["path"]}}).encode())

    async def setp(self, code, value):
        sent.append((code, value))
        if code == "comm_raw" or (code == "pause_switch" and value is False and native):
            state["robot_state"] = "selectroom"
        cloud()

    cloud()
    entry = MockConfigEntry(domain=DOMAIN, title="Mapa", data={k: v for k, v in DATA.items() if k != "name"})
    entry.add_to_hass(hass)
    mod = "custom_components.tuya_mapa_vysavace"
    with patch(f"{mod}.coordinator.asyncio.sleep"), patch(f"{mod}.api.TuyaMapClient.set_property", setp):
        assert await hass.config_entries.async_setup(entry.entry_id)
        c = entry.runtime_data
        reg = er.async_get(hass)
        btn = reg.async_get_entity_id("button", DOMAIN, "dev_resume")
        vac = reg.async_get_entity_id("vacuum", DOMAIN, "dev_vacuum")
        await hass.services.async_call(DOMAIN, "clean_rooms", {"entity_id": vac, "rooms": [1, 2, 3]}, blocking=True)
        # The old path still covers room 1, but it belongs to the cleaning before.
        assert c.remaining == [1, 2, 3] and hass.states.get(btn).state == "unavailable"
        state["path"] = R1 + R2 + HALF3
        state["robot_state"] = "fault"
        cloud()
        await c.async_refresh()
        await hass.async_block_till_done()
        assert hass.states.get(vac).state == "error"
        assert c.remaining == [3] and hass.states.get(btn).state != "unavailable"
        assert hass.states.get(btn).attributes["zbyva"] == ["Místnost 3"]
        # Freed by hand and carried to the dock, then Home Assistant restarted.
        state["robot_state"] = "chargring"
        cloud()
        await c.async_refresh()
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        c = entry.runtime_data
        assert c.remaining == [3] and hass.states.get(btn).state != "unavailable"
        sent.clear()
        await hass.services.async_call("button", "press", {"entity_id": btn}, blocking=True)
        await hass.async_block_till_done()
        assert sent[0] == ("pause_switch", False) and ("clean_switch", True) not in sent
        rooms = [json.loads(base64.b64decode(v))["data"]["cmds"][0]["data"]["segmentId"] for k, v in sent if k == "comm_raw"]
        assert rooms == ([] if native else [[3]])
        assert hass.states.get(vac).state == "cleaning" and hass.states.get(btn).state == "unavailable"
        assert await hass.config_entries.async_unload(entry.entry_id)
    STATUS["robot_state"] = "fullcharge"
