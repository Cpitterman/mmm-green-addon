"""Manage My Mikvah link for Home Assistant (add-on).

What it does, in plain words:
- Pairs this Green with one mikvah on the platform: it asks the
  platform for a short code and shows it on this add-on's page; the
  installer types the code on the mikvah's page; the platform then
  gives this Green its own key, which is kept here only (/data).
- Calls out to the platform and stays connected (nothing is opened at
  the mikvah). Tells the platform what lights, switches, thermostats,
  locks and sensors this Home Assistant has, and when they change.
- Makes the platform's wishes true: each light on or off, each
  thermostat's temperature, each lock locked or unlocked. The platform
  always sends the whole list, so after any outage the Green just
  catches up to the latest.
- If the internet drops, Home Assistant keeps running the building on
  its own; this add-on keeps trying to reconnect.

Home Assistant's own key (SUPERVISOR_TOKEN) never leaves this Green.
This file contains no keys, passwords, customer names or addresses.
"""

import asyncio
import json
import os
import time

import aiohttp
from aiohttp import web

VERSION = "0.1.0"
DATA = os.environ.get("MMM_DATA", "/data")
LINK_FILE = os.path.join(DATA, "link.json")
OPTIONS_FILE = os.path.join(DATA, "options.json")
HA_WS = os.environ.get("MMM_HA_WS", "ws://supervisor/core/websocket")
HA_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")

USEFUL_DOMAINS = {
    "light", "switch", "fan", "input_boolean", "lock", "climate",
    "sensor", "binary_sensor", "alarm_control_panel",
}
SENSOR_CLASSES = {"temperature", "humidity", "moisture", "water"}
BINARY_CLASSES = {"door", "window", "opening", "motion", "occupancy", "moisture", "safety", "smoke", "gas"}
SENSOR_EVERY = 60  # seconds: a reading is sent at most once a minute
FULL_EVERY = 6 * 3600  # the whole list again (check-in) every 6 hours


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


def read_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, value):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(value, f)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except Exception:
        pass


class Status:
    """What the add-on's own page shows."""

    def __init__(self):
        self.mode = "starting"  # starting | pairing | connecting | connected | offline
        self.code = None
        self.detail = ""
        self.entities = 0
        self.ha_version = ""


STATUS = Status()


def useful(state):
    entity_id = state.get("entity_id", "")
    domain = entity_id.split(".")[0]
    if domain not in USEFUL_DOMAINS:
        return False
    attrs = state.get("attributes") or {}
    if domain == "sensor":
        unit = str(attrs.get("unit_of_measurement") or "")
        return attrs.get("device_class") in SENSOR_CLASSES or unit in ("°F", "°C")
    if domain == "binary_sensor":
        return attrs.get("device_class") in BINARY_CLASSES
    return True


def entity_of(state):
    attrs = state.get("attributes") or {}
    out = {
        "entityId": state.get("entity_id"),
        "name": str(attrs.get("friendly_name") or "")[:80],
        "state": str(state.get("state")),
    }
    if attrs.get("unit_of_measurement"):
        out["unit"] = str(attrs["unit_of_measurement"])[:8]
    if attrs.get("device_class"):
        out["deviceClass"] = str(attrs["device_class"])[:20]
    if state.get("entity_id", "").startswith("climate."):
        for k_in, k_out in (("temperature", "temperature"), ("current_temperature", "currentTemperature")):
            v = attrs.get(k_in)
            if isinstance(v, (int, float)):
                out[k_out] = v
        out["hvacMode"] = str(state.get("state"))
    return out


