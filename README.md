# AERATA – development

Code voor **AERATA**, een interactieve installatie over adem voor **Transfo Intiem** (Zwevegem, 12 december 2026).
Bachelorproef Devine (Howest) · Margot Lievens, Luca Hauspie, Leon Nolf · logboek: https://mievens.github.io/bachelorproef-log

Bezoekers wekken de oude centrale opnieuw tot leven met drie handelingen:

| Post | Handeling | Sensor | Beamer |
|---|---|---|---|
| 1 · Vuur | kolen in de kachel gooien | ultrasone sensor HY-SRF05 | beamer1 |
| 2 · Koeling | hand op de koude plaat | aluminium op een touch-pin | beamer2 |
| 3 · Stoom | aan het wiel draaien | rotary encoder | beamer3 |

## Architectuur

```
 SENSOREN            ESP32-S3                 MAC (TouchDesigner)                       RASPBERRY PI'S            BEAMERS
 ──────────          ─────────                ───────────────────                       ──────────────            ───────
 ultrasoon ─┐                                 OSC In ─> 3 visuals ─> beamer1 ─┐
 encoder   ─┼──>  getallen 0–1  ──wifi──>                         ─> beamer2 ─┼─ execute1 ─> ffmpeg ──kabel──> switch ─┬─> Pi .201 ─HDMI─> beamer 1
 aluminium ─┘     20× per seconde   OSC                           ─> beamer3 ─┘  (stream/)   H.264, UDP 1234        ├─> Pi .202 ─HDMI─> beamer 2
                  UDP 8000                                                                                          └─> Pi .203 ─HDMI─> beamer 3
```

- **Inputs over wifi, beeld over kabel.** De ESP stuurt maar een paar getallen per seconde; daarvoor is wifi genoeg. Video over wifi gaf groene vlakken door verloren pakketjes, dus het beeld gaat via een switch.
- **Eigen netwerk.** Een UniFi Travel Router deelt de adressen uit (192.168.29.x). Internet is alleen nodig om iets te installeren (USB-tethering met een iPhone).
- **Geen OBS.** Met OBS zat er 4 à 5 s vertraging op het beeld. Nu geeft TouchDesigner de beelden rechtstreeks aan ffmpeg: **minder dan 0,5 s** van handeling tot beeld.

## Mappen

| Map | Wat | Draait op |
|---|---|---|
| `esp32/aerata_inputs/` | leest de drie sensoren en stuurt OSC | ESP32-S3 |
| `stream/` | `aerata_stream.py`: stuurt beamer1–3 naar de Pi's (plak in een Execute DAT) | Mac, in TouchDesigner |
| `pi/` | `aerata_pi_setup.sh`: maakt van een Pi een beamer-ontvanger · `aerata_vast_ip.sh`: geeft de Pi een vast IP | Raspberry Pi 3 B+ / Pi 5 |
| `bediening/` | bedieningspaneel in de browser: status, stream herstarten, testbeeld, afsluiten | Mac |

Het TouchDesigner-project met de visuals zit niet in deze repo.

## OSC-berichten (ESP32 → TouchDesigner, UDP-poort 8000)

| Adres | Waarde | Betekenis |
|---|---|---|
| `/aerata/vuur/energie` | 0.0 – 1.0 | +0.12 per kool, zakt 0.03 per seconde |
| `/aerata/vuur/kool` | 1 | één keer per kool |
| `/aerata/generator/energie` | 0.0 – 1.0 | 60 tikken per seconde = 1, bolt uit als je stopt |
| `/aerata/koeling/energie` | 0.0 – 1.0 | stijgt zolang er een hand op de plaat ligt |
| `/aerata/koeling/hand` | 0 of 1 | hand op de plaat |

De ESP stuurt naar het **broadcast-adres** (172.20.10.15 op een iPhone-hotspot), zodat elke Mac op het netwerk dezelfde waarden krijgt.

---

## Installatie

### 1. ESP32-S3 (sensoren)

Bedrading:

| Onderdeel | Pin ESP32-S3 |
|---|---|
| HY-SRF05 TRIG | 5 |
| HY-SRF05 ECHO | 6, via een spanningsdeler 1K/2K (de sensor werkt op 5V) |
| Encoder CLK / DT / SW | 15 / 16 / 17 |
| Aluminium plaat | 4 (touch-pin) |
| RGB-lampje op het board | 48 (brandt blauw bij een hand op de plaat) |

1. Open `esp32/aerata_inputs/aerata_inputs.ino` in de Arduino IDE.
2. Vul `WIFI_NAAM` en `WIFI_PASWOORD` in. Op een ander netwerk dan een iPhone-hotspot: pas ook `MAC_IP` aan (het broadcast-adres van dat netwerk, bv. `192.168.29.255`).
3. Board: **ESP32S3 Dev Module**. Gebruik je de USB-poort met label **USB**: *USB CDC On Boot* = Enabled. De poort **COM/UART**: Disabled.
4. Upload en open de Serial Monitor op **115200**. Je ziet `# wifi (terug) verbonden` en elke 200 ms de waarden.
5. **Kalibreer de plaat ter plaatse:** kijk naar `touch=` met en zonder hand, en zet `TOUCH_LEVEL` / `RELEASE_LEVEL` daartussen.

### 2. Raspberry Pi (één per beamer)

