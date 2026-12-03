const POORT = 8765;

export function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' },
  });
}

/** Alleen verzoeken vanaf het paneel zelf (zelfde regel als het Python-paneel). */
export function eigenHerkomst(request: Request) {
  const o = request.headers.get('origin');
  return o === null || o === `http://localhost:${POORT}` || o === `http://127.0.0.1:${POORT}`;
}

export async function leesJson(request: Request) {
  try {
    const tekst = await request.text();
    if (tekst.length > 100_000) return null;
    return JSON.parse(tekst || '{}');
  } catch {
    return null;
  }
}