class HomeAssistant:
    """Home Assistant's own WebSocket API, on this Green only."""

    def __init__(self, session):
        self.session = session
        self.ws = None
        self.next_id = 1
        self.waiting = {}
        self.states = {}
        self.listeners = []
        self.version = ""
        self.reader = None
        self.config = {}

    async def connect(self):
        self.ws = await self.session.ws_connect(HA_WS, heartbeat=30)
        msg = await self.ws.receive_json()  # auth_required
        self.version = msg.get("ha_version", "")
        await self.ws.send_json({"type": "auth", "access_token": HA_TOKEN})
        msg = await self.ws.receive_json()
        if msg.get("type") != "auth_ok":
            raise RuntimeError("Home Assistant refused the add-on's sign-in")
        self.reader = asyncio.create_task(self._reader())
        cfg = await self.call({"type": "get_config"}) or {}
        self.config = {
            "timeZone": str(cfg.get("time_zone") or ""),
            "latitude": cfg.get("latitude"), "longitude": cfg.get("longitude"),
            "unitSystem": "F" if (cfg.get("unit_system") or {}).get("temperature") == "°F" else "C",
            # Only whether the Jewish Calendar is set up, nothing else.
            "components": [c for c in (cfg.get("components") or []) if c == "jewish_calendar"],
        }
        for s in await self.call({"type": "get_states"}):
            self.states[s["entity_id"]] = s
        await self.call({"type": "subscribe_events", "event_type": "state_changed"})
        STATUS.ha_version = self.version

    async def _reader(self):
        async for m in self.ws:
            if m.type != aiohttp.WSMsgType.TEXT:
                continue
            data = json.loads(m.data)
            if data.get("type") == "result":
                fut = self.waiting.pop(data.get("id"), None)
                if fut and not fut.done():
                    if data.get("success"):
                        fut.set_result(data.get("result"))
                    else:
                        fut.set_exception(RuntimeError(str((data.get("error") or {}).get("message", "failed"))))
            elif data.get("type") == "event":
                ev = (data.get("event") or {}).get("data") or {}
                new = ev.get("new_state")
                if new:
                    self.states[new["entity_id"]] = new
                    for fn in self.listeners:
                        fn(new)
                elif ev.get("entity_id"):
                    self.states.pop(ev["entity_id"], None)
        raise ConnectionError("Home Assistant connection closed")

    async def call(self, payload):
        i = self.next_id
        self.next_id += 1
        fut = asyncio.get_running_loop().create_future()
        self.waiting[i] = fut
        await self.ws.send_json({**payload, "id": i})
        return await asyncio.wait_for(fut, 30)

    async def service(self, domain, service, entity_id, **data):
        await self.call({
            "type": "call_service", "domain": domain, "service": service,
            "target": {"entity_id": entity_id}, "service_data": data,
        })

    def useful_entities(self):
        return [entity_of(s) for s in self.states.values() if useful(s)]

    async def apply(self, item):
        """Make one wish true. Returns None, or a short reason it failed."""
        eid = item.get("entityId", "")
        domain = eid.split(".")[0]
        cur = self.states.get(eid)
        if not cur:
            return "not found"
        state = cur.get("state")
        if state in ("unavailable", "unknown"):
            return "not responding"
        try:
            if domain in ("light", "switch", "fan", "input_boolean") and "on" in item:
                want = "on" if item["on"] else "off"
                if state != want:
                    await self.service("homeassistant", "turn_" + want, eid)
            elif domain == "climate":
                attrs = cur.get("attributes") or {}
                if item.get("on") is False and state != "off":
                    await self.service("climate", "turn_off", eid)
                elif item.get("on") is True and state == "off":
                    await self.service("climate", "turn_on", eid)
                t = item.get("temperature")
                if isinstance(t, (int, float)) and attrs.get("temperature") != t and item.get("on") is not False:
                    await self.service("climate", "set_temperature", eid, temperature=t)
            elif domain == "lock" and item.get("lock") in ("locked", "unlocked"):
                if state != item["lock"]:
                    await self.service("lock", "lock" if item["lock"] == "locked" else "unlock", eid)
            return None
        except Exception as e:  # keep going with the rest
            return str(e)[:80]


