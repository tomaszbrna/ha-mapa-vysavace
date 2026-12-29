import base64, json, os, random
import lz4.block, pytest
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from custom_components.tuya_mapa_vysavace.const import DOMAIN
from custom_components.tuya_mapa_vysavace.diagnostics import async_get_config_entry_diagnostics
from custom_components.tuya_mapa_vysavace.vacuum_map import MapError, decode, draw, lz4_block, describe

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
    png = draw(m)
    if out := os.environ.get("OUT"):
        open(out, "wb").write(png)
    for bad in (b"\x00\x01", b"[]", b"{}", layout(width=5), layout(map="!!"), layout(resolution=0), layout(x_min=None), layout(width=float("inf"))):
        with pytest.raises(MapError):
            draw(decode(bad))
    decode(layout(area=None, chargeHandlePos=None), b"garbage")
    draw(decode(layout(area=[], chargeHandlePos=None)))
    assert "SOUKROME" not in str(describe(layout()))


def mock(aio, lay=None, status=200):
    aio.get(S + "/v1.0/token?grant_type=1", json={"success": True, "result": {"access_token": "t", "expire_time": 7200}})
    aio.get(S + "/v1.0/users/sweepers/file/dev/realtime-map", json={"success": True, "result": [{"map_type": 0, "map_url": LAY}, {"map_type": 1, "map_url": ROU}]})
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
    eid = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)[0].entity_id
    print(eid, hass.states.get(eid))
    assert hass.states.get(eid).attributes["pocet_mistnosti"] == 4
    client = await hass_client()
    resp = await client.get(f"/api/image_proxy/{eid}")
    assert resp.status == 200 and (await resp.read())[:4] == b"\x89PNG"
    calls = c.client.api_calls
    for _ in range(5):
        await c.async_refresh()
    assert c.client.api_calls == calls == 2 and c.update_interval.seconds == 600
    hass.states.async_set("vacuum.x", "cleaning")
    await c.async_refresh()
    assert c.update_interval.seconds == 20
    d = str(await async_get_config_entry_diagnostics(hass, entry))
    assert not any(s in d for s in ("TAJNE", "files.example", "SOUKROME"))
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
    assert d["ok"] is False and d["error"]
    assert "TAJNE" not in caplog.text and "files.example" not in caplog.text


@pytest.mark.parametrize("code,err", [(1004, "invalid_auth"), (28841105, "tuya")])
async def test_flow_errors(hass, aioclient_mock, code, err):
    aioclient_mock.get(S + "/v1.0/token?grant_type=1", json={"success": False, "code": code, "msg": "no"})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], DATA)
    assert r["errors"] == {"base": err}
