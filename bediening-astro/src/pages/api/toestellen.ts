import type { APIRoute } from 'astro';
import { bewaar, controleer, laad } from '../../lib/toestellen';
import { eigenHerkomst, json, leesJson } from '../../lib/http';

export const GET: APIRoute = async () => json(await laad());

export const POST: APIRoute = async ({ request }) => {
  if (!eigenHerkomst(request)) return json({ fout: 'niet toegestaan' }, 403);
  const data = await leesJson(request);
  if (data === null) return json({ fout: 'ongeldige gegevens' }, 400);
  const { lijst, fout } = controleer(data);
  if (fout || !lijst) return json({ fout }, 400);
  await bewaar(lijst);
  return json(lijst);
};
