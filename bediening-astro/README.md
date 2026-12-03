# AERATA bediening (Astro)

Zelfde bedieningspaneel als `../bediening/aerata_bediening.py`, nu als Astro-project (server-modus met de Node-adapter).
Het Python-paneel blijft werken; kies er één.

## Starten
Nodig: Node.js 22 of nieuwer.

```bash
cd bediening-astro
npm install          # alleen de eerste keer
npm run start        # bouwt en start op http://localhost:8765
```
Of dubbelklik op `start_bediening.command`. Stoppen: Ctrl + C.

Tijdens het werken aan de code: `npm run dev` (herlaadt vanzelf).

## Hoe het zit
| Bestand | Wat |
|---|---|
| `src/pages/index.astro` | de pagina |
| `src/styles/paneel.css`, `public/paneel.js` | opmaak en knoppen (zelfde als in het Python-paneel) |
| `src/pages/api/*.ts` | `toestellen`, `status`, `actie`, `alles`: de API |
| `src/lib/pi.ts` | ping, SSH, testbeeld (ffmpeg), acties op de Pi |
| `src/lib/toestellen.ts` | lijst van toestellen en controle van de invoer |
| `toestellen.json` | wordt aangemaakt bij het opslaan (staat in .gitignore) |

Het paneel luistert alleen op `127.0.0.1`, en POST-verzoeken van andere websites worden geweigerd.
SSH-sleutel per Pi: knop "SSH-sleutel" in het paneel, zoals bij het Python-paneel.
