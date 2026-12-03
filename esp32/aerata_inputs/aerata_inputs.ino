/*
  AERATA – demo van de drie inputs op één ESP32-S3, via wifi (OSC) naar TouchDesigner
  Ultrasoon: TRIG 5, ECHO 6 (via 1K/2K)   Encoder: CLK 15, DT 16, SW 17   Folie: 4
  Board: ESP32S3 Dev Module · USB CDC On Boot: Enabled · Serial Monitor op 115200 baud
  Lampje: het RGB-lampje op het board (GPIO48) brandt blauw zolang je hand op de folie ligt

  Stuurt 20x per seconde naar alle Macs op de hotspot (OSC broadcast, UDP-poort 8000):
    /aerata/vuur/energie       0.0 – 1.0
    /aerata/generator/energie  0.0 – 1.0
    /aerata/koeling/energie    0.0 – 1.0
    /aerata/koeling/hand       0 of 1
    /aerata/vuur/kool          1   (één keer per kool)
*/

#include <WiFi.h>
#include <WiFiUdp.h>

// ---------------- wifi: PAS DIT AAN ----------------
const char*     WIFI_NAAM     = "JOUW_WIFI";         // naam van je hotspot, exact (hoofdletters!)
const char*     WIFI_PASWOORD = "JOUW_WACHTWOORD";   // wachtwoord van je hotspot
// Naar ALLE toestellen op de iPhone-hotspot tegelijk (broadcast), zodat 3 Macs dezelfde inputs krijgen.
// Een iPhone-hotspot is altijd 172.20.10.x, dus dit adres hoef je niet aan te passen.
IPAddress       MAC_IP(172, 20, 10, 15);             // broadcast-adres van de hotspot
const uint16_t  OSC_POORT     = 8000;                // poort van de OSC In CHOP in TouchDesigner

// ---------------- pinnen ----------------
const int PIN_TRIG  = 5;
const int PIN_ECHO  = 6;    // via 1K/2K
const int PIN_CLK   = 15;
const int PIN_DT    = 16;
const int PIN_SW    = 17;
const int PIN_TOUCH = 4;
const int PIN_LED   = 48;   // RGB-lampje op het board (WS2812)

// ---------------- kachel (ultrasoon) ----------------
const float         COAL_ENERGY = 0.12;   // energie per kool
const float         FIRE_DECAY  = 0.03;   // per seconde
const float         NEAR_CM     = 12.0;   // dichter dan dit = kool
const float         FAR_CM      = 15.0;   // pas weer klaar als het verder is dan dit
const unsigned long COAL_GAP_MS = 400;    // twee kolen niet sneller dan dit na elkaar
const unsigned long SONAR_EVERY = 60;     // ms tussen twee metingen

// ---------------- stoomkraan (encoder) ----------------
const float COUNTS_FULL = 60.0;   // tellen per seconde voor G = 1
const float GEN_RISE    = 3.0;    // hoe snel G volgt
const float GEN_DECAY   = 0.15;   // uitbollen als je stopt (per seconde)

// ---------------- plaat (folie) ----------------
const float TOUCH_LEVEL   = 90000;  // cap hoger dan dit = hand erop
const float RELEASE_LEVEL = 88000;  // cap lager dan dit = hand eraf
const int   ON_COUNT      = 3;      // zoveel metingen na elkaar boven TOUCH_LEVEL voor aan
const int   OFF_COUNT     = 5;      // zoveel metingen na elkaar onder RELEASE_LEVEL voor uit
const float COOL_RISE     = 0.35;
const float COOL_FALL     = 0.20;

// ---------------- OSC ----------------
WiFiUDP udp;
unsigned long lastWifiTry = 0;

