// Lijst van toestellen (Pi's en Macs), bewaard in toestellen.json naast package.json.
import { readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

export type Model = 'pi3' | 'pi5' | 'mac';
export interface Toestel {
  id: string;
  naam: string;
  model: Model;
  gebruiker: string;
  ip: string;
  top: string;
}

const BESTAND = join(process.cwd(), 'toestellen.json');

const STANDAARD: Toestel[] = [
  { id: 'b1', naam: 'beamer1', model: 'pi3', gebruiker: 'transfo', ip: '192.168.29.201', top: 'beamer1' },
  { id: 'b2', naam: 'beamer2', model: 'pi3', gebruiker: 'transfo', ip: '192.168.29.202', top: 'beamer2' },
  { id: 'b3', naam: 'beamer3', model: 'pi5', gebruiker: 'transfo', ip: '192.168.29.203', top: 'beamer3' },
];

const IP_RE = /^\d{1,3}(\.\d{1,3}){3}$/;
const NAAM_RE = /^[A-Za-z0-9_.\-]{1,32}$/;
const MODELLEN = ['pi3', 'pi5', 'mac'];

export async function laad(): Promise<Toestel[]> {
  try {
    const data = JSON.parse(await readFile(BESTAND, 'utf-8'));
    if (Array.isArray(data)) return data;
  } catch (e: any) {
    if (e?.code !== 'ENOENT') console.log('# toestellen.json kon niet gelezen worden:', e?.message);
  }
  return STANDAARD.map((t) => ({ ...t }));
}

export async function bewaar(lijst: Toestel[]) {
  await writeFile(BESTAND, JSON.stringify(lijst, null, 2), 'utf-8');
}

export async function zoek(id: string) {
  return (await laad()).find((t) => t.id === id) ?? null;
}

/** Geeft { lijst } of { fout } terug. */
export function controleer(invoer: unknown): { lijst?: Toestel[]; fout?: string } {
  if (!Array.isArray(invoer) || invoer.length > 20) return { fout: 'Ongeldige lijst.' };
  const schoon: Toestel[] = [];
  const ids = new Set<string>();
  for (let i = 0; i < invoer.length; i++) {
    const t = invoer[i];
    if (!t || typeof t !== 'object') return { fout: `Rij ${i + 1} is ongeldig.` };
    const r: Toestel = {
      id: String(t.id || `t${i}`).slice(0, 16),
      naam: String(t.naam ?? '').trim(),
      model: String(t.model ?? 'pi3') as Model,
      gebruiker: String(t.gebruiker ?? '').trim(),
      ip: String(t.ip ?? '').trim(),
      top: String(t.top ?? '').trim(),
    };
    if (!NAAM_RE.test(r.naam)) return { fout: `Rij ${i + 1}: naam mag alleen letters, cijfers, - _ . bevatten.` };
    if (!MODELLEN.includes(r.model)) return { fout: `Rij ${i + 1}: onbekend model.` };
    if (r.gebruiker && !NAAM_RE.test(r.gebruiker)) return { fout: `Rij ${i + 1}: gebruikersnaam is ongeldig.` };
    if (r.ip && !IP_RE.test(r.ip)) return { fout: `Rij ${i + 1}: IP moet zo zijn: 192.168.29.50` };
    if (r.top && !NAAM_RE.test(r.top)) return { fout: `Rij ${i + 1}: TOP-naam is ongeldig.` };
    while (ids.has(r.id)) r.id += 'x';
    ids.add(r.id);
    schoon.push(r);
  }
  return { lijst: schoon };
}
