#!/usr/bin/env python3
"""
AERATA – bedieningspaneel voor de Pi's (en Macs) die de beamers aansturen.

Starten:  python3 aerata_bediening.py      (of dubbelklik op start_bediening.command)
Het paneel opent vanzelf in je browser op http://localhost:8765
Stoppen:  Ctrl + C in het Terminal-venster.

Het paneel praat via SSH met de Pi's. Geef elke Pi één keer een SSH-sleutel
(knop "SSH-sleutel" in het paneel, of:  ssh-copy-id gebruiker@IP).
Alleen Python 3 nodig, geen extra pakketten.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

POORT = 8765
MAP = os.path.dirname(os.path.abspath(__file__))
BESTAND = os.path.join(MAP, "toestellen.json")
STREAM_POORT = 1234

STANDAARD = [
    {"id": "b1", "naam": "beamer1", "model": "pi3", "gebruiker": "transfo", "ip": "192.168.29.201", "top": "beamer1"},
    {"id": "b2", "naam": "beamer2", "model": "pi3", "gebruiker": "transfo", "ip": "192.168.29.202", "top": "beamer2"},
    {"id": "b3", "naam": "beamer3", "model": "pi5", "gebruiker": "transfo", "ip": "192.168.29.203", "top": "beamer3"},
]

IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
NAAM_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
MODELLEN = ("pi3", "pi5", "mac")

# ------------------------------------------------------------------ toestellen

slot = threading.Lock()


def laad():
    try:
        with open(BESTAND, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except FileNotFoundError:
        pass
    except Exception as e:
        print("# toestellen.json kon niet gelezen worden:", e)
    return [dict(t) for t in STANDAARD]


def bewaar(lijst):
    with open(BESTAND, "w", encoding="utf-8") as f:
        json.dump(lijst, f, indent=2, ensure_ascii=False)


def controleer(lijst):
    """Geeft (schone lijst, fout) terug."""
    if not isinstance(lijst, list) or len(lijst) > 20:
        return None, "Ongeldige lijst."
    schoon, ids = [], set()
    for i, t in enumerate(lijst):
        if not isinstance(t, dict):
            return None, f"Rij {i + 1} is ongeldig."
        r = {
            "id": str(t.get("id") or f"t{i}")[:16],
            "naam": str(t.get("naam", "")).strip(),
            "model": str(t.get("model", "pi3")),
            "gebruiker": str(t.get("gebruiker", "")).strip(),
            "ip": str(t.get("ip", "")).strip(),
            "top": str(t.get("top", "")).strip(),
        }
        if not NAAM_RE.match(r["naam"]):
            return None, f"Rij {i + 1}: naam mag alleen letters, cijfers, - _ . bevatten."
        if r["model"] not in MODELLEN:
            return None, f"Rij {i + 1}: onbekend model."
        if r["gebruiker"] and not NAAM_RE.match(r["gebruiker"]):
            return None, f"Rij {i + 1}: gebruikersnaam is ongeldig."
        if r["ip"] and not IP_RE.match(r["ip"]):
            return None, f"Rij {i + 1}: IP moet zo zijn: 192.168.29.50"
        if r["top"] and not NAAM_RE.match(r["top"]):
            return None, f"Rij {i + 1}: TOP-naam is ongeldig."
        while r["id"] in ids:
            r["id"] += "x"
        ids.add(r["id"])
        schoon.append(r)
    return schoon, None


def zoek(tid):
    with slot:
        for t in laad():
            if t.get("id") == tid:
                return t
    return None

# ------------------------------------------------------------------ hulpjes


def ping(ip):
    if not ip:
        return False
    if sys.platform == "darwin":
        cmd = ["ping", "-c", "1", "-t", "1", ip]
    else:
        cmd = ["ping", "-c", "1", "-W", "1", ip]
    try:
        return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3).returncode == 0
    except Exception:
        return False


def ssh(t, opdracht, timeout=8):
    """Voert een opdracht uit op de Pi. Geeft (code, uitvoer) terug."""
    if not t.get("ip") or not t.get("gebruiker"):
        return 999, "Geen IP of gebruiker ingevuld."
    cmd = [
        "ssh",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=3",
        "-o", "StrictHostKeyChecking=accept-new",
        f"{t['gebruiker']}@{t['ip']}",
        opdracht,
    ]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return 998, "Geen antwoord (time-out)."
    except FileNotFoundError:
        return 997, "ssh niet gevonden op deze computer."


def ssh_fout_uitleg(uitvoer):
    u = uitvoer.lower()
    if "permission denied" in u:
        return "geen_sleutel"
    if "host key verification failed" in u or "remote host identification has changed" in u:
        return "sleutel_veranderd"
    return "ssh_fout"


def ffmpeg_pad():
    for p in (shutil.which("ffmpeg"), "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        if p and os.path.exists(p):
            return p
    return None


_drawtext = None


def kan_drawtext(ff):
    global _drawtext
    if _drawtext is None:
        try:
            out = subprocess.run([ff, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=5).stdout
            _drawtext = " drawtext " in out
        except Exception:
            _drawtext = False
    return _drawtext


def lettertype():
    for p in ("/System/Library/Fonts/Supplemental/Arial.ttf",
              "/Library/Fonts/Arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(p):
            return p
    return None


def testbeeld(t, nummer=None, seconden=10):
    ff = ffmpeg_pad()
    if not ff:
        return False, "ffmpeg niet gevonden. Typ in de Terminal: brew install ffmpeg"
    if not t.get("ip"):
        return False, "Geen IP ingevuld."
    vf = []
    if kan_drawtext(ff):
        tekst = (t.get("naam") or "beamer").replace(":", " ").replace("'", "")
        if nummer is not None:
            tekst = f"{nummer}  {tekst}"
        font = lettertype()
        deel = f"drawtext=text='{tekst}':fontsize=140:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=30:x=(w-tw)/2:y=(h-th)/2"
        if font:
            deel += f":fontfile={font}"
        vf = ["-vf", deel]
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-re",
           "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30", *vf,
           "-t", str(seconden),
           "-c:v", "h264_videotoolbox" if sys.platform == "darwin" else "libx264",
           *(["-realtime", "1"] if sys.platform == "darwin" else ["-preset", "ultrafast", "-tune", "zerolatency"]),
           "-b:v", "4M", "-g", "15", "-bf", "0", "-pix_fmt", "yuv420p",
           "-f", "mpegts", f"udp://{t['ip']}:{STREAM_POORT}?pkt_size=1316"]
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        return False, f"Testbeeld kon niet starten: {e}"
    return True, f"Testbeeld {seconden} s naar {t['ip']}"


def open_sleutel_terminal(t):
    if sys.platform != "darwin":
        return False, "Dit werkt alleen op een Mac."
    doel = f"{t['gebruiker']}@{t['ip']}"
    regel = ("test -f ~/.ssh/id_ed25519 || ssh-keygen -t ed25519 -N '' -f ~/.ssh/id_ed25519; "
             f"ssh-copy-id -i ~/.ssh/id_ed25519.pub {doel}")
    script = f'tell application "Terminal"\nactivate\ndo script "{regel}"\nend tell'
    try:
        subprocess.run(["osascript", "-e", script], timeout=10)
        return True, "Terminal geopend. Typ daar het wachtwoord van de Pi (je ziet niets verschijnen, dat is normaal)."
    except Exception as e:
        return False, f"Kon Terminal niet openen: {e}"

# ------------------------------------------------------------------ status en acties


def status(t):
    s = {"id": t["id"], "online": False, "ssh": None, "dienst": None, "temp": None, "throttled": None, "fout": None}
    if not t.get("ip"):
        s["fout"] = "geen_ip"
        return s
    s["online"] = ping(t["ip"])
    if t.get("model") == "mac":
        return s
    if not s["online"]:
        return s
    code, uit = ssh(t, "systemctl is-active aerata-beamer; vcgencmd measure_temp; vcgencmd get_throttled", timeout=8)
    if code in (0, 3) or "temp=" in uit:
        s["ssh"] = True
        regels = uit.splitlines()
        if regels:
            s["dienst"] = regels[0].strip()
        m = re.search(r"temp=([\d.]+)", uit)
        if m:
            s["temp"] = float(m.group(1))
        m = re.search(r"throttled=(0x[0-9a-fA-F]+)", uit)
        if m:
            s["throttled"] = int(m.group(1), 16)
    else:
        s["ssh"] = False
        s["fout"] = ssh_fout_uitleg(uit) if code < 990 else "ssh_fout"
    return s


ACTIES = {
    "herstart_stream": ("sudo -n systemctl restart aerata-beamer", "Stream herstart"),
    "stop_stream":     ("sudo -n systemctl stop aerata-beamer", "Stream gestopt"),
    "start_stream":    ("sudo -n systemctl start aerata-beamer", "Stream gestart"),
    "herstart":        ("sudo -n reboot", "Pi herstart, even geduld"),
    "afsluiten":       ("sudo -n shutdown now", "Pi sluit af. Wacht tot het groene lampje stil is voor je de stroom eruit trekt."),
    "fan":             ("sudo -n pinctrl FAN_PWM op dl; sleep 5; sudo -n pinctrl FAN_PWM a0", "Ventilator 5 s op volle kracht"),
}


def actie(t, naam):
    if naam == "test":
        return testbeeld(t)
    if naam == "sleutel":
        if not t.get("ip") or not t.get("gebruiker"):
            return False, "Vul eerst IP en gebruiker in."
        return open_sleutel_terminal(t)
    if t.get("model") == "mac":
        return False, "Bij een Mac kan je alleen een testbeeld sturen."
    if naam not in ACTIES:
        return False, "Onbekende actie."
    if naam == "fan" and t.get("model") != "pi5":
        return False, "De fantest is alleen voor een Pi 5."
    opdracht, ok_tekst = ACTIES[naam]
    code, uit = ssh(t, opdracht, timeout=15)
    if naam in ("herstart", "afsluiten") and code in (0, 255) and "permission denied" not in uit.lower():
        return True, ok_tekst          # verbinding valt weg tijdens herstart: normaal
    if code == 0:
        return True, ok_tekst
    if "password is required" in uit or "a terminal is required" in uit:
        return False, "sudo vraagt een wachtwoord op deze Pi."
    if ssh_fout_uitleg(uit) == "geen_sleutel":
        return False, "Geen SSH-sleutel op deze Pi. Klik op 'SSH-sleutel'."
    return False, uit[-200:] or f"Mislukt (code {code})"


def voor_alle(naam, nummer_test=False):
    with slot:
        lijst = laad()
    resultaten = []
    draden = []

    def werk(i, t):
        if nummer_test:
            ok, msg = testbeeld(t, nummer=i + 1)
        else:
            if t.get("model") == "mac":
                return
            ok, msg = actie(t, naam)
        resultaten.append({"naam": t["naam"], "ok": ok, "bericht": msg})

    for i, t in enumerate(lijst):
        if not t.get("ip"):
            continue
        d = threading.Thread(target=werk, args=(i, t))
        d.start()
        draden.append(d)
    for d in draden:
        d.join(timeout=20)
    return resultaten

# ------------------------------------------------------------------ webserver


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def stuur(self, code, data, soort="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", soort + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def lees_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            return None
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return None

    def eigen_herkomst(self):
        herkomst = self.headers.get("Origin")
        return herkomst in (None, f"http://localhost:{POORT}", f"http://127.0.0.1:{POORT}")

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            return self.stuur(200, PAGINA.encode("utf-8"), "text/html")
        if url.path == "/api/toestellen":
            with slot:
                return self.stuur(200, laad())
        if url.path == "/api/status":
            tid = parse_qs(url.query).get("id", [""])[0]
            t = zoek(tid)
            if not t:
                return self.stuur(404, {"fout": "onbekend"})
            return self.stuur(200, status(t))
        self.stuur(404, {"fout": "niet gevonden"})

    def do_POST(self):
        if not self.eigen_herkomst():
            return self.stuur(403, {"fout": "niet toegestaan"})
        url = urlparse(self.path)
        data = self.lees_json()
        if data is None:
            return self.stuur(400, {"fout": "ongeldige gegevens"})
        if url.path == "/api/toestellen":
            schoon, fout = controleer(data)
            if fout:
                return self.stuur(400, {"fout": fout})
            with slot:
                bewaar(schoon)
            return self.stuur(200, schoon)
        if url.path == "/api/actie":
            t = zoek(str(data.get("id", "")))
            if not t:
                return self.stuur(404, {"ok": False, "bericht": "Onbekend toestel."})
            ok, msg = actie(t, str(data.get("actie", "")))
            return self.stuur(200, {"ok": ok, "bericht": msg})
        if url.path == "/api/alles":
            naam = str(data.get("actie", ""))
            if naam == "test":
                return self.stuur(200, {"resultaten": voor_alle("test", nummer_test=True)})
            if naam not in ("herstart_stream", "afsluiten", "herstart"):
                return self.stuur(400, {"fout": "onbekende actie"})
            return self.stuur(200, {"resultaten": voor_alle(naam)})
        self.stuur(404, {"fout": "niet gevonden"})


PAGINA = r"""<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AERATA bediening</title>
<style>
:root{
  --bg:#f4f2f5; --paneel:#ffffff; --tekst:#1d1a21; --zacht:#6b6473; --lijn:#e2dde6;
  --roze:#d6336c; --paars:#7048e8; --blauw:#1c7ed6;
  --ok:#2b8a3e; --okbg:#e6f4ea; --let:#b35c00; --letbg:#fff1e0; --fout:#c92a2a; --foutbg:#fdeaea;
  --knop:#efebf2; --knophover:#e4dfe9;
}
@media (prefers-color-scheme: dark){
  :root{
    --bg:#141217; --paneel:#1e1b22; --tekst:#efeaf3; --zacht:#a39cab; --lijn:#2f2a35;
    --roze:#f06595; --paars:#9775fa; --blauw:#4dabf7;
    --ok:#69db7c; --okbg:#1b2e20; --let:#ffa94d; --letbg:#33240f; --fout:#ff8787; --foutbg:#3a1a1c;
    --knop:#2a2630; --knophover:#353040;
    color-scheme:dark;
  }
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tekst);font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding:24px 16px 60px}
header{display:flex;flex-wrap:wrap;align-items:center;gap:12px 20px;margin-bottom:20px}
h1{font-size:22px;margin:0;letter-spacing:.02em}
h1 span{background:linear-gradient(90deg,var(--roze),var(--paars),var(--blauw));-webkit-background-clip:text;background-clip:text;color:transparent}
.sub{color:var(--zacht);font-size:13px}
.groep{display:flex;flex-wrap:wrap;gap:8px;margin-left:auto}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:var(--zacht);margin:28px 0 10px}
.kaarten{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}
.kaart{background:var(--paneel);border:1px solid var(--lijn);border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:10px;min-width:0}
.kaart.slecht{border-color:var(--fout);box-shadow:0 0 0 2px var(--foutbg)}
.kop{display:flex;align-items:center;gap:10px}
.stip{width:10px;height:10px;border-radius:50%;background:var(--zacht);flex:none}
.stip.ok{background:var(--ok)} .stip.let{background:var(--let)} .stip.fout{background:var(--fout)}
.naam{font-weight:600;font-size:16px}
.model{margin-left:auto;font-size:12px;color:var(--zacht);border:1px solid var(--lijn);border-radius:20px;padding:1px 8px}
.adres{color:var(--zacht);font-family:ui-monospace,Menlo,monospace;font-size:12.5px;word-break:break-all}
.feiten{display:grid;grid-template-columns:auto 1fr;gap:3px 12px;font-size:13px}
.feiten dt{color:var(--zacht)} .feiten dd{margin:0}
.lab{display:inline-block;padding:0 7px;border-radius:5px;font-size:12.5px}
.lab.ok{background:var(--okbg);color:var(--ok)} .lab.let{background:var(--letbg);color:var(--let)} .lab.fout{background:var(--foutbg);color:var(--fout)}
.knoppen{display:flex;flex-wrap:wrap;gap:6px}
button{font:inherit;font-size:13px;border:1px solid var(--lijn);background:var(--knop);color:var(--tekst);border-radius:8px;padding:6px 10px;cursor:pointer}
button:hover{background:var(--knophover)}
button:disabled{opacity:.5;cursor:wait}
button.gevaar{color:var(--fout)}
button.hoofd{background:var(--paars);border-color:var(--paars);color:#fff}
.hint{font-size:12.5px;color:var(--fout);background:var(--foutbg);padding:6px 8px;border-radius:6px}
.tabelwrap{overflow-x:auto;background:var(--paneel);border:1px solid var(--lijn);border-radius:12px}
table{border-collapse:collapse;width:100%;min-width:640px}
th,td{padding:8px 10px;border-bottom:1px solid var(--lijn);text-align:left}
th{font-size:12px;color:var(--zacht);font-weight:600}
td input,td select{font:inherit;width:100%;background:var(--bg);color:var(--tekst);border:1px solid var(--lijn);border-radius:6px;padding:5px 7px}
.rij{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
pre{background:var(--paneel);border:1px solid var(--lijn);border-radius:12px;padding:14px;overflow-x:auto;font-size:13px;margin:0}
.uitleg{color:var(--zacht);font-size:13px;max-width:70ch}
#melding{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);background:var(--tekst);color:var(--bg);padding:10px 16px;border-radius:10px;font-size:13.5px;max-width:min(90vw,560px);opacity:0;transition:opacity .2s;pointer-events:none}
#melding.toon{opacity:1}
</style>
</head>
<body>
<div class="wrap">
<header>
  <div>
    <h1><span>AERATA</span> bediening</h1>
    <div class="sub">Status wordt elke 5 seconden vernieuwd.</div>
  </div>
  <div class="groep">
    <button onclick="alles('test', this)">Testbeeld naar alle beamers</button>
    <button onclick="alles('herstart_stream', this)">Alle streams herstarten</button>
    <button class="gevaar" onclick="alles('afsluiten', this)">Alle Pi's afsluiten</button>
  </div>
</header>

<div class="kaarten" id="kaarten"></div>

<h2>STREAMS voor TouchDesigner</h2>
<p class="uitleg">Plak dit in execute1 (rechtermuisknop, Edit Contents) in de plaats van het oude STREAMS-blok. Zet bij een testbeeld eerst Frame End van execute1 even op Off, anders sturen ze door elkaar.</p>
<pre id="streams"></pre>
<div class="rij"><button onclick="kopieer()">Kopieer</button></div>

<h2>Toestellen</h2>
<div class="tabelwrap">
<table>
  <thead><tr><th>Naam</th><th>Model</th><th>Gebruiker</th><th>IP</th><th>TOP in TouchDesigner</th><th></th></tr></thead>
  <tbody id="rijen"></tbody>
</table>
</div>
<div class="rij">
  <button onclick="nieuweRij()">+ Toestel toevoegen</button>
  <button class="hoofd" onclick="bewaarLijst()">Opslaan</button>
</div>
</div>
<div id="melding"></div>

<script>
let toestellen = [];
const laatst = {};
const statussen = {};

function el(tag, attr = {}, ...kids){
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attr)){
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}

let meldTimer;
function meld(tekst){
  const m = document.getElementById('melding');
  m.textContent = tekst; m.classList.add('toon');
  clearTimeout(meldTimer); meldTimer = setTimeout(() => m.classList.remove('toon'), 4500);
}

async function api(pad, data){
  const opt = data === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)};
  const r = await fetch(pad, opt);
  return r.json();
}