class Link:
    """The connection to the platform."""

    def __init__(self, session, ha):
        self.session = session
        self.ha = ha
        self.options = read_json(OPTIONS_FILE, {})
        self.platform = str(self.options.get("platform") or "https://managemymikvah.com").rstrip("/")
        self.ws = None
        self.queue = {}
        self.last_sent = {}
        ha.listeners.append(self.on_state)

    def saved(self):
        link = read_json(LINK_FILE, {})
        if link.get("platform") != self.platform or not link.get("key"):
            return None
        return link

    async def pair(self):
        """Get a code, show it, wait for the installer to type it."""
        while True:
            STATUS.mode, STATUS.code, STATUS.detail = "pairing", None, "Getting a pairing code…"
            try:
                async with self.session.post(self.platform + "/__green/pair/start",
                                             json={"name": "Home Assistant Green", "haVersion": self.ha.version}) as r:
                    start = await r.json()
                if "code" not in start:
                    STATUS.detail = start.get("error", "The platform didn't give a code. Trying again.")
                    await asyncio.sleep(30)
                    continue
                STATUS.code = start["code"]
                STATUS.detail = "Type this code on the mikvah's page in Manage My Mikvah."
                log("Pairing code is on the add-on page")
                deadline = time.time() + start.get("expiresInSec", 900)
                while time.time() < deadline:
                    await asyncio.sleep(3)
                    async with self.session.post(self.platform + "/__green/pair/poll",
                                                 json={"pairId": start["pairId"], "pollSecret": start["pollSecret"]}) as r:
                        res = await r.json()
                    if res.get("key"):
                        write_json(LINK_FILE, {"platform": self.platform, "siteId": res["siteId"], "key": res["key"]})
                        STATUS.code = None
                        log("Paired")
                        return
                    if res.get("expired") or r.status in (404, 410):
                        break
            except Exception as e:
                STATUS.detail = "Can't reach the platform yet. Trying again."
                log(f"Pairing: {e}")
                await asyncio.sleep(10)

    def on_state(self, state):
        if not useful(state):
            return
        eid = state["entity_id"]
        self.queue[eid] = entity_of(state)

    async def flush_loop(self):
        """Send changes: lights, locks and thermostats right away,
        readings at most once a minute each."""
        while True:
            await asyncio.sleep(1)
            if not self.ws or self.ws.closed or not self.queue:
                continue
            now = time.time()
            for eid in list(self.queue):
                ent = self.queue[eid]
                is_reading = eid.startswith("sensor.")
                if is_reading and now - self.last_sent.get(eid, 0) < SENSOR_EVERY:
                    continue
                self.queue.pop(eid, None)
                self.last_sent[eid] = now
                try:
                    await self.ws.send_json({"type": "state", "entity": ent})
                except Exception:
                    self.queue[eid] = ent
                    break

    async def run_once(self, link):
        STATUS.mode, STATUS.detail = "connecting", "Connecting to the platform…"
        url = self.platform.replace("https://", "wss://").replace("http://", "ws://") + "/__green/link"
        async with self.session.ws_connect(url, headers={"Authorization": "Bearer " + link["key"]},
                                           autoping=False, receive_timeout=None) as ws:
            self.ws = ws
            STATUS.mode, STATUS.detail = "connected", "Connected to Manage My Mikvah."
            log("Connected to the platform")
            await ws.send_json({"type": "hello", "addonVersion": VERSION, "haVersion": self.ha.version,
                                "config": self.ha.config})
            ents = self.ha.useful_entities()
            STATUS.entities = len(ents)
            await ws.send_json({"type": "entities", "entities": ents})
            last_full = time.time()

            async def pinger():
                nonlocal last_full
                while not ws.closed:
                    await asyncio.sleep(30)
                    await ws.send_str('{"type":"ping"}')
                    if time.time() - last_full > FULL_EVERY:
                        last_full = time.time()
                        await ws.send_json({"type": "entities", "entities": self.ha.useful_entities()})

            ping = asyncio.create_task(pinger())
            try:
                async for m in ws:
                    if m.type != aiohttp.WSMsgType.TEXT:
                        continue
                    data = json.loads(m.data)
                    if data.get("type") == "desired":
                        failed = []
                        for item in data.get("items") or []:
                            why = await self.ha.apply(item)
                            if why:
                                failed.append({"entityId": item.get("entityId"), "why": why})
                        await ws.send_json({"type": "applied", "id": data.get("id"), "failed": failed})
                        if failed:
                            log(f"Couldn't set {len(failed)} device(s)")
            finally:
                ping.cancel()
                self.ws = None
        return ws.close_code

    async def run(self):
        backoff = 5
        while True:
            link = self.saved()
            if not link:
                await self.pair()
                continue
            try:
                code = await self.run_once(link)
                if code in (4001,):
                    # Cut off by the installer: forget the key, pair again.
                    log("This Green was cut off from the platform")
                    os.remove(LINK_FILE)
                    continue
                backoff = 5
            except aiohttp.WSServerHandshakeError as e:
                if e.status == 401:
                    log("The platform doesn't know this Green's key any more; pairing again")
                    try:
                        os.remove(LINK_FILE)
                    except FileNotFoundError:
                        pass
                    continue
                log(f"Platform: {e.status}")
            except Exception as e:
                log(f"Platform connection: {e}")
            STATUS.mode, STATUS.detail = "offline", "Can't reach the platform. The building keeps running; trying again."
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)


PAGE = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<meta http-equiv=refresh content=5><title>Manage My Mikvah</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;margin:0;background:#f3f6fb;color:#0b1b33}}main{{max-width:520px;margin:40px auto;padding:24px;background:#fff;border-radius:20px;box-shadow:0 4px 18px #0b1b3314}}
h1{{font-size:22px;margin:0 0 6px}}.code{{font:800 44px/1.1 ui-monospace,monospace;letter-spacing:4px;margin:18px 0;color:#0049b7}}.dot{{display:inline-block;width:10px;height:10px;border-radius:5px;margin-right:6px;background:{color}}}p{{margin:6px 0}}small{{color:#5b6b82}}</style></head>
<body><main><h1>Manage My Mikvah</h1><p><span class=dot></span><b>{title}</b></p>{code}<p>{detail}</p>
<p><small>{extra}</small></p><p><small>Add-on {version} · Home Assistant {ha}</small></p></main></body></html>"""


async def page(request):
    peer = request.remote or ""
    if peer not in ("172.30.32.2", "127.0.0.1"):  # Home Assistant's own ingress only
        return web.Response(status=403, text="Open this from Home Assistant.")
    titles = {"pairing": "Waiting to be paired", "connecting": "Connecting…", "connected": "Connected",
              "offline": "Offline", "starting": "Starting…"}
    colors = {"connected": "#16a34a", "offline": "#d97706", "pairing": "#0068d9"}
    code = f'<div class=code>{STATUS.code}</div>' if STATUS.code else ""
    extra = f"{STATUS.entities} devices and sensors shared with the platform." if STATUS.mode == "connected" else ""
    html = PAGE.format(title=titles.get(STATUS.mode, STATUS.mode), code=code, detail=STATUS.detail, extra=extra,
                       version=VERSION, ha=STATUS.ha_version or "?", color=colors.get(STATUS.mode, "#8a99ad"))
    return web.Response(text=html, content_type="text/html")


async def main():
    app = web.Application()
    app.router.add_get("/", page)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("MMM_PORT", "8099"))).start()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=20)) as session:
        while True:
            try:
                ha = HomeAssistant(session)
                await ha.connect()
                log(f"Connected to Home Assistant {ha.version}")
                link = Link(session, ha)
                tasks = [asyncio.create_task(link.run()), asyncio.create_task(link.flush_loop()), ha.reader]
                done, rest = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for t in rest:
                    t.cancel()
                if link.ws is not None and not link.ws.closed:
                    await link.ws.close()
                for t in done:
                    t.result()
            except Exception as e:
                STATUS.mode, STATUS.detail = "starting", "Waiting for Home Assistant…"
                log(f"Home Assistant: {e}")
                await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(main())
