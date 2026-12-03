import type { APIRoute } from 'astro';
import { voorAlle } from '../../lib/pi';
import { eigenHerkomst, json, leesJson } from '../../lib/http';

export const POST: APIRoute = async ({ request }) => {
  if (!eigenHerkomst(request)) return json({ fout: 'niet toegestaan' }, 403);
  const data = await leesJson(request);
  if (data === null) return json({ fout: 'ongeldige gegevens' }, 400);
  const naam = String(data.actie ?? '');
  if (naam === 'test') return json({ resultaten: await voorAlle('test', true) });
  if (!['herstart_stream', 'afsluiten', 'herstart'].includes(naam)) return json({ fout: 'onbekende actie' }, 400);
  return json({ resultaten: await voorAlle(naam) });
};
