let toestellen = [];
const laatst = {};
const statussen = {};

function el(tag, attr = {}, ...kids){
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attr)){
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}

let meldTimer;
function meld(tekst){
  const m = document.getElementById('melding');
  m.textContent = tekst; m.classList.add('toon');
  clearTimeout(meldTimer); meldTimer = setTimeout(() => m.classList.remove('toon'), 4500);
}

async function api(pad, data){
  const opt = data === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)};
  const r = await fetch(pad, opt);
  return r.json();
}

const MODELNAAM = {pi3:'Pi 3', pi5:'Pi 5', mac:'Mac'};

function beoordeel(t, s){
  if (!s) return {kleur:'', tekst:'bezig…'};
  if (!t.ip) return {kleur:'let', tekst:'geen IP'};
  if (!s.online) return {kleur:'fout', tekst:'niet bereikbaar'};
  if (t.model === 'mac') return {kleur:'ok', tekst:'bereikbaar'};
  if (s.ssh === false) return {kleur:'let', tekst: s.fout === 'geen_sleutel' ? 'geen SSH-sleutel' : 'SSH lukt niet'};
  if (s.dienst !== 'active') return {kleur:'fout', tekst:'ontvanger staat uit'};
  if (s.temp != null && s.temp >= 75) return {kleur:'fout', tekst:'te warm'};
  if (s.throttled && (s.throttled & 0xF)) return {kleur:'fout', tekst:'te weinig stroom'};
  return {kleur:'ok', tekst:'alles in orde'};
}

function stroomTekst(v){
  if (v == null) return ['–',''];
  if (v === 0) return ['in orde','ok'];
  if (v & 0x1) return ['te weinig, nu','fout'];
  if (v & 0x4) return ['vertraagd, nu','fout'];
  if (v & 0x10000) return ['ooit te weinig sinds opstart','let'];
  return ['0x' + v.toString(16),'let'];
}

function tijdGeleden(ms){
  if (!ms) return 'nog nooit';
  const s = Math.round((Date.now() - ms) / 1000);
  if (s < 10) return 'net nog';
  if (s < 90) return s + ' s geleden';
  return Math.round(s / 60) + ' min geleden';
}

function tekenKaarten(){
  const doos = document.getElementById('kaarten');
  doos.replaceChildren();
  for (const t of toestellen){
    const s = statussen[t.id];
    const oordeel = beoordeel(t, s);
    const feiten = el('dl', {class:'feiten'});
    const voeg = (k, v, kl) => { feiten.append(el('dt', {}, k), el('dd', {}, kl ? el('span', {class:'lab ' + kl}, v) : v)); };
    voeg('Status', oordeel.tekst, oordeel.kleur || null);
    if (t.model !== 'mac'){
      voeg('Ontvanger', s && s.dienst ? s.dienst : '–', s && s.dienst ? (s.dienst === 'active' ? 'ok' : 'fout') : null);
      const tk = s && s.temp != null ? (s.temp >= 75 ? 'fout' : s.temp >= 65 ? 'let' : 'ok') : null;
      voeg('Temperatuur', s && s.temp != null ? s.temp.toFixed(1) + ' °C' : '–', tk);
      const [st, sk] = stroomTekst(s ? s.throttled : null);
      voeg('Stroom', st, sk || null);
    }
    voeg('Laatst gezien', tijdGeleden(laatst[t.id]));

    const knoppen = el('div', {class:'knoppen'});
    const knop = (label, a, kl, vraag) => knoppen.append(el('button', {class: kl || '', onclick: e => doe(t, a, e.target, vraag)}, label));
    knop('Testbeeld', 'test');
    if (t.model !== 'mac'){
      knop('Stream herstarten', 'herstart_stream');
      knop('Stop', 'stop_stream');
      knop('Start', 'start_stream');
      if (t.model === 'pi5') knop('Fantest', 'fan');
      knop('Pi herstarten', 'herstart', '', 'Pi ' + t.naam + ' herstarten?');
      knop('Afsluiten', 'afsluiten', 'gevaar', 'Pi ' + t.naam + ' afsluiten? Daarna moet je de stroom eruit en terug in steken om hem weer aan te zetten.');
      knop('SSH-sleutel', 'sleutel');
    }

    const kaart = el('div', {class:'kaart' + (oordeel.kleur === 'fout' ? ' slecht' : '')},
      el('div', {class:'kop'}, el('span', {class:'stip ' + oordeel.kleur}), el('span', {class:'naam'}, t.naam), el('span', {class:'model'}, MODELNAAM[t.model] || t.model)),
      el('div', {class:'adres'}, (t.ip ? (t.gebruiker ? t.gebruiker + '@' : '') + t.ip : 'nog geen IP ingevuld') + (t.top ? '  →  TOP ' + t.top : '')),
      feiten,
      s && s.fout === 'geen_sleutel' ? el('div', {class:'hint'}, 'Klik op SSH-sleutel en typ in de Terminal het wachtwoord van de Pi.') : null,
      s && s.fout === 'sleutel_veranderd' ? el('div', {class:'hint'}, 'De Pi is opnieuw geïnstalleerd. Typ in de Terminal: ssh-keygen -R ' + t.ip) : null,
      knoppen
    );
    doos.append(kaart);
  }
}