1. **Raspberry Pi Imager:** Raspberry Pi OS **Lite** (Pi 3 B+: 32-bit, Pi 5: 64-bit). Stel hostname, gebruiker (`transfo`) en wachtwoord in, en zet **SSH** aan.
2. Pi met een kabel aan de switch, aanzetten. Het IP staat op het scherm (`My IP address is …`).
3. De UniFi moet internet hebben (iPhone via USB-tethering). Op de Mac:
   ```bash
   scp pi/aerata_vast_ip.sh pi/aerata_pi_setup.sh transfo@192.168.29.XX:
   ssh transfo@192.168.29.XX
   ```
4. Op de Pi:
   ```bash
   sudo nmcli radio wifi off
   bash aerata_vast_ip.sh 201        # 201 = vuur, 202 = koeling, 203 = stoom
   ```
   Log in op het nieuwe IP en installeer de ontvanger. Valt de verbinding weg tijdens het downloaden, dan probeert deze regel het vanzelf opnieuw:
   ```bash
   until bash aerata_pi_setup.sh; do echo "== opnieuw =="; sleep 5; done
   sudo reboot
   ```
5. Na het herstarten wacht de Pi vanzelf op beeld. Controleren: `systemctl status aerata-beamer` → `active (running)`.

Wat het script doet: GStreamer installeren, een dienst `aerata-beamer` maken die bij het opstarten start en na een crash herstart, en de Pi opstarten **zonder bureaublad**. De Pi 3 pakt het beeld uit met zijn videochip (`v4l2h264dec`); een Pi 5 heeft geen H.264-chip en doet het met de processor (`avdec_h264`). Het script kiest zelf.

### 3. Mac (TouchDesigner + stream)

1. `brew install ffmpeg`
2. In TouchDesigner: een **OSC In CHOP** op poort 8000, en drie TOPs met de namen `beamer1`, `beamer2`, `beamer3` op **1280×720**.
3. Een **Execute DAT** met de inhoud van `stream/aerata_stream.py`. Zet **Start** en **Frame End** op On. Vul bovenaan `STREAMS` in:
   ```python
   STREAMS = [
       ('beamer1', '192.168.29.201', 1234),
       ('beamer2', '192.168.29.202', 1234),
       ('beamer3', '192.168.29.203', 1234),
   ]
   ```
4. In de Textport verschijnt per beamer `stream gestart naar …`.

### 4. Bedieningspaneel (optioneel)

Keuze: het Python-paneel hieronder, of de Astro-versie in `bediening-astro/` (zie de README daar).

```bash
python3 bediening/aerata_bediening.py
```
Opent `http://localhost:8765`. Per Pi: status (ontvanger, temperatuur, stroom), stream herstarten, testbeeld, herstarten, afsluiten. Geef elke Pi één keer een SSH-sleutel (knop **SSH-sleutel**, of `ssh-copy-id transfo@IP`).

---

## Opstarten (op de expo)

1. UniFi en switch aan.
2. De drie Pi's aan. Ze wachten vanzelf op beeld.
3. ESP32 aan. Die verbindt met de wifi.
4. Mac aan de lader, kabel in de switch. In een Terminal: `caffeinate -dimsu` (laat open: de Mac mag niet slapen).
5. TouchDesigner openen, tijdlijn op ▶, Frame End van de Execute DAT op On.

De volgorde van Pi's en TouchDesigner maakt niet uit: UDP stuurt gewoon, en een Pi die later opstart, krijgt binnen een halve seconde beeld.

## Afsluiten

```bash
ssh -t transfo@192.168.29.201 sudo shutdown now    # en .202, .203 (of: knop "Alle Pi's afsluiten" in het paneel)
```
Wacht tot het groene lampje van elke Pi stil is, dan pas de stroom eruit. Daarna TouchDesigner, switch en UniFi.

## Problemen oplossen

| Wat je ziet | Kijk na |
|---|---|
| Beamer zwart | Frame End aan? Klopt het IP in `STREAMS`? Op de Pi: `systemctl status aerata-beamer` |
| Beeld beweegt niet bij een sensor | Bewegen de waarden in de OSC In CHOP? Staat de ESP op hetzelfde netwerk als de Mac? |
| Groene vlekken of haperend beeld | Hangt alles met een kabel aan de switch? |
| Plaat reageert niet of altijd | Kalibreer `TOUCH_LEVEL` met de Serial Monitor |
| ESP valt uit (brownout) | Kortsluiting: de metalen achterkant van de encoder mag niets raken |
| Pi krijgt een ander IP | Vast IP instellen met `aerata_vast_ip.sh`, of een DHCP-reservering in de UniFi |

## Keuzes en metingen

| Test | Vertraging |
|---|---|
| OBS → mpv op de Pi | 5 s |
| mpv: elk beeld meteen tonen | 14 s |
| Laagste kwaliteit (426×240) | 3 s |
| OBS → tweede Mac | 5 s → de oorzaak was OBS, niet de Pi |
| ffmpeg (videochip Mac) → GStreamer zonder bureaublad | < 0,5 s |

Uitgebreid: zie de dev-blogposts in het logboek.

## Grenzen en nog te testen

- Gratis TouchDesigner: maximaal 1280 px breed, daarom 1280×720 per beamer.
- Een MacBook heeft maar 2 schermuitgangen, daarom een Pi per beamer.
- Pi 3 met bureaublad is te traag (24 i.p.v. 30 beelden/s, achterstand liep op): daarom zonder bureaublad.
- Nog te testen: 5 uur draaien, stroom en kabel eruit trekken, en of het MAC-adres van de Pi gelijk blijft na een herstart.
