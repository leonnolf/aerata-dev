import type { APIRoute } from 'astro';
import { zoek } from '../../lib/toestellen';
import { status } from '../../lib/pi';
import { json } from '../../lib/http';

export const GET: APIRoute = async ({ url }) => {
  const t = await zoek(url.searchParams.get('id') ?? '');
  if (!t) return json({ fout: 'onbekend' }, 404);
  return json(await status(t));
};
