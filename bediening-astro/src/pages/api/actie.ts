import type { APIRoute } from 'astro';
import { zoek } from '../../lib/toestellen';
import { actie } from '../../lib/pi';
import { eigenHerkomst, json, leesJson } from '../../lib/http';

export const POST: APIRoute = async ({ request }) => {
  if (!eigenHerkomst(request)) return json({ fout: 'niet toegestaan' }, 403);
  const data = await leesJson(request);
  if (data === null) return json({ fout: 'ongeldige gegevens' }, 400);
  const t = await zoek(String(data.id ?? ''));
  if (!t) return json({ ok: false, bericht: 'Onbekend toestel.' }, 404);
  const [ok, bericht] = await actie(t, String(data.actie ?? ''));
  return json({ ok, bericht });
};