// Eén OSC-bericht met één getal (float) versturen. Geen bibliotheek nodig.
void sendOsc(const char* address, float value) {
  if (WiFi.status() != WL_CONNECTED) return;
  uint8_t buf[64];
  int n = 0;
  int len = strlen(address);
  if (len > 40) return;
  memcpy(buf, address, len); n = len;
  do { buf[n++] = 0; } while (n % 4);            // adres aanvullen tot een veelvoud van 4
  buf[n++] = ','; buf[n++] = 'f'; buf[n++] = 0; buf[n++] = 0;   // type: één float
  uint32_t u; memcpy(&u, &value, 4);
  buf[n++] = (u >> 24) & 0xFF; buf[n++] = (u >> 16) & 0xFF;     // big-endian
  buf[n++] = (u >> 8) & 0xFF;  buf[n++] = u & 0xFF;
  udp.beginPacket(MAC_IP, OSC_POORT);
  udp.write(buf, n);
  udp.endPacket();
}

// Meldt in de Serial Monitor WAAROM de wifi wegvalt (redencode) en wanneer hij terug is.
//   200 = signaal kwijt (gsm te ver / hotspot even weg)   201 = hotspot niet gevonden
//   15  = verkeerd wachtwoord                            8   = hotspot heeft de ESP losgelaten
void onWifiEvent(WiFiEvent_t event, WiFiEventInfo_t info) {
  if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    Serial.printf("# wifi verbroken, reden %d\n", info.wifi_sta_disconnected.reason);
  } else if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP) {
    Serial.print("# wifi (terug) verbonden, IP van de ESP32 = "); Serial.println(WiFi.localIP());
  }
}

void connectWifi() {
  Serial.print("# verbinden met wifi "); Serial.println(WIFI_NAAM);
  WiFi.onEvent(onWifiEvent);
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);                          // geen stroombesparing: minder vertraging
  WiFi.setAutoReconnect(true);                   // ESP verbindt zelf opnieuw als de wifi even wegvalt
  WiFi.begin(WIFI_NAAM, WIFI_PASWOORD);
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 10000) { delay(250); Serial.print("."); }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("# verbonden, IP van de ESP32 = "); Serial.println(WiFi.localIP());
  } else {
    Serial.println("# geen wifi, ik probeer het straks opnieuw");
  }
  lastWifiTry = millis();
}

// ---------------- encoder ----------------
volatile long    encCount = 0;
volatile uint8_t encState = 0;
void IRAM_ATTR onEncoder() {
  static const int8_t table[16] = {0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0};
  encState = ((encState << 2) | (digitalRead(PIN_CLK) << 1) | digitalRead(PIN_DT)) & 0x0F;
  encCount += table[encState];
}

// ---------------- toestand ----------------
float fire = 0, gen = 0, cool = 0;
int   coal = 0;
float cm = -1;
bool  near = false;
unsigned long lastCoalMs = 0, lastSonarMs = 0, lastSendMs = 0, lastMs = 0;
long  lastCount = 0;
float countRate = 0;
float touchVal = 0;
bool  touching = false;
int   onCount = 0, offCount = 0;
bool  swWasDown = false;

// RGB-lampje op het board aan/uit zetten
void setLed(uint8_t r, uint8_t g, uint8_t b) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  rgbLedWrite(PIN_LED, r, g, b);
#else
  neopixelWrite(PIN_LED, r, g, b);
#endif
}

float clamp01(float v) { return v < 0 ? 0 : (v > 1 ? 1 : v); }

float readCm() {
  digitalWrite(PIN_TRIG, LOW);  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH); delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  unsigned long us = pulseIn(PIN_ECHO, HIGH, 25000);
  if (us == 0) return -1;            // geen antwoord
  return us / 58.0;
}

float readTouch() {
  long sum = 0;
  for (int i = 0; i < 8; i++) sum += touchRead(PIN_TOUCH);
  return sum / 8.0;
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_CLK, INPUT_PULLUP);
  pinMode(PIN_DT, INPUT_PULLUP);
  pinMode(PIN_SW, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_CLK), onEncoder, CHANGE);
  attachInterrupt(digitalPinToInterrupt(PIN_DT), onEncoder, CHANGE);
  setLed(0, 0, 0);
  delay(500);
  touchVal = readTouch();
  Serial.println("# AERATA demo gestart");
  connectWifi();
  lastMs = millis();
}

