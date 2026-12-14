"""Lokal netværksmåler til hjemmenettet (Windows).

Kør:  python netcheck.py
Åbner http://127.0.0.1:8765 i browseren. Kun standardbiblioteket bruges,
intet installeres, og alle målinger gemmes lokalt i ./data.

Værktøjet læser og måler kun. Det ændrer intet på router eller enheder.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STATIC = ROOT / "static"
ROOMS_FILE = DATA / "rooms.json"
SETTINGS_FILE = DATA / "settings.json"
HOST, PORT = "127.0.0.1", 8765
INTERNET_HOST = "1.1.1.1"
CF_DOWN = "https://speed.cloudflare.com/__down?bytes={n}"
CF_UP = "https://speed.cloudflare.com/__up"
# Cloudflare rejects Python's default User-Agent (error 1010), so name the app.
UA = {"User-Agent": "netcheck/1.0 (home network meter)"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_lock = threading.Lock()
DEFAULT_SETTINGS = {"plan_name": "Waoo Fiber Extra 1000/1000", "plan_down_mbps": 1000.0, "plan_up_mbps": 1000.0}


# ---------------------------------------------------------------- helpers

def run(cmd: list[str], timeout: float = 20) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return ""
    raw = out.stdout or b""
    for enc in ("utf-8", "cp850", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path: Path, value: Any) -> None:
    DATA.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------- WiFi

def wifi() -> dict[str, Any]:
    out = run(["netsh", "wlan", "show", "interfaces"])
    if "location" in out.lower() and "SSID" not in out:
        return {
            "error": "Windows kræver at Placering (Location) er slået til, før WiFi-signal kan læses.",
            "hint": "Åbn Indstillinger > Privatliv og sikkerhed > Placering og slå 'Lad apps få adgang til din placering' til (også for skrivebordsapps). Genindlæs derefter siden.",
            "fix_uri": "ms-settings:privacy-location",
        }
    fields: dict[str, str] = {}
    for line in out.splitlines():
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip().lower()
        if key and key not in fields:
            fields[key] = val.strip()
    state = fields.get("state", "")
    if not fields.get("ssid") or "disconnected" in state.lower():
        return {"error": "Computeren er ikke forbundet til WiFi.", "hint": "Forbind til dit WiFi og prøv igen. Er du på kabel, kan signal ikke måles."}

    pct = _int(fields.get("signal", "").rstrip("%"))
    rssi = _int(fields.get("rssi", ""))
    dbm = rssi if rssi is not None else (round(pct / 2 - 100) if pct is not None else None)
    channel = _int(fields.get("channel", ""))
    band = fields.get("band") or (("5 GHz" if channel and channel > 14 else "2.4 GHz") if channel else "")
    if channel and channel > 177:
        band = fields.get("band") or "6 GHz"
    return {
        "ssid": fields.get("ssid"),
        "bssid": (fields.get("ap bssid") or fields.get("bssid") or "").lower(),
        "signal_pct": pct,
        "dbm": dbm,
        "dbm_estimated": rssi is None,
        "channel": channel,
        "band": band,
        "radio": fields.get("radio type"),
        "auth": fields.get("authentication"),
        "cipher": fields.get("cipher"),
        "rx_mbps": _num(fields.get("receive rate (mbps)")),
        "tx_mbps": _num(fields.get("transmit rate (mbps)")),
    }


def _int(s: str | None) -> int | None:
    m = re.search(r"-?\d+", s or "")
    return int(m.group()) if m else None


def _num(s: str | None) -> float | None:
    m = re.search(r"\d+(?:[.,]\d+)?", s or "")
    return float(m.group().replace(",", ".")) if m else None


# ---------------------------------------------------------------- ping / router

def ping(host: str, count: int = 4, timeout_ms: int = 1000) -> dict[str, Any]:
    out = run(["ping", "-n", str(count), "-w", str(timeout_ms), host], timeout=count * (timeout_ms / 1000 + 1) + 5)
    times = [int(t) for t in re.findall(r"[=<](\d+)\s?ms\b", out)]
    # The summary lines repeat min/max/avg; keep only per-reply times.
    replies = [int(t) for t in re.findall(r"(?:time|tid)[=<](\d+)\s?ms", out, re.I)] or times[:count]
    replies = replies[:count]
    loss = 100 * (count - len(replies)) / count
    return {
        "host": host,
        "avg_ms": round(sum(replies) / len(replies), 1) if replies else None,
        "max_ms": max(replies) if replies else None,
        "loss_pct": round(loss),
    }


def gateway() -> str | None:
    out = run(["route", "print", "-4", "0.0.0.0"])
    best: tuple[int, str] | None = None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0] == "0.0.0.0" and parts[1] == "0.0.0.0":
            try:
                ipaddress.ip_address(parts[2])
            except ValueError:
                continue
            metric = int(parts[4]) if parts[4].isdigit() else 9999
            if best is None or metric < best[0]:
                best = (metric, parts[2])
    return best[1] if best else None


def local_ip() -> str | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((INTERNET_HOST, 80))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def router() -> dict[str, Any]:
    gw = gateway()
    if not gw:
        return {"error": "Fandt ingen router (standard-gateway)."}
    info: dict[str, Any] = {"ip": gw, "ping": ping(gw, 4, 500)}
    for scheme in ("http", "https"):
        try:
            import ssl
            ctx = ssl._create_unverified_context()  # routers use self-signed certs; we only read the login page title
            req = urllib.request.Request(f"{scheme}://{gw}/", headers={"User-Agent": "netcheck"})
            with urllib.request.urlopen(req, timeout=3, context=ctx) as r:
                body = r.read(20000).decode("utf-8", "replace")
                info["server"] = r.headers.get("Server")
                m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
                info["title"] = re.sub(r"\s+", " ", m.group(1)).strip() if m else None
                info["admin_url"] = f"{scheme}://{gw}/"
                break
        except Exception:  # noqa: BLE001 - any failure just means no web UI found
            continue
    info["firmware_note"] = "Firmware-status kan ikke ses udefra. Log ind på routeren eller i dens app (fx Waoo-appen eller mesh-systemets app) og se efter 'Opdatering'."
    return info


# ---------------------------------------------------------------- speed

def speedtest(seconds: float = 6.0, streams: int = 8) -> dict[str, Any]:
    result: dict[str, Any] = {}
    total = [0]
    stop = time.monotonic() + seconds

    def down() -> None:
        # Cloudflare refuses requests above ~50 MB, so fetch 25 MB at a time until time is up.
        while time.monotonic() < stop:
            try:
                with urllib.request.urlopen(urllib.request.Request(CF_DOWN.format(n=25_000_000), headers=UA), timeout=10) as r:
                    while time.monotonic() < stop:
                        chunk = r.read(65536)
                        if not chunk:
                            break
                        with _lock:
                            total[0] += len(chunk)
            except Exception:  # noqa: BLE001
                return

    t0 = time.monotonic()
    threads = [threading.Thread(target=down) for _ in range(streams)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    dt = time.monotonic() - t0
    result["down_mbps"] = round(total[0] * 8 / dt / 1e6, 1) if total[0] else None

    payload = b"0" * 25_000_000
    sent = [0]

    def up() -> None:
        end = time.monotonic() + seconds / 2
        while time.monotonic() < end:
            try:
                req = urllib.request.Request(CF_UP, data=payload, method="POST", headers=UA)
                with urllib.request.urlopen(req, timeout=15) as r:
                    r.read()
                with _lock:
                    sent[0] += len(payload)
            except Exception:  # noqa: BLE001
                break

    t0 = time.monotonic()
    threads = [threading.Thread(target=up) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    dt = time.monotonic() - t0
    result["up_mbps"] = round(sent[0] * 8 / dt / 1e6, 1) if sent[0] else None
    return result


# ---------------------------------------------------------------- devices

RISKY_PORTS = {23: "Telnet (ukrypteret fjernadgang)", 21: "FTP (ukrypteret filoverførsel)", 3389: "Fjernskrivebord (RDP)", 5900: "VNC (fjernskærm)"}
INFO_PORTS = {80: "web", 443: "web", 445: "fildeling", 554: "kamera-stream", 8009: "Chromecast", 62078: "iPhone/iPad", 9100: "printer", 631: "printer", 1883: "smart home (MQTT)", 8123: "Home Assistant"}


def _port_open(ip: str, port: int) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=0.4):
            return True
    except OSError:
        return False


def _guess_type(ports: list[int], name: str | None, mac: str | None, is_gw: bool) -> str:
    n = (name or "").lower()
    if is_gw:
        return "Router"
    for key, label in (("iphone", "iPhone"), ("ipad", "iPad"), ("android", "Android-telefon"), ("galaxy", "Samsung-telefon"),
                       ("macbook", "MacBook"), ("desktop", "PC"), ("laptop", "Bærbar"), ("tv", "TV"), ("printer", "Printer"),
                       ("sonos", "Sonos-højttaler"), ("chromecast", "Chromecast"), ("deco", "Mesh-punkt"), ("eero", "Mesh-punkt"),
                       ("hue", "Philips Hue"), ("homeassistant", "Home Assistant"), ("playstation", "PlayStation"), ("xbox", "Xbox"),
                       ("nintendo", "Nintendo")):
        if key in n:
            return label
    if 62078 in ports:
        return "iPhone/iPad"
    if 8009 in ports:
        return "Chromecast / Google-enhed"
    if 9100 in ports or 631 in ports:
        return "Printer"
    if 554 in ports:
        return "Kamera"
    if 8123 in ports:
        return "Home Assistant"
    if mac and int(mac.split("-")[0].split(":")[0], 16) & 2:
        return "Telefon/tablet (privat MAC)"
    if 445 in ports or 3389 in ports:
        return "Computer"
    return "Ukendt enhed"


def devices() -> dict[str, Any]:
    me = local_ip()
    gw = gateway()
    if not me:
        return {"error": "Ingen netværksforbindelse."}
    net = ipaddress.ip_network(f"{me}/24", strict=False)
    hosts = [str(h) for h in net.hosts()]

    def probe(ip: str) -> tuple[str, int | None]:
        p = ping(ip, 1, 400)
        return ip, (p["avg_ms"] if p["loss_pct"] == 0 else None)

    with ThreadPoolExecutor(64) as ex:
        latency = dict(ex.map(probe, hosts))

    arp = {}
    for line in run(["arp", "-a"]).splitlines():
        m = re.match(r"\s*(\d+\.\d+\.\d+\.\d+)\s+([0-9a-f-]{17})\s+(\w+)", line, re.I)
        if m and m.group(1) in latency and not m.group(2).lower().startswith(("ff-ff", "01-00-5e")):
            arp[m.group(1)] = m.group(2).lower()

    alive = sorted({ip for ip, ms in latency.items() if ms is not None} | set(arp) | {me}, key=lambda s: tuple(map(int, s.split("."))))

    def describe(ip: str) -> dict[str, Any]:
        try:
            name = socket.gethostbyaddr(ip)[0]
        except OSError:
            name = None
        ports = [p for p in (*RISKY_PORTS, *INFO_PORTS) if _port_open(ip, p)]
        mac = arp.get(ip)
        ms = latency.get(ip)
        risky = [RISKY_PORTS[p] for p in ports if p in RISKY_PORTS]
        if ms is None:
            conn = "grey"
        elif ms <= 20:
            conn = "green"
        elif ms <= 80:
            conn = "yellow"
        else:
            conn = "red"
        return {
            "ip": ip,
            "name": name,
            "mac": mac,
            "type": "Denne computer" if ip == me else _guess_type(ports, name, mac, ip == gw),
            "latency_ms": ms,
            "ports": [f"{p} {RISKY_PORTS.get(p) or INFO_PORTS.get(p)}" for p in ports],
            "conn": conn,
            "security": "red" if risky else "green",
            "security_note": ", ".join(risky) if risky else "Ingen risikable åbne porte fundet",
            "updates": "grey",
            "updates_note": "Kan ikke ses udefra. Tjek i enhedens app eller indstillinger.",
        }

    with ThreadPoolExecutor(32) as ex:
        found = list(ex.map(describe, alive))
    return {"network": str(net), "me": me, "gateway": gw, "devices": found, "scanned_at": datetime.now().isoformat(timespec="seconds")}


# ---------------------------------------------------------------- rooms / verdict / advice

def live() -> dict[str, Any]:
    gw = gateway()
    with ThreadPoolExecutor(3) as ex:
        w = ex.submit(wifi)
        pg = ex.submit(ping, gw, 2, 500) if gw else None
        pi = ex.submit(ping, INTERNET_HOST, 2, 800)
        return {"wifi": w.result(), "router_ping": pg.result() if pg else None, "internet_ping": pi.result(), "at": time.time()}


def measure_room(name: str) -> dict[str, Any]:
    w = wifi()
    gw = gateway()
    entry = {
        "room": name,
        "at": datetime.now().isoformat(timespec="seconds"),
        "wifi": w,
        "router_ping": ping(gw, 6, 500) if gw else None,
        "internet_ping": ping(INTERNET_HOST, 6, 1000),
        "speed": speedtest(),
    }
    rooms = load_json(ROOMS_FILE, [])
    rooms = [r for r in rooms if r["room"].lower() != name.lower()] + [entry]
    save_json(ROOMS_FILE, rooms)
    return entry


def verdict(rooms: list[dict], settings: dict) -> dict[str, Any]:
    if not rooms:
        return {"level": None, "text": "Mål mindst ét rum for at få en vurdering."}
    plan = settings.get("plan_down_mbps")
    bad, mid = [], []
    for r in rooms:
        d = (r.get("speed") or {}).get("down_mbps") or 0
        dbm = (r.get("wifi") or {}).get("dbm")
        loss = (r.get("internet_ping") or {}).get("loss_pct") or 0
        lat = (r.get("internet_ping") or {}).get("avg_ms") or 0
        if d < 10 or (dbm is not None and dbm < -78) or loss >= 10:
            bad.append(r["room"])
        elif d < 50 or (plan and d < 0.25 * plan) or (dbm is not None and dbm < -67) or lat > 60 or loss > 0:
            mid.append(r["room"])
    if bad:
        return {"level": "Dårlig", "text": f"Dårlig forbindelse i: {', '.join(bad)}."}
    if mid:
        return {"level": "Middel", "text": f"Det kan blive bedre i: {', '.join(mid)}."}
    return {"level": "God", "text": "Alle målte rum har god forbindelse."}


def advice(rooms: list[dict], settings: dict, devs: dict | None) -> list[dict[str, str]]:
    tips: list[tuple[int, dict[str, str]]] = []
    plan = settings.get("plan_down_mbps")
    speeds = [((r.get("speed") or {}).get("down_mbps") or 0) for r in rooms]
    best = max(speeds) if speeds else 0

    for r in rooms:
        w = r.get("wifi") or {}
        d = (r.get("speed") or {}).get("down_mbps") or 0
        dbm = w.get("dbm")
        if dbm is not None and dbm >= -65 and best and d < 0.35 * best:
            tips.append((100, {
                "title": f"Flyt mesh-punktet der dækker '{r['room']}'",
                "what": f"Fuldt signal ({dbm} dBm) men kun {d:.0f} Mbit mod {best:.0f} Mbit i bedste rum. Mesh-punktet ({w.get('bssid')}) har dårlig forbindelse tilbage til hovedpunktet. Flyt det tættere på hovedpunktet eller forbind det med kabel.",
                "effort": "Let", "gain": "Stor"}))
        elif dbm is not None and dbm < -70:
            tips.append((90, {
                "title": f"Svagt signal i '{r['room']}'",
                "what": f"Signalet er {dbm} dBm. Flyt et mesh-punkt nærmere, så det selv står et sted med bedre end ca. -60 dBm til hovedpunktet.",
                "effort": "Let", "gain": "Stor"}))
        if w.get("band", "").startswith("2.4") and dbm is not None and dbm > -60:
            tips.append((40, {
                "title": f"Brug 5 GHz i '{r['room']}'",
                "what": "Computeren sidder på 2,4 GHz selv om signalet er stærkt. 5 GHz er normalt meget hurtigere tæt på et mesh-punkt. Tjek om routeren har 'band steering' slået til.",
                "effort": "Let", "gain": "Middel"}))
        lat = (r.get("router_ping") or {}).get("avg_ms")
        if lat and lat > 15:
            tips.append((50, {
                "title": f"Langsomt svar fra routeren i '{r['room']}'",
                "what": f"{lat:.0f} ms til routeren (bør være under ca. 10 ms). Det tyder på forstyrrelser eller en dårlig mesh-forbindelse. Prøv et andet WiFi-kanalvalg i routerens app.",
                "effort": "Middel", "gain": "Middel"}))

    # WiFi rarely delivers more than ~60 % of a fibre line, so only flag clear shortfalls.
    if plan and best and best < 0.4 * plan:
        tips.append((80, {
            "title": "Internettet leverer ikke det, du betaler for",
            "what": f"Bedste måling er {best:.0f} Mbit mod {plan:.0f} Mbit i abonnementet. Over WiFi er 40-70 % af en fiberforbindelse normalt. Sæt computeren i routeren med kabel og mål igen. Er det stadig lavt, så kontakt udbyderen.",
            "effort": "Middel", "gain": "Stor"}))
    plan_up = settings.get("plan_up_mbps")
    ups = [((r.get("speed") or {}).get("up_mbps") or 0) for r in rooms]
    if plan_up and ups and max(ups) < 0.4 * plan_up:
        tips.append((60, {
            "title": "Upload er langt under abonnementet",
            "what": f"Bedste upload er {max(ups):.0f} Mbit mod {plan_up:.0f} Mbit. Mål med kabel for at se, om det er WiFi eller forbindelsen.",
            "effort": "Let", "gain": "Middel"}))
    if len(rooms) >= 2 and len({(r.get('wifi') or {}).get('bssid') for r in rooms}) == 1:
        tips.append((30, {
            "title": "Alle rum bruger samme adgangspunkt",
            "what": "Computeren skiftede ikke mesh-punkt mellem rummene. Enten er der kun ét punkt, eller også hænger enhederne fast på det første. Placér punkterne så de dækker hver sin del af huset.",
            "effort": "Let", "gain": "Middel"}))

    auth = " ".join(str((r.get("wifi") or {}).get("auth") or "") for r in rooms).upper()
    if auth and ("WEP" in auth or re.search(r"WPA-?PERSONAL|WPA\b", auth)) and "WPA2" not in auth and "WPA3" not in auth:
        tips.append((95, {
            "title": "Skift WiFi-kryptering",
            "what": "Nettet bruger en gammel krypteringstype. Vælg WPA2 eller WPA3 i routerens app og lav samtidig en ny lang adgangskode.",
            "effort": "Let", "gain": "Stor (sikkerhed)"}))

    for dv in (devs or {}).get("devices", []):
        if dv.get("security") == "red":
            tips.append((85, {
                "title": f"Tjek {dv.get('name') or dv['ip']} ({dv['type']})",
                "what": f"Åben port: {dv['security_note']}. Slå funktionen fra i enhedens indstillinger, eller opdatér dens software.",
                "effort": "Middel", "gain": "Stor (sikkerhed)"}))

    tips.append((10, {
        "title": "Opdatér router og mesh-punkter",
        "what": "Firmware-status kan ikke ses udefra. Åbn routerens app og installér ventende opdateringer.",
        "effort": "Let", "gain": "Middel (sikkerhed)"}))

    seen, out = set(), []
    for _, t in sorted(tips, key=lambda x: -x[0]):
        if t["title"] not in seen:
            seen.add(t["title"])
            out.append(t)
    return out[:5]


# ---------------------------------------------------------------- HTTP

_last_devices: dict | None = load_json(DATA / "devices.json", None)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_: Any) -> None:
        pass

    def _json(self, value: Any, code: int = 200) -> None:
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self) -> None:  # noqa: N802
        global _last_devices
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            body = (STATIC / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/live":
            self._json(live())
        elif path == "/api/router":
            self._json(router())
        elif path == "/api/speed":
            self._json(speedtest())
        elif path == "/api/devices":
            _last_devices = devices()
            save_json(DATA / "devices.json", _last_devices)
            self._json(_last_devices)
        elif path == "/api/state":
            rooms = load_json(ROOMS_FILE, [])
            settings = {**DEFAULT_SETTINGS, **load_json(SETTINGS_FILE, {})}
            self._json({"rooms": rooms, "settings": settings, "devices": _last_devices,
                        "verdict": verdict(rooms, settings), "advice": advice(rooms, settings, _last_devices)})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        data = self._body()
        if path == "/api/rooms":
            name = str(data.get("room", "")).strip()[:40]
            if not name:
                self._json({"error": "Skriv et rumnavn."}, 400)
                return
            self._json(measure_room(name))
        elif path == "/api/rooms/delete":
            rooms = [r for r in load_json(ROOMS_FILE, []) if r["room"] != data.get("room")]
            save_json(ROOMS_FILE, rooms)
            self._json({"ok": True})
        elif path == "/api/settings":
            settings = {**DEFAULT_SETTINGS, **load_json(SETTINGS_FILE, {})}
            for key in ("plan_down_mbps", "plan_up_mbps"):
                if key in data:
                    settings[key] = float(data[key]) if data[key] not in (None, "") else None
            save_json(SETTINGS_FILE, settings)
            self._json(settings)
        else:
            self._json({"error": "not found"}, 404)


def main() -> None:
    if sys.platform != "win32":
        print("Bemærk: netcheck er lavet til Windows. WiFi-målinger virker ikke på andre systemer.")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}/"
    print(f"Netværksmåler kører på {url}  (Ctrl+C for at stoppe)")
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
