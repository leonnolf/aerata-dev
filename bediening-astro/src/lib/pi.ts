// Alles wat met de Pi's praat: ping, SSH, testbeeld. Geen shell: altijd een lijst met argumenten.
import { execFile, spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { laad, type Toestel } from './toestellen';

const STREAM_POORT = 1234;

interface Uitvoer { code: number; uit: string }

function run(cmd: string, args: string[], timeoutMs: number): Promise<Uitvoer> {
  return new Promise((resolve) => {
    execFile(cmd, args, { timeout: timeoutMs, encoding: 'utf-8' }, (err: any, stdout, stderr) => {
      const uit = `${stdout ?? ''}${stderr ?? ''}`.trim();
      if (!err) return resolve({ code: 0, uit });
      if (err.code === 'ENOENT') return resolve({ code: 997, uit: `${cmd} niet gevonden op deze computer.` });
      if (err.killed) return resolve({ code: 998, uit: 'Geen antwoord (time-out).' });
      resolve({ code: typeof err.code === 'number' ? err.code : 1, uit });
    });
  });
}

export async function ping(ip: string) {
  if (!ip) return false;
  const args = process.platform === 'darwin' ? ['-c', '1', '-t', '1', ip] : ['-c', '1', '-W', '1', ip];
  return (await run('ping', args, 3000)).code === 0;
}

export function ssh(t: Toestel, opdracht: string, timeoutMs = 8000) {
  if (!t.ip || !t.gebruiker) return Promise.resolve<Uitvoer>({ code: 999, uit: 'Geen IP of gebruiker ingevuld.' });
  return run(
    'ssh',
    ['-o', 'BatchMode=yes', '-o', 'ConnectTimeout=3', '-o', 'StrictHostKeyChecking=accept-new', `${t.gebruiker}@${t.ip}`, opdracht],
    timeoutMs,
  );
}

function sshFout(uit: string) {
  const u = uit.toLowerCase();
  if (u.includes('permission denied')) return 'geen_sleutel';
  if (u.includes('host key verification failed') || u.includes('remote host identification has changed')) return 'sleutel_veranderd';
  return 'ssh_fout';
}

function ffmpegPad() {
  for (const p of ['/opt/homebrew/bin/ffmpeg', '/usr/local/bin/ffmpeg', '/usr/bin/ffmpeg']) if (existsSync(p)) return p;
  return null;
}

let drawtext: boolean | null = null;
async function kanDrawtext(ff: string) {
  if (drawtext === null) drawtext = ((await run(ff, ['-hide_banner', '-filters'], 5000)).uit).includes(' drawtext ');
  return drawtext;
}

function lettertype() {
  return [
    '/System/Library/Fonts/Supplemental/Arial.ttf',
    '/Library/Fonts/Arial.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
  ].find(existsSync) ?? null;
}

export async function testbeeld(t: Toestel, nummer?: number, seconden = 10): Promise<[boolean, string]> {
  const ff = ffmpegPad();
  if (!ff) return [false, 'ffmpeg niet gevonden. Typ in de Terminal: brew install ffmpeg'];
  if (!t.ip) return [false, 'Geen IP ingevuld.'];
  const vf: string[] = [];
  if (await kanDrawtext(ff)) {
    let tekst = (t.naam || 'beamer').replace(/[:']/g, ' ');
    if (nummer !== undefined) tekst = `${nummer}  ${tekst}`;
    const font = lettertype();
    let deel = `drawtext=text='${tekst}':fontsize=140:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=30:x=(w-tw)/2:y=(h-th)/2`;
    if (font) deel += `:fontfile=${font}`;
    vf.push('-vf', deel);
  }
  const mac = process.platform === 'darwin';
  const args = [
    '-hide_banner', '-loglevel', 'error', '-re',
    '-f', 'lavfi', '-i', 'testsrc=size=1280x720:rate=30', ...vf,
    '-t', String(seconden),
    '-c:v', mac ? 'h264_videotoolbox' : 'libx264',
    ...(mac ? ['-realtime', '1'] : ['-preset', 'ultrafast', '-tune', 'zerolatency']),
    '-b:v', '4M', '-g', '15', '-bf', '0', '-pix_fmt', 'yuv420p',
    '-f', 'mpegts', `udp://${t.ip}:${STREAM_POORT}?pkt_size=1316`,
  ];
  try {
    const p = spawn(ff, args, { stdio: 'ignore', detached: true });
    p.on('error', () => {});
    p.unref();
  } catch (e: any) {
    return [false, `Testbeeld kon niet starten: ${e?.message}`];
  }
  return [true, `Testbeeld ${seconden} s naar ${t.ip}`];
}

async function openSleutelTerminal(t: Toestel): Promise<[boolean, string]> {
  if (process.platform !== 'darwin') return [false, 'Dit werkt alleen op een Mac.'];
  const doel = `${t.gebruiker}@${t.ip}`;
  const regel = `test -f ~/.ssh/id_ed25519 || ssh-keygen -t ed25519 -N '' -f ~/.ssh/id_ed25519; ssh-copy-id -i ~/.ssh/id_ed25519.pub ${doel}`;
  const script = `tell application "Terminal"\nactivate\ndo script "${regel}"\nend tell`;
  const r = await run('osascript', ['-e', script], 10000);
  if (r.code !== 0) return [false, `Kon Terminal niet openen: ${r.uit}`];
  return [true, 'Terminal geopend. Typ daar het wachtwoord van de Pi (je ziet niets verschijnen, dat is normaal).'];
}

export async function status(t: Toestel) {
  const s: Record<string, any> = { id: t.id, online: false, ssh: null, dienst: null, temp: null, throttled: null, fout: null };
  if (!t.ip) { s.fout = 'geen_ip'; return s; }
  s.online = await ping(t.ip);
  if (t.model === 'mac' || !s.online) return s;
  const { code, uit } = await ssh(t, 'systemctl is-active aerata-beamer; vcgencmd measure_temp; vcgencmd get_throttled', 8000);
  if (code === 0 || code === 3 || uit.includes('temp=')) {
    s.ssh = true;
    const regels = uit.split('\n');
    if (regels.length) s.dienst = regels[0].trim();
    const temp = uit.match(/temp=([\d.]+)/);
    if (temp) s.temp = parseFloat(temp[1]);
    const thr = uit.match(/throttled=(0x[0-9a-fA-F]+)/);
    if (thr) s.throttled = parseInt(thr[1], 16);
  } else {
    s.ssh = false;
    s.fout = code < 990 ? sshFout(uit) : 'ssh_fout';
  }
  return s;
}

const ACTIES: Record<string, [string, string]> = {
  herstart_stream: ['sudo -n systemctl restart aerata-beamer', 'Stream herstart'],
  stop_stream: ['sudo -n systemctl stop aerata-beamer', 'Stream gestopt'],
  start_stream: ['sudo -n systemctl start aerata-beamer', 'Stream gestart'],
  herstart: ['sudo -n reboot', 'Pi herstart, even geduld'],
  afsluiten: ['sudo -n shutdown now', 'Pi sluit af. Wacht tot het groene lampje stil is voor je de stroom eruit trekt.'],
  fan: ['sudo -n pinctrl FAN_PWM op dl; sleep 5; sudo -n pinctrl FAN_PWM a0', 'Ventilator 5 s op volle kracht'],
};

export async function actie(t: Toestel, naam: string): Promise<[boolean, string]> {
  if (naam === 'test') return testbeeld(t);
  if (naam === 'sleutel') {
    if (!t.ip || !t.gebruiker) return [false, 'Vul eerst IP en gebruiker in.'];
    return openSleutelTerminal(t);
  }
  if (t.model === 'mac') return [false, 'Bij een Mac kan je alleen een testbeeld sturen.'];
  if (!(naam in ACTIES)) return [false, 'Onbekende actie.'];
  if (naam === 'fan' && t.model !== 'pi5') return [false, 'De fantest is alleen voor een Pi 5.'];
  const [opdracht, okTekst] = ACTIES[naam];
  const { code, uit } = await ssh(t, opdracht, 15000);
  // bij herstart/afsluiten valt de verbinding weg: normaal
  if ((naam === 'herstart' || naam === 'afsluiten') && (code === 0 || code === 255) && !uit.toLowerCase().includes('permission denied')) return [true, okTekst];
  if (code === 0) return [true, okTekst];
  if (uit.includes('password is required') || uit.includes('a terminal is required')) return [false, 'sudo vraagt een wachtwoord op deze Pi.'];
  if (sshFout(uit) === 'geen_sleutel') return [false, "Geen SSH-sleutel op deze Pi. Klik op 'SSH-sleutel'."];
  return [false, uit.slice(-200) || `Mislukt (code ${code})`];
}

export async function voorAlle(naam: string, nummerTest = false) {
  const lijst = await laad();
  const taken = lijst.map(async (t, i) => {
    if (!t.ip) return null;
    if (nummerTest) {
      const [ok, bericht] = await testbeeld(t, i + 1);
      return { naam: t.naam, ok, bericht };
    }
    if (t.model === 'mac') return null;
    const [ok, bericht] = await actie(t, naam);
    return { naam: t.naam, ok, bericht };
  });
  return (await Promise.all(taken)).filter(Boolean);
}