void loop() {
  unsigned long now = millis();
  float dt = (now - lastMs) / 1000.0;
  if (dt <= 0) dt = 0.001;
  lastMs = now;

  // ---- kachel: ultrasoon ----
  if (now - lastSonarMs >= SONAR_EVERY) {
    lastSonarMs = now;
    cm = readCm();
    bool isNear = (cm > 0 && cm < NEAR_CM);
    bool isFar  = (cm < 0 || cm > FAR_CM);
    if (!near && isNear) {
      near = true;
      if (now - lastCoalMs >= COAL_GAP_MS) {
        lastCoalMs = now;
        coal++;
        fire = clamp01(fire + COAL_ENERGY);
        Serial.println("COAL");
        sendOsc("/aerata/vuur/kool", 1.0);
      }
    } else if (near && isFar) {
      near = false;
    }
  }
  fire = clamp01(fire - FIRE_DECAY * dt);

  // ---- stoomkraan: encoder ----
  noInterrupts();
  long c = encCount;
  interrupts();
  long delta = c - lastCount;
  lastCount = c;
  float rate = abs(delta) / dt;                       // tellen per seconde, beide richtingen
  countRate += (rate - countRate) * clamp01(dt * 4);  // wat gladstrijken
  float target = clamp01(countRate / COUNTS_FULL);
  if (target > gen) gen += (target - gen) * clamp01(GEN_RISE * dt);
  else              gen = clamp01(gen - GEN_DECAY * dt);

  // knop van de encoder: alles terug op nul
  bool swDown = digitalRead(PIN_SW) == LOW;
  if (swDown && !swWasDown) {
    fire = 0; gen = 0; cool = 0; coal = 0;
    Serial.println("# reset");
  }
  swWasDown = swDown;

  // ---- plaat: folie ----
  touchVal = touchVal * 0.5 + readTouch() * 0.5;     // klein beetje gladstrijken
  bool was = touching;
  if (!touching) {
    onCount = (touchVal > TOUCH_LEVEL) ? onCount + 1 : 0;
    if (onCount >= ON_COUNT) { touching = true; onCount = 0; offCount = 0; }
  } else {
    offCount = (touchVal < RELEASE_LEVEL) ? offCount + 1 : 0;
    if (offCount >= OFF_COUNT) { touching = false; offCount = 0; onCount = 0; }
  }
  if (touching != was) {
    Serial.println(touching ? "HAND" : "HAND_WEG");
    if (touching) setLed(0, 0, 60);   // blauw = hand op de plaat
    else          setLed(0, 0, 0);
  }

  if (touching) cool = clamp01(cool + COOL_RISE * dt);
  else          cool = clamp01(cool - COOL_FALL * dt);

  // ---- wifi: de ESP verbindt zelf opnieuw (autoReconnect). Lukt dat na 20 s nog niet, dan duwen we even. ----
  if (WiFi.status() == WL_CONNECTED) {
    lastWifiTry = now;
  } else if (now - lastWifiTry > 20000) {
    lastWifiTry = now;
    Serial.println("# nog altijd geen wifi, opnieuw proberen");
    WiFi.reconnect();
  }

  // ---- 20x per seconde naar TouchDesigner ----
  if (now - lastSendMs >= 50) {
    lastSendMs = now;
    sendOsc("/aerata/vuur/energie",      fire);
    sendOsc("/aerata/generator/energie", gen);
    sendOsc("/aerata/koeling/energie",   cool);
    sendOsc("/aerata/koeling/hand",      touching ? 1.0 : 0.0);
  }

  // ---- debug in de Serial Monitor (5x per seconde) ----
  static unsigned long lastPrintMs = 0;
  if (now - lastPrintMs >= 200) {
    lastPrintMs = now;
    Serial.printf("cm=%.1f  vuur=%.2f  kolen=%d  gen=%.2f  touch=%.0f  hand=%d  koel=%.2f\n",
                  cm, fire, coal, gen, touchVal, touching ? 1 : 0, cool);
  }
}