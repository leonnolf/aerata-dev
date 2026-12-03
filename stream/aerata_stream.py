# AERATA – beelden uit TouchDesigner rechtstreeks naar de Pi's, zonder OBS.
#
# Plak dit in een Execute DAT (zet "Start" en "Frame End" aan).
# Elke TOP in STREAMS gaat via ffmpeg (videochip van de Mac) en UDP naar één Pi.
# Op de Pi speelt GStreamer het af (zie de handleiding in het gesprek).
#
# Nodig: ffmpeg via Homebrew  ->  in de Terminal:  brew install ffmpeg

import subprocess
import threading
import queue
import numpy as np

# ---------------- PAS DIT AAN ----------------
FFMPEG = '/opt/homebrew/bin/ffmpeg'   # in de Terminal: `which ffmpeg` geeft het juiste pad
FPS    = 30
BITRATE = '4M'
STREAMS = [
    # (naam van de TOP in TD,  IP van de Pi,     poort)
    ('beamer1', '192.168.29.50', 1234),
]
RETRY_SECONDS = 2                     # zo vaak opnieuw proberen als een Pi niet antwoordt
# ---------------------------------------------


class Sender:
    def __init__(self, top_name, ip, port):
        self.top_name = top_name
        self.ip = ip
        self.port = port
        self.proc = None
        self.thread = None
        self.q = None
        self.size = None
        self.last_try = -1e9
        self.last_sent = -1e9

    def _cmd(self, w, h):
        url = f'udp://{self.ip}:{self.port}?pkt_size=1316'
        return [
            FFMPEG, '-hide_banner', '-loglevel', 'error',
            # invoer: ruwe RGBA-beelden van TouchDesigner via stdin
            '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{w}x{h}', '-r', str(FPS), '-i', '-',
            # TD levert de rijen van onder naar boven -> omdraaien
            '-vf', 'vflip,format=yuv420p',
            # encoderen met de videochip, zonder B-frames: zo weinig mogelijk vertraging
            '-c:v', 'h264_videotoolbox', '-realtime', '1',
            '-b:v', BITRATE, '-g', str(FPS // 2), '-bf', '0',
            '-flush_packets', '1',
            '-f', 'mpegts', url,
        ]

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, w, h, now):
        self.stop()
        self.last_try = now
        self.size = (w, h)
        try:
            self.proc = subprocess.Popen(self._cmd(w, h), stdin=subprocess.PIPE)
        except Exception as e:
            print(f'[{self.top_name}] ffmpeg start niet: {e}')
            self.proc = None
            return
        self.q = queue.Queue(maxsize=1)
        self.thread = threading.Thread(target=self._run, args=(self.proc, self.q), daemon=True)
        self.thread.start()
        print(f'[{self.top_name}] stream gestart naar {self.ip}:{self.port} ({w}x{h})')

    def push(self, arr):
        if self.q is None:
            return
        try:
            self.q.put_nowait(arr)
        except queue.Full:
            pass  # te traag? frame overslaan in plaats van vertraging op te bouwen

    @staticmethod
    def _run(proc, q):
        while True:
            arr = q.get()
            if arr is None:
                break
            x = arr * 255.0
            np.clip(x, 0, 255, out=x)
            try:
                proc.stdin.write(x.astype(np.uint8).tobytes())
            except Exception:
                break  # ffmpeg is gestopt (Pi weg); onFrameEnd start hem opnieuw

    def stop(self):
        if self.q is not None:
            try:
                self.q.get_nowait()
            except queue.Empty:
                pass
            self.q.put_nowait(None)
        if self.proc is not None:
            try:
                self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.terminate()
                self.proc.wait(timeout=1)
            except Exception:
                self.proc.kill()
        self.proc = None
        self.q = None


def _senders():
    # Pas je STREAMS aan (ander IP, andere TOP), dan worden de oude streams
    # gestopt en nieuwe gemaakt met de nieuwe instellingen.
    s = me.fetch('senders', None, storeDefault=False)
    cfg = me.fetch('config', None, storeDefault=False)
    if s is None or cfg != list(STREAMS):
        for old in (s or []):
            old.stop()
        s = [Sender(*c) for c in STREAMS]
        me.store('senders', s)
        me.store('config', list(STREAMS))
    return s


def onStart():
    for s in _senders():
        s.stop()
    return


def onFrameEnd(frame):
    now = absTime.seconds
    for s in _senders():
        top = op(s.top_name)
        if top is None:
            continue
        w, h = top.width, top.height

        # (her)starten als ffmpeg niet draait of de resolutie veranderd is
        if not s.running() or s.size != (w, h):
            if now - s.last_try >= RETRY_SECONDS:
                s.start(w, h, now)
            continue

        # TD draait op 60 fps; stuur maar FPS beelden per seconde door
        if now - s.last_sent < 0.9 / FPS:
            continue
        s.last_sent = now

        arr = top.numpyArray(delayed=True)   # delayed: laat TD niet wachten op de videokaart
        if arr is not None and arr.shape[0] == h and arr.shape[1] == w:
            s.push(arr[:, :, :4])
    return


def onExit():
    for s in _senders():
        s.stop()
    me.unstore('senders')
    me.unstore('config')
    return


# ---- opslaan zonder foutmelding (streams even buiten de storage houden) ----
# Zet bij deze Execute DAT ook "Project Pre Save" en "Project Post Save" op On.
_HOLD = {}

def onProjectPreSave():
    _HOLD['senders'] = me.fetch('senders', None, storeDefault=False)
    _HOLD['config'] = me.fetch('config', None, storeDefault=False)
    me.unstore('senders')
    me.unstore('config')
    return

def onProjectPostSave():
    if _HOLD.get('senders') is not None:
        me.store('senders', _HOLD['senders'])
        me.store('config', _HOLD['config'])
    _HOLD.clear()
    return