async function doe(t, a, knop, vraag){
  if (vraag && !await bevestig(knop, vraag)) return;
  knop.disabled = true;
  try {
    const r = await api('/api/actie', {id:t.id, actie:a});
    meld((r.ok ? '✓ ' : '✗ ') + t.naam + ': ' + r.bericht);
  } catch (e) { meld('✗ Paneel niet bereikbaar. Draait het paneel nog?'); }
  knop.disabled = false;
  setTimeout(() => vernieuw(t), 1500);
}

// eigen bevestiging: tweede klik binnen 4 s bevestigt
function bevestig(knop, vraag){
  return new Promise(res => {
    if (knop.dataset.vraag === '1'){ knop.dataset.vraag = ''; knop.textContent = knop.dataset.oud; res(true); return; }
    knop.dataset.oud = knop.textContent; knop.dataset.vraag = '1';
    knop.textContent = 'Zeker? Klik nog eens';
    meld(vraag);
    setTimeout(() => { if (knop.dataset.vraag === '1'){ knop.dataset.vraag = ''; knop.textContent = knop.dataset.oud; } }, 4000);
    res(false);
  });
}

async function alles(a, knop){
  const vragen = {afsluiten:'Alle Pi\'s afsluiten?', herstart_stream:'Alle streams herstarten?'};
  if (vragen[a] && !await bevestig(knop, vragen[a])) return;
  knop.disabled = true;
  try {
    const r = await api('/api/alles', {actie:a});
    const res = r.resultaten || [];
    const goed = res.filter(x => x.ok).length;
    const slecht = res.filter(x => !x.ok).map(x => x.naam + ': ' + x.bericht);
    meld(goed + ' gelukt' + (slecht.length ? ', mislukt: ' + slecht.join(' · ') : ''));
  } catch (e) { meld('✗ Paneel niet bereikbaar.'); }
  knop.disabled = false;
}

async function vernieuw(t){
  try {
    const s = await api('/api/status?id=' + encodeURIComponent(t.id));
    statussen[t.id] = s;
    if (s.online) laatst[t.id] = Date.now();
  } catch (e) {}
  tekenKaarten();
}

function vernieuwAlles(){ toestellen.forEach(vernieuw); }

function tekenStreams(){
  const regels = toestellen.filter(t => t.ip && t.top).map(t => "    ('" + t.top + "', '" + t.ip + "', 1234),");
  document.getElementById('streams').textContent = 'STREAMS = [\n' + regels.join('\n') + '\n]';
}

async function kopieer(){
  const tekst = document.getElementById('streams').textContent;
  try { await navigator.clipboard.writeText(tekst); meld('✓ Gekopieerd'); }
  catch (e) {
    const r = document.createRange(); r.selectNodeContents(document.getElementById('streams'));
    const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r);
    meld('Geselecteerd: druk op Cmd + C');
  }
}

function tekenRijen(){
  const tb = document.getElementById('rijen');
  tb.replaceChildren();
  toestellen.forEach((t, i) => {
    const inp = (veld, ph) => el('input', {value: t[veld] || '', placeholder: ph, oninput: e => { t[veld] = e.target.value.trim(); }});
    const sel = el('select', {onchange: e => { t.model = e.target.value; }});
    for (const [w, n] of Object.entries(MODELNAAM)) { const o = el('option', {value:w}, n); if (t.model === w) o.selected = true; sel.append(o); }
    tb.append(el('tr', {},
      el('td', {}, inp('naam', 'beamer1')),
      el('td', {}, sel),
      el('td', {}, inp('gebruiker', 'leon')),
      el('td', {}, inp('ip', '192.168.29.50')),
      el('td', {}, inp('top', 'beamer1')),
      el('td', {}, el('button', {class:'gevaar', onclick: () => { toestellen.splice(i, 1); tekenRijen(); }}, 'Verwijder'))
    ));
  });
}

function nieuweRij(){
  const n = toestellen.length + 1;
  toestellen.push({id:'t' + Date.now(), naam:'beamer' + n, model:'pi3', gebruiker:'', ip:'', top:'beamer' + n});
  tekenRijen();
}

async function bewaarLijst(){
  try {
    const r = await api('/api/toestellen', toestellen);
    if (r.fout){ meld('✗ ' + r.fout); return; }
    toestellen = r; meld('✓ Opgeslagen');
    tekenRijen(); tekenStreams(); tekenKaarten(); vernieuwAlles();
  } catch (e) { meld('✗ Opslaan mislukt.'); }
}

async function start(){
  toestellen = await api('/api/toestellen');
  tekenRijen(); tekenStreams(); tekenKaarten(); vernieuwAlles();
  setInterval(vernieuwAlles, 5000);
  setInterval(tekenKaarten, 15000);
}
start();