const MODELNAAM = {pi3:'Pi 3', pi5:'Pi 5', mac:'Mac'};

function beoordeel(t, s){
  if (!s) return {kleur:'', tekst:'bezig…'};
  if (!t.ip) return {kleur:'let', tekst:'geen IP'};
  if (!s.online) return {kleur:'fout', tekst:'niet bereikbaar'};
  if (t.model === 'mac') return {kleur:'ok', tekst:'bereikbaar'};
  if (s.ssh === false) return {kleur:'let', tekst: s.fout === 'geen_sleutel' ? 'geen SSH-sleutel' : 'SSH lukt niet'};
  if (s.dienst !== 'active') return {kleur:'fout', tekst:'ontvanger staat uit'};
  if (s.temp != null && s.temp >= 75) return {kleur:'fout', tekst:'te warm'};
  if (s.throttled && (s.throttled & 0xF)) return {kleur:'fout', tekst:'te weinig stroom'};
  return {kleur:'ok', tekst:'alles in orde'};
}

function stroomTekst(v){
  if (v == null) return ['–',''];
  if (v === 0) return ['in orde','ok'];
  if (v & 0x1) return ['te weinig, nu','fout'];
  if (v & 0x4) return ['vertraagd, nu','fout'];
  if (v & 0x10000) return ['ooit te weinig sinds opstart','let'];
  return ['0x' + v.toString(16),'let'];
}

function tijdGeleden(ms){
  if (!ms) return 'nog nooit';
  const s = Math.round((Date.now() - ms) / 1000);
  if (s < 10) return 'net nog';
  if (s < 90) return s + ' s geleden';
  return Math.round(s / 60) + ' min geleden';
}

function tekenKaarten(){
  const doos = document.getElementById('kaarten');
  doos.replaceChildren();
  for (const t of toestellen){
    const s = statussen[t.id];
    const oordeel = beoordeel(t, s);
    const feiten = el('dl', {class:'feiten'});
    const voeg = (k, v, kl) => { feiten.append(el('dt', {}, k), el('dd', {}, kl ? el('span', {class:'lab ' + kl}, v) : v)); };
    voeg('Status', oordeel.tekst, oordeel.kleur || null);
    if (t.model !== 'mac'){
      voeg('Ontvanger', s && s.dienst ? s.dienst : '–', s && s.dienst ? (s.dienst === 'active' ? 'ok' : 'fout') : null);
      const tk = s && s.temp != null ? (s.temp >= 75 ? 'fout' : s.temp >= 65 ? 'let' : 'ok') : null;
      voeg('Temperatuur', s && s.temp != null ? s.temp.toFixed(1) + ' °C' : '–', tk);
      const [st, sk] = stroomTekst(s ? s.throttled : null);
      voeg('Stroom', st, sk || null);
    }
    voeg('Laatst gezien', tijdGeleden(laatst[t.id]));

    const knoppen = el('div', {class:'knoppen'});
    const knop = (label, a, kl, vraag) => knoppen.append(el('button', {class: kl || '', onclick: e => doe(t, a, e.target, vraag)}, label));
    knop('Testbeeld', 'test');
    if (t.model !== 'mac'){
      knop('Stream herstarten', 'herstart_stream');
      knop('Stop', 'stop_stream');
      knop('Start', 'start_stream');
      if (t.model === 'pi5') knop('Fantest', 'fan');
      knop('Pi herstarten', 'herstart', '', 'Pi ' + t.naam + ' herstarten?');
      knop('Afsluiten', 'afsluiten', 'gevaar', 'Pi ' + t.naam + ' afsluiten? Daarna moet je de stroom eruit en terug in steken om hem weer aan te zetten.');
      knop('SSH-sleutel', 'sleutel');
    }

    const kaart = el('div', {class:'kaart' + (oordeel.kleur === 'fout' ? ' slecht' : '')},
      el('div', {class:'kop'}, el('span', {class:'stip ' + oordeel.kleur}), el('span', {class:'naam'}, t.naam), el('span', {class:'model'}, MODELNAAM[t.model] || t.model)),
      el('div', {class:'adres'}, (t.ip ? (t.gebruiker ? t.gebruiker + '@' : '') + t.ip : 'nog geen IP ingevuld') + (t.top ? '  →  TOP ' + t.top : '')),
      feiten,
      s && s.fout === 'geen_sleutel' ? el('div', {class:'hint'}, 'Klik op SSH-sleutel en typ in de Terminal het wachtwoord van de Pi.') : null,
      s && s.fout === 'sleutel_veranderd' ? el('div', {class:'hint'}, 'De Pi is opnieuw geïnstalleerd. Typ in de Terminal: ssh-keygen -R ' + t.ip) : null,
      knoppen
    );
    doos.append(kaart);
  }
}

async function doe(t, a, knop, vraag){
  if (vraag && !await bevestig(knop, vraag)) return;
  knop.disabled = true;
  try {
    const r = await api('/api/actie', {id:t.id, actie:a});
    meld((r.ok ? '✓ ' : '✗ ') + t.naam + ': ' + r.bericht);
  } catch (e) { meld('✗ Paneel niet bereikbaar. Draait aerata_bediening.py nog?'); }
  knop.disabled = false;
  setTimeout(() => vernieuw(t), 1500);
}

// eigen bevestiging: tweede klik binnen 4 s bevestigt
function bevestig(knop, vraag){
  return new Promise(res => {
    if (knop.dataset.vraag === '1'){ knop.dataset.vraag = ''; knop.textContent = knop.dataset.oud; res(true); return; }
    knop.dataset.oud = knop.textContent; knop.dataset.vraag = '1';
    knop.textContent = 'Zeker? Klik nog eens';
    meld(vraag);
    setTimeout(() => { if (knop.dataset.vraag === '1'){ knop.dataset.vraag = ''; knop.textContent = knop.dataset.oud; } }, 4000);
    res(false);
  });
}

async function alles(a, knop){
  const vragen = {afsluiten:'Alle Pi\'s afsluiten?', herstart_stream:'Alle streams herstarten?'};
  if (vragen[a] && !await bevestig(knop, vragen[a])) return;
  knop.disabled = true;
  try {
    const r = await api('/api/alles', {actie:a});
    const res = r.resultaten || [];
    const goed = res.filter(x => x.ok).length;
    const slecht = res.filter(x => !x.ok).map(x => x.naam + ': ' + x.bericht);
    meld(goed + ' gelukt' + (slecht.length ? ', mislukt: ' + slecht.join(' · ') : ''));
  } catch (e) { meld('✗ Paneel niet bereikbaar.'); }
  knop.disabled = false;
}

async function vernieuw(t){
  try {
    const s = await api('/api/status?id=' + encodeURIComponent(t.id));
    statussen[t.id] = s;
    if (s.online) laatst[t.id] = Date.now();
  } catch (e) {}
  tekenKaarten();
}

function vernieuwAlles(){ toestellen.forEach(vernieuw); }

function tekenStreams(){
  const regels = toestellen.filter(t => t.ip && t.top).map(t => "    ('" + t.top + "', '" + t.ip + "', 1234),");
  document.getElementById('streams').textContent = 'STREAMS = [\n' + regels.join('\n') + '\n]';
}

async function kopieer(){
  const tekst = document.getElementById('streams').textContent;
  try { await navigator.clipboard.writeText(tekst); meld('✓ Gekopieerd'); }
  catch (e) {
    const r = document.createRange(); r.selectNodeContents(document.getElementById('streams'));
    const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r);
    meld('Geselecteerd: druk op Cmd + C');
  }
}

function tekenRijen(){
  const tb = document.getElementById('rijen');
  tb.replaceChildren();
  toestellen.forEach((t, i) => {
    const inp = (veld, ph) => el('input', {value: t[veld] || '', placeholder: ph, oninput: e => { t[veld] = e.target.value.trim(); }});
    const sel = el('select', {onchange: e => { t.model = e.target.value; }});
    for (const [w, n] of Object.entries(MODELNAAM)) { const o = el('option', {value:w}, n); if (t.model === w) o.selected = true; sel.append(o); }
    tb.append(el('tr', {},
      el('td', {}, inp('naam', 'beamer1')),
      el('td', {}, sel),
      el('td', {}, inp('gebruiker', 'leon')),
      el('td', {}, inp('ip', '192.168.29.50')),
      el('td', {}, inp('top', 'beamer1')),
      el('td', {}, el('button', {class:'gevaar', onclick: () => { toestellen.splice(i, 1); tekenRijen(); }}, 'Verwijder'))
    ));
  });
}

function nieuweRij(){
  const n = toestellen.length + 1;
  toestellen.push({id:'t' + Date.now(), naam:'beamer' + n, model:'pi3', gebruiker:'', ip:'', top:'beamer' + n});
  tekenRijen();
}

async function bewaarLijst(){
  try {
    const r = await api('/api/toestellen', toestellen);
    if (r.fout){ meld('✗ ' + r.fout); return; }
    toestellen = r; meld('✓ Opgeslagen');
    tekenRijen(); tekenStreams(); tekenKaarten(); vernieuwAlles();
  } catch (e) { meld('✗ Opslaan mislukt.'); }
}

async function start(){
  toestellen = await api('/api/toestellen');
  tekenRijen(); tekenStreams(); tekenKaarten(); vernieuwAlles();
  setInterval(vernieuwAlles, 5000);
  setInterval(tekenKaarten, 15000);
}
start();
</script>
</body>
</html>
"""


def main():
    if not os.path.exists(BESTAND):
        bewaar([dict(t) for t in STANDAARD])
    try:
        server = ThreadingHTTPServer(("127.0.0.1", POORT), Handler)
    except OSError:
        print(f"# Poort {POORT} is bezet. Draait het paneel al? Open dan http://localhost:{POORT}")
        webbrowser.open(f"http://localhost:{POORT}")
        return
    print(f"# AERATA bediening draait op http://localhost:{POORT}")
    print("# Laat dit venster open. Stoppen: Ctrl + C")
    if "--geen-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(f"http://localhost:{POORT}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n# gestopt")


if __name__ == "__main__":
    main()
