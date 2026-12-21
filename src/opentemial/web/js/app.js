// Web-App von openTemial: Status live (SSE), Tee zubereiten, Pause/Abbruch, Presets.
// Ohne Framework und ohne Build-Schritt. Seiten über den Hash: #/, #/bruehen[/<preset>], #/presets[/<id>|/neu],
// #/geplant[/<id>|/neu/<id>] (geplanter Tee bearbeiten bzw. erneut einplanen), #/verlauf, #/einstellungen.

const SPRITE = "/static/vendor/lucide-1.53.0/sprite.svg";
const $ = (sel, wo = document) => wo.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const ic = (name, klasse = "") => `<svg class="ic ${klasse}" aria-hidden="true"><use href="${SPRITE}#${name}"></use></svg>`;

const PHASEN = {
  bereit: { text: "Startet", schritt: 0 }, vorspuelen: { text: "Aufwecken", schritt: 0 },
  aufheizen: { text: "Heizt auf", schritt: 1 }, ziehen: { text: "Aufguss läuft", schritt: 2 },
  servierbereit: { text: "Fertig", schritt: 3 }, pausiert: { text: "Pausiert" },
  abbruch: { text: "Abgebrochen" }, fehler: { text: "Fehler" }, fertig: { text: "Fertig", schritt: 4 },
};
const SCHRITTE = ["Start", "Aufheizen", "Ziehen", "Servieren"];
const ZUSTAENDE = { bruehen: "Brüht", kurzspuelung: "Kurzspülung", reinigung: "Reinigung", entkalken: "Entkalken",
  restentleerung: "Restentleerung", neustart: "Wartung nach Neustart" };
// Wartungen (am Gerät unter „Wartung“ und die, die es nach dem Einschalten verlangt) und Empfehlungen des Geräts
const WARTUNGEN = { kurzspuelung: "Kurzspülung", reinigung: "Reinigung", entkalken: "Entkalken", restentleerung: "Restentleerung",
  neustart: "Wartung nach Neustart" };
const EMPFEHLUNGEN = { entkalken: "Entkalken", kurzspuelung: "Kurzspülung", reinigung: "Reinigung", filter: "Filterwechsel" };
const FARBEN = ["#5f8a3a", "#7d9a2f", "#3f7f5f", "#c9b27a", "#d19a3a", "#7a3e1d", "#b23a48", "#6d4c8a"];
const STANDARD_WERTE = { name: "Tee", temperatur: 80, menge: 300, ziehzeit: 120, aufguesse: 1, ziehzeit_plus: 0, aufwecken: false };
// Vorgabe für ein neues Preset ohne Vorlage
const NEUES_PRESET = { name: "", temperatur: 100, menge: 500, ziehzeit: 300, aufguesse: 1, ziehzeit_plus: 0, aufwecken: false };

const z = {
  geraete: new Map(),     // serie -> Gerät aus der API
  empfangen: new Map(),   // serie -> Zeitpunkt (ms) des letzten brewStatus, für den Countdown
  presets: [],             // eigene zuerst, dann App-Presets (wenn eingeblendet)
  einstellungen: { appPresetsAus: [] },
  alleAppPresets: [],       // für die Einstellungen, auch ausgeblendete
  grenzen: null,
  sse: false,
  info: null,             // Version des Servers beim Laden der Seite (/api/info)
  neueVersion: null,      // Version nach einem Server-Neustart, wenn sie abweicht: Hinweis „Neu laden“
  laden: true,
  form: null,             // Werte im Formular (Zubereiten oder Preset)
  offen: null,            // aufgeklappte Zeile im Formular
  sendet: false,
  verlauf: { eintraege: [], mehr: false, statistik: null, geladen: false, laedt: false, fehler: null },
  wartung: { letzte: {}, eintraege: [] },   // aus /api/wartung
  geplant: [],            // geplante Tees aus /api/geplant, offene zuerst
  planZeit: null,         // { datum: "JJJJ-MM-TT", uhrzeit: "HH:MM" } beim Einplanen
};

// --- Hilfen ---------------------------------------------------------------------------------------------------------

async function api(methode, pfad, daten) {
  const opt = { method: methode, headers: {} };
  if (daten !== undefined) {
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(daten);
  }
  try {
    const r = await fetch("/api" + pfad, opt);
    let inhalt = null;
    if (r.status !== 204) {
      try { inhalt = await r.json(); } catch { inhalt = null; }
    }
    return { ok: r.ok, status: r.status, daten: inhalt };
  } catch {
    return { ok: false, status: 0, daten: { fehler: "Server nicht erreichbar" } };
  }
}

function meldung(text, art = "info") {
  const el = document.createElement("div");
  el.className = `toast ${["fehler", "warnung"].includes(art) ? art : ""}`;
  el.setAttribute("role", art === "fehler" ? "alert" : "status");
  el.innerHTML = `<div class="toast-body">${ic(art === "info" ? "circle-check" : "triangle-alert")}<span>${esc(text)}</span></div>`;
  $("[data-meldungen]").append(el);
  const t = bootstrap.Toast.getOrCreateInstance(el, { delay: art === "info" ? 4000 : 8000 });
  el.addEventListener("hidden.bs.toast", () => el.remove());
  t.show();
}

function fragen(titel, text, ja) {
  return new Promise((fertig) => {
    const el = $("#blatt-frage");
    $("#blatt-frage-titel").textContent = titel;
    $("[data-frage-text]", el).textContent = text;
    const knopf = $("[data-frage-ja]", el);
    knopf.textContent = ja;
    const modal = bootstrap.Modal.getOrCreateInstance(el);
    let antwort = false;
    knopf.onclick = () => { antwort = true; modal.hide(); };
    el.addEventListener("hidden.bs.modal", () => fertig(antwort), { once: true });
    modal.show();
  });
}

const minSek = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
const FORMAT = {
  temperatur: (v) => `${v} °C`, menge: (v) => `${v} ml`, ziehzeit: (v) => `${minSek(v)} min`,
  aufguesse: (v) => (v === 1 ? "1 Aufguss" : `${v} Aufgüsse`),
  ziehzeit_plus: (v) => (!v ? "Immer gleich lang" : v < 60 ? `+${v} s je Aufguss` : `+${minSek(v)} min je Aufguss`),
};

function seit(epoch) {
  if (!epoch) return "";
  const s = Math.max(0, Math.round(Date.now() / 1000 - epoch));
  if (s < 10) return "gerade eben";
  if (s < 60) return `vor ${s} s`;
  if (s < 3600) return `vor ${Math.round(s / 60)} min`;
  if (s < 2 * 86400) return `vor ${Math.round(s / 3600)} h`;
  return `vor ${Math.round(s / 86400)} Tagen`;
}

function geraet() {
  // Ein Haushalt, ein Temial: das zuletzt aktive Gerät.
  let bestes = null;
  for (const g of z.geraete.values()) if (!bestes || (g.letzterKontakt || 0) > (bestes.letzterKontakt || 0)) bestes = g;
  return bestes;
}

function verbindung(g) {
  if (g.verbunden) return { art: "online", text: "Verbunden" };
  const alter = Date.now() / 1000 - (g.letzterKontakt || 0);
  if (alter < 100) return { art: "standby", text: "Standby" };
  return { art: "offline", text: "Nicht erreichbar" };
}

// Kein Kontakt mehr, auch kein Standby-Polling: Gerätestatus und Phase stammen vom letzten Kontakt.
const offline = (g) => verbindung(g).art === "offline";

function restzeit(g) {
  const b = g.bruehstatus;
  if (!b || typeof b.remainingTotalTime !== "number") return null;
  const ab = g.phase === "pausiert" ? 0 : (Date.now() - (z.empfangen.get(g.serie) || Date.now())) / 1000;
  return Math.max(0, b.remainingTotalTime - ab);
}

function fortschritt(g) {
  const b = g.bruehstatus;
  if (!b) return 0;
  const gesamt = (b.estimatedTimePrewash || 0) + (b.estimatedTimeHeating || 0) + (b.estimatedTimeBrewing || 0);
  const rest = restzeit(g);
  if (!gesamt || rest === null) return 0;
  return Math.min(1, Math.max(0, 1 - rest / gesamt));
}

function setzen(el, html) {
  // Nur bei Änderung neu schreiben, damit Knöpfe beim Antippen nicht ausgetauscht werden.
  if (el && el.dataset.html !== html) {
    el.innerHTML = html;
    el.dataset.html = html;
  }
}

// --- Navigation -----------------------------------------------------------------------------------------------------

function route() {
  const teile = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  return { seite: teile[0] || "uebersicht", id: teile[1] || null, vorlage: teile[2] || null };
}

function fabKnopf(aktion, icon, text, hinweis = false) {
  return `<button type="button" class="app-fab-knopf${hinweis ? " ot-fab-hinweis" : ""}" data-aktion="${aktion}"><span class="app-fab">${ic(icon)}</span>${text}</button>`;
}

function fabNachZustand(g) {
  // Der runde Knopf unten folgt dem Gerät: Brühen, Pause, Fortsetzen, Nächster Aufguss oder Fertig.
  // Abbrechen ist nie der Hauptknopf, es steht mit Rückfrage in der Übersicht.
  if (g && !offline(g)) {
    if (["vorspuelen", "aufheizen", "ziehen"].includes(g.phase)) return fabKnopf("pause", "pause", "Pause");
    if (g.phase === "pausiert" && g.geraeteHindernisse.length) return fabKnopf("hinweis-pausiert", "triangle-alert", "Pausiert", true);
    if (g.phase === "pausiert") return fabKnopf("fortsetzen", "play", "Fortsetzen");
    if (g.phase === "bereit") return fabKnopf("hinweis-startet", "timer", "Startet", true);
    if (g.phase === "servierbereit") return fabKnopf("hinweis-servieren", "coffee", "Servieren", true);
    if (g.phase === "abbruch") return fabKnopf("hinweis-abbruch", "x", "Abbruch", true);
    if (g.reiheOffen && g.naechsterAufgussMoeglich) return fabKnopf("naechster-aufguss", "play", "Nächster");
    if (g.reiheOffen) return fabKnopf("aufguesse-beenden", "check", "Fertig");
  }
  return `<a class="app-fab-knopf" href="#/bruehen" aria-label="Tee zubereiten"><span class="app-fab">${ic("coffee")}</span>Brühen</a>`;
}

const HINWEISE = {
  "hinweis-pausiert": "Das Gerät wartet auf dich (z. B. Abwassertank leeren) und macht danach von selbst weiter.",
  "hinweis-startet": "Der Tee startet gerade.",
  "hinweis-servieren": "Bitte am Gerät servieren, das geht nicht aus der Ferne.",
  "hinweis-abbruch": "Abgebrochen. Bitte am Gerät die Kanne leeren.",
};

function navigation(r) {
  const aktiv = (s) => (r.seite === s ? ' class="aktiv" aria-current="page"' : "");
  const fab = {
    bruehen: `<button type="button" class="app-fab-knopf" data-aktion="starten" ${z.sendet ? "disabled" : ""}><span class="app-fab">${ic("check")}</span>Starten</button>`,
    presets: r.id ? `<button type="button" class="app-fab-knopf" data-aktion="preset-speichern"><span class="app-fab">${ic("check")}</span>Speichern</button>` : null,
    geplant: r.id ? `<button type="button" class="app-fab-knopf" data-aktion="plan-speichern" ${z.sendet ? "disabled" : ""}><span class="app-fab">${ic("check")}</span>Speichern</button>` : null,
  }[r.seite] || fabNachZustand(geraet());
  // Links unten wechselt zwischen Übersicht und Verlauf: angezeigt wird, was gerade nicht offen ist.
  const links = r.seite === "uebersicht" ? `<a href="#/verlauf">${ic("history")}Verlauf</a>`
    : `<a href="#/">${ic("house")}Übersicht</a>`;
  setzen($("[data-nav-unten]"), `${links}${fab}<a href="#/presets"${aktiv("presets")}>${ic("bookmark")}Presets</a>`);
  setzen($("[data-nav]"),
    `<a href="#/"${aktiv("uebersicht")}>Übersicht</a><a href="#/bruehen"${aktiv("bruehen")}>Zubereiten</a><a href="#/presets"${aktiv("presets")}>Presets</a><a href="#/verlauf"${aktiv("verlauf")}>Verlauf</a>`);
}

// --- Übersicht ------------------------------------------------------------------------------------------------------

function landschaft() {
  // Eigene Zeichnung: Berg im Dunst und Teeterrassen mit Pflückreihen (wie der Startbildschirm am Gerät).
  const reihen = (y0, n, abstand, tiefe) => Array.from({ length: n }, (_, i) => {
    const y = y0 + i * abstand;
    return `<path d="M0 ${y} C 90 ${y - tiefe}, 180 ${y - tiefe * 0.4}, 260 ${y + 2} S 370 ${y - tiefe * 0.6}, 400 ${y - tiefe * 0.8}"/>`;
  }).join("");
  return `<svg class="ot-landschaft" viewBox="0 0 400 160" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id="ls-dunst" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f4f6f6" stop-opacity="0"/>
      <stop offset=".6" stop-color="#f1f4f4" stop-opacity=".95"/><stop offset="1" stop-color="#eef2f1" stop-opacity=".3"/></linearGradient></defs>
    <path d="M40 110 C 110 92, 170 50, 230 22 C 270 6, 300 4, 330 6 C 360 9, 385 16, 400 24 V110 Z" fill="#cdbfba" opacity=".5"/>
    <path d="M0 62 C 60 48, 120 46, 170 54 C 230 40, 310 34, 400 44 V110 H0Z" fill="#bccac6" opacity=".45"/>
    <rect x="0" y="30" width="400" height="80" fill="url(#ls-dunst)"/>
    <path d="M0 96 C 70 82, 150 84, 220 90 C 290 95, 350 86, 400 80 V160 H0Z" fill="#a6cf72"/>
    <path d="M0 118 C 90 102, 170 110, 260 113 C 320 115, 370 106, 400 102 V160 H0Z" fill="#86bb55"/>
    <path d="M0 140 C 100 126, 200 133, 290 135 C 340 136, 380 130, 400 128 V160 H0Z" fill="#69a341"/>
    <g fill="none" stroke="#3d7428" stroke-linecap="round" stroke-width="1.2" opacity=".22" vector-effect="non-scaling-stroke">
      ${reihen(104, 2, 6, 11)}${reihen(124, 2, 6, 11)}${reihen(146, 2, 6, 9)}</g>
  </svg>`;
}

function heroHtml(g) {
  if (!g) {
    return `<section class="ot-hero">${landschaft()}<h1>${z.laden ? "Verbinde …" : "Willkommen"}</h1>
      <p class="ot-hero-text">${z.laden ? "" : "Noch hat sich kein Temial gemeldet. Das Gerät muss per Setup auf diesen Server zeigen, im Standby meldet es sich etwa alle 40 Sekunden."}</p></section>`;
  }
  const v = verbindung(g);
  const kontakt = `<span data-seit="${g.letzterKontakt || ""}">${seit(g.letzterKontakt)}</span>`;
  if (v.art === "offline") {
    // Vorrang vor allem anderen: Eine alte Phase würde sonst einen Countdown auf einem abgeschalteten Gerät zeigen.
    return `<section class="ot-hero mit-ring">${landschaft()}<h1>Nicht erreichbar</h1>
      <span class="ot-hero-unter"><span class="ot-punkt offline"></span><span>Letzte Meldung ${kontakt}</span></span>
      <p class="ot-hero-text">Ist der Temial eingeschaltet und im WLAN? Im Standby meldet er sich etwa alle 40 Sekunden.</p>
      <div class="ot-ring offline"><svg viewBox="0 0 120 120" aria-hidden="true"><circle class="spur" cx="60" cy="60" r="52"/></svg>
      <div class="ot-ring-mitte">${ic("wifi-off", "ot-gross-ic")}<div class="ot-ring-klein">keine Verbindung</div></div></div></section>`;
  }
  const unter = `<span class="ot-hero-unter"><span class="ot-punkt ${v.art}"></span><span>${v.text} · ${kontakt}</span></span>`;
  const phase = g.phase ? PHASEN[g.phase] : null;
  let titel, mitte = null, ringWert = 1, klasse = "", text = "";

  if (g.phase && ["bereit", "vorspuelen", "aufheizen", "ziehen", "pausiert"].includes(g.phase)) {
    titel = phase.text;
    if (g.phase === "pausiert" && g.geraeteHindernisse.length) {
      titel = "Pausiert vom Gerät";
    } else if (g.runde && !g.runde.beendet && g.runde.gesamt > 1) text = `Aufguss ${g.runde.fertig + 1} von ${g.runde.gesamt}`;
    ringWert = fortschritt(g);
    klasse = g.phase === "pausiert" ? "pausiert" : "";
    const rest = restzeit(g);
    mitte = `${ic(g.phase === "pausiert" ? "pause" : "timer")}
      <div class="ot-ring-zeit" data-countdown>${rest === null ? "–" : minSek(rest)}</div>
      <div class="ot-ring-klein">${g.temperatur != null ? `${Math.round(g.temperatur)} °C · ` : ""}verbleibend</div>`;
  } else if (g.naechsterAufgussMoeglich) {
    const { name, fertig, gesamt } = g.runde;
    titel = `Aufguss ${fertig} von ${gesamt} fertig`;
    mitte = `${ic("layers")}<div class="ot-ring-zeit">${fertig}/${gesamt}</div><div class="ot-ring-klein">Aufgüsse</div>`;
    ringWert = fertig / gesamt;
    // Hat das Gerät die Reihe schon beendet, liegt der Aufguss vielleicht Stunden zurück: dann mit Namen
    text = g.reiheOffen ? "Der nächste Aufguss kann starten."
      : `${name || "Dein Tee"}: Der nächste Aufguss kann jederzeit starten.`;
  } else if (g.reiheOffen) {
    titel = "Dein Tee ist fertig";
    mitte = ic("coffee", "ot-gross-ic");
    text = "Am Gerät steht „Erneut aufgießen?“.";
  } else if (g.phase === "servierbereit") {
    titel = "Dein Tee ist fertig";
    mitte = ic("coffee", "ot-gross-ic");
    text = "Bitte am Gerät servieren.";
  } else if (g.phase === "abbruch") {
    titel = "Abgebrochen";
    mitte = ic("x", "ot-gross-ic");
    text = "Bitte am Gerät die Kanne leeren.";
  } else if (g.wartung) {
    // Wartung läuft am Gerät: keine Restzeit, nur der Zustand (Test 2026-11-28)
    const neustart = g.wartung.art === "neustart";
    titel = neustart ? WARTUNGEN.neustart : `${WARTUNGEN[g.wartung.art] || "Wartung"} läuft`;
    text = neustart ? "Nach dem Einschalten verlangt der Temial eine Kurzspülung oder Reinigung. Bitte folge den Anweisungen am Gerät."
      : "Bitte folge den Anweisungen am Gerät.";
    mitte = `${ic(g.wartung.art === "entkalken" ? "droplets" : "droplet")}<div class="ot-ring-klein">gestartet</div>
      <div class="ot-ring-klein" data-seit="${g.wartung.seit}">${seit(g.wartung.seit)}</div>`;
    klasse = "wartung";
  } else if (g.zustand && g.zustand !== "bereit") {
    titel = ZUSTAENDE[g.zustand] || g.zustand;
    text = "Das Gerät ist gerade beschäftigt.";
  } else {
    titel = "Willkommen";
    text = g.bereit ? "Dein Temial ist bereit." : "Bitte beachte die Hinweise unten.";
  }
  const umfang = 2 * Math.PI * 52;
  const ring = mitte === null ? "" : `<div class="ot-ring ${klasse}"><svg viewBox="0 0 120 120" aria-hidden="true">
      <defs><linearGradient id="ot-ring-verlauf" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8cc63f"/><stop offset="1" stop-color="#1d6b30"/></linearGradient></defs>
      <circle class="spur" cx="60" cy="60" r="52"/>
      <circle class="lauf" cx="60" cy="60" r="52" stroke-dasharray="${umfang}" stroke-dashoffset="${umfang * (1 - ringWert)}" data-ring/></svg>
      <div class="ot-ring-mitte">${mitte}</div></div>`;
  const schritte = phase && phase.schritt !== undefined && !g.reiheOffen && !g.naechsterAufgussMoeglich
    ? `<div class="ot-schritte">${SCHRITTE.map((s, i) => (i === 0 && g.phase === "vorspuelen" ? "Aufwecken" : s)).map((s, i) => `<span class="ot-schritt ${i < phase.schritt ? "erledigt" : i === phase.schritt ? "aktiv" : ""}">${s}</span>`).join("")}</div>`
    : "";
  const band = bannerHtml(g, { seite: "" });
  return `<section class="ot-hero ${ring ? "mit-ring" : ""} ${band ? "mit-band" : ""}">${landschaft()}${band}<h1>${esc(titel)}</h1>${unter}
    ${text ? `<p class="ot-hero-text">${esc(text)}</p>` : ""}${ring}${schritte}</section>`;
}

// Abbrechen wirkt nur vor dem Ziehen als Abbruch. Zieht der Tee schon, beendet das Gerät nur das Ziehen (Test 2026-11-28).
const abbruchKnopf = (g) => (g.ziehenBegonnen
  ? `<button type="button" class="ot-rund leise" data-aktion="abbrechen"><span>${ic("check")}</span>Ziehen beenden</button>`
  : `<button type="button" class="ot-rund leise" data-aktion="abbrechen"><span>${ic("x")}</span>Abbrechen</button>`);

function aktionenHtml(g) {
  if (!g) return "";
  const leerlauf = `<div class="ot-aktionen">
      <a class="ot-rund" href="#/bruehen"><span>${ic("coffee")}</span>Tee zubereiten</a>
      <a class="ot-rund leise" href="#/presets"><span>${ic("bookmark")}</span>Presets</a></div>`;
  // Offline würden Pause, Abbrechen und Aufguss-Knöpfe nur verfallen
  if (offline(g)) return leerlauf;
  if (g.wartung) return "";
  const p = g.phase;
  if (["vorspuelen", "aufheizen", "ziehen"].includes(p)) {
    return `<div class="ot-aktionen">
      <button type="button" class="ot-rund leise d-none d-md-flex" data-aktion="pause"><span>${ic("pause")}</span>Pause</button>
      ${abbruchKnopf(g)}</div>`;
  }
  if (g.reiheOffen || g.naechsterAufgussMoeglich) {
    // In der offenen Reihe steht „Nächster“ am Handy im runden Knopf. Hat das Gerät die Reihe schon beendet, bleibt
    // dort „Brühen“, und „Fertig“ zieht nur das Angebot zurück.
    const weiterKlasse = g.reiheOffen ? " d-none d-md-flex" : "";
    const weiter = g.naechsterAufgussMoeglich
      ? `<button type="button" class="ot-rund${weiterKlasse}" data-aktion="naechster-aufguss"><span>${ic("play")}</span>Nächster Aufguss</button>` : "";
    // Fertig ist am Handy nur dann im runden Knopf, wenn kein weiterer Aufguss wartet
    const fertigKlasse = g.naechsterAufgussMoeglich ? "" : " d-none d-md-flex";
    return `<div class="ot-aktionen">${weiter}
      <button type="button" class="ot-rund leise${fertigKlasse}" data-aktion="aufguesse-beenden"><span>${ic("check")}</span>Fertig</button></div>`;
  }
  if (p === "pausiert") {
    return `<div class="ot-aktionen">
      <button type="button" class="ot-rund d-none d-md-flex" data-aktion="fortsetzen"><span>${ic("play")}</span>Fortsetzen</button>
      ${abbruchKnopf(g)}</div>`;
  }
  if (!g.phase || g.phase === "fertig") return leerlauf;
  return "";
}

// Phasen, in denen das Gerät bei einem Problem anhält: Hinweise dann oben als Band, sonst weiter unten als Karte
const LAUFEND = ["bereit", "vorspuelen", "aufheizen", "ziehen", "pausiert"];

function satzHtml(g) {
  if (!g) return "";
  if (offline(g)) {
    // Hindernisse und Empfehlungen stammen vom letzten Kontakt und können längst überholt sein
    return `<div class="ot-satz"><span>Ein Tee startet erst, wenn sich das Gerät wieder meldet. Sonst verfällt der Befehl nach 2 Minuten.</span></div>`;
  }
  const karten = !LAUFEND.includes(g.phase) && g.geraeteHindernisse.length
    ? `<div class="app-liste mb-4">${g.geraeteHindernisse.map((h) => `<div class="app-karte app-hinweiskarte">
        <span class="app-blase">${ic("triangle-alert")}</span><div class="app-hinweiskarte-text"><b>${esc(h)}</b>
        <span>Vor dem nächsten Tee am Gerät beheben.</span></div></div>`).join("")}</div>` : "";
  const empfehlungen = (g.empfehlungen || []).map((e) => `<div class="app-karte app-hinweiskarte">
      <span class="app-blase">${ic(e.art === "filter" ? "glass-water" : "droplets")}</span><div class="app-hinweiskarte-text">
      <b>${EMPFEHLUNGEN[e.art] || e.art} ${e.stufe === 2 ? "erforderlich" : "empfohlen"}</b>
      <span>${e.art === "filter" ? "Den Wasserfilter im Frischwassertank tauschen."
        : "Am Gerät im Menü „Wartung“ starten und den Anweisungen auf dem Display folgen."}</span></div></div>`).join("");
  const wartung = empfehlungen && !g.wartung ? `<div class="app-liste mb-4">${empfehlungen}</div>` : "";
  const standby = g.bereit && verbindung(g).art === "standby" && !g.phase
    ? `<div class="ot-satz"><span>Im Standby startet ein Tee beim nächsten Kontakt, meist innerhalb einer Minute.</span></div>` : "";
  return karten + wartung + standby;
}

function versionText(info) {
  return info ? `${info.version}${info.revision ? ` (${info.revision.slice(0, 7)})` : ""}` : "";
}

function updateHtml() {
  // Nach einem Update läuft im Browser noch die alte App; erst Neuladen holt die neuen Dateien
  if (!z.neueVersion) return "";
  return `<div class="app-karte app-hinweiskarte ot-update mb-3"><span class="app-blase">${ic("refresh-cw")}</span>
    <div class="app-hinweiskarte-text"><b>openTemial wurde aktualisiert</b><span>Version ${esc(versionText(z.neueVersion))}</span></div>
    <button type="button" class="app-knopf-leise" data-aktion="neu-laden">Neu laden</button></div>`;
}

async function versionPruefen() {
  const r = await api("GET", "/info");
  if (!r.ok) return;
  if (!z.info) z.info = r.daten;
  else if (r.daten.version !== z.info.version || r.daten.revision !== z.info.revision) z.neueVersion = r.daten;
}

function bannerHtml(g, r) {
  // Betrifft ein Problem den laufenden Vorgang (das Gerät hält an), steht es oben: in der Übersicht als erste Zeile im
  // weißen Hauptbereich, sonst unter der Kopfzeile. „Tee zubereiten“ hat eine eigene Liste.
  if (!g || ["bruehen", "uebersicht"].includes(r.seite) || offline(g) || !g.geraeteHindernisse.length
    || !LAUFEND.includes(g.phase)) return "";
  const pausiert = g.phase === "pausiert";
  return `<div class="app-karte app-hinweiskarte ot-banner mb-3"><span class="app-blase">${ic("triangle-alert")}</span>
    <div class="app-hinweiskarte-text"><b>${esc(g.geraeteHindernisse.join(" · "))}</b>
    <span>${pausiert ? "Das Gerät hat deshalb pausiert und macht danach von selbst weiter." : "Das Gerät hält gleich an. Bitte am Gerät beheben."}</span></div></div>`;
}

function plakette(g, gut, text) {
  // Offline ist der Wert nur der letzte bekannte Stand: dann neutral statt grün oder gelb
  const art = offline(g) ? "status-neutral" : gut ? "status-gut" : "status-achtung";
  return `<span class="status ${art}">${esc(text)}</span>`;
}

function wartungsKacheln(g) {
  const s = g.geraetestatus;
  const stufe = (art) => (g.empfehlungen || []).find((e) => e.art === art)?.stufe || 0;
  const entkalkt = z.wartung.letzte.entkalken;
  const entkalken = stufe("entkalken") ? plakette(g, false, stufe("entkalken") === 2 ? "Erforderlich" : "Empfohlen")
    : entkalkt ? `<span class="app-kachel-wert ot-kachel-klein" data-seit="${entkalkt}">${seit(entkalkt)}</span>`
      : `<span class="app-leise">noch nicht erfasst</span>`;
  const filter = !s.filterUsed ? `<span class="app-leise">kein Filter</span>`
    : plakette(g, !stufe("filter"), stufe("filter") ? "Wechseln" : "In Ordnung");
  return `<a class="app-karte app-kachel" href="#/verlauf"><span class="app-kachel-titel">${ic("droplets", "app-kachel-ic")}Entkalkt</span>${entkalken}</a>
    <div class="app-karte app-kachel"><span class="app-kachel-titel">${ic("glass-water", "app-kachel-ic")}Wasserfilter</span>${filter}
      ${s.waterHardness ? `<span class="app-kachel-fuss">Wasserhärte ${esc(s.waterHardness)}</span>` : ""}</div>`;
}

function kachelnHtml(g) {
  if (!g || !g.geraetestatus) return "";
  const s = g.geraetestatus;
  const aus = offline(g);
  const pl = (gut, text) => plakette(g, gut, text);
  const abwasser = !s.wasteWaterTankPresent ? pl(false, "Fehlt") : s.wasteWaterTankFull ? pl(false, "Voll") : pl(true, "In Ordnung");
  const v = g.letzterVorgang;
  // Tanks und WLAN gelten nur für jetzt: offline gedämpft und als alter Stand gekennzeichnet
  const alt = aus ? " ot-alt-kachel" : "";
  const titel = aus ? `Gerät <span class="ot-titel-zusatz">· Stand <span data-seit="${g.letzterKontakt || ""}">${seit(g.letzterKontakt)}</span></span>` : "Gerät";
  const wlan = aus
    ? `<span class="app-kachel-titel">${ic("wifi-off", "app-kachel-ic")}WLAN</span><span class="app-kachel-wert ot-kachel-klein">Offline</span>`
    : `<span class="app-kachel-titel">${ic("wifi", "app-kachel-ic")}WLAN</span>
      <span class="app-kachel-wert">${esc(s.wiFiSignalStrength ?? "–")}<small>%</small></span>`;
  return `<h2 class="app-titel">${titel}</h2><div class="app-kacheln mb-4">
    <div class="app-karte app-kachel${alt}"><span class="app-kachel-titel">${ic("droplet", "app-kachel-ic")}Wassertank</span>
      ${pl(s.enoughFreshWater, s.enoughFreshWater ? "Genug Wasser" : "Nachfüllen")}</div>
    <div class="app-karte app-kachel${alt}"><span class="app-kachel-titel">${ic("trash", "app-kachel-ic")}Abwassertank</span>${abwasser}</div>
    <div class="app-karte app-kachel">${wlan}</div>
    <div class="app-karte app-kachel"><span class="app-kachel-titel">${ic("glass-water", "app-kachel-ic")}Zuletzt</span>
      ${v ? `<span class="app-kachel-wert">${esc(v.volume)}<small>ml · ${esc(v.temperature)} °C</small></span>
        <span class="app-kachel-fuss" data-seit="${v.zeit}">${seit(v.zeit)}</span>` : `<span class="app-leise">noch nichts</span>`}</div>
    ${wartungsKacheln(g)}
  </div>`;
}

function presetKarten() {
  const karten = z.presets.map((p) => `<a class="ot-preset" href="#/bruehen/${encodeURIComponent(p.id)}">
      <span class="ot-farbpunkt${hellKlasse(p.farbe)}" style="--farbe:${esc(p.farbe)}">${ic("leaf")}</span>
      <b>${esc(p.name)}</b><span class="ot-preset-info">${esc(p.temperatur)} °C · ${esc(p.menge)} ml</span></a>`).join("");
  return `<h2 class="app-titel">Schnellstart</h2><div class="ot-leiste">${karten}
    <a class="ot-preset" href="#/bruehen"><span class="ot-farbpunkt neu">${ic("plus")}</span><b>Eigener Tee</b><span class="ot-preset-info">Werte frei wählen</span></a></div>`;
}

function uebersicht() {
  const g = geraet();
  return `<div data-teil="hero">${heroHtml(g)}</div><div data-teil="aktionen">${aktionenHtml(g)}</div>
    <div data-teil="satz">${satzHtml(g)}</div>
    <div class="row g-4"><div class="col-lg-7"><div data-teil="geplant">${geplantHtml()}</div>${presetKarten()}</div>
      <div class="col-lg-5" data-teil="kacheln">${kachelnHtml(g)}</div></div>`;
}

function uebersichtAktualisieren() {
  const g = geraet();
  setzen($('[data-teil="hero"]'), heroHtml(g));
  setzen($('[data-teil="aktionen"]'), aktionenHtml(g));
  setzen($('[data-teil="satz"]'), satzHtml(g));
  setzen($('[data-teil="kacheln"]'), kachelnHtml(g));
  setzen($('[data-teil="geplant"]'), geplantHtml());
}

// --- Tee zubereiten und Preset bearbeiten: Bild, Titel, Zeilen mit Werten -----------------------------------------

function zufall(saat) {
  let x = saat;
  return () => ((x = (x * 16807) % 2147483647) - 1) / 2147483646;
}

function teeBild(farbe) {
  // Eigene Illustration: loser Tee neben einer Tasse von oben, Teefarbe aus dem Preset.
  const r = zufall(42);
  const blaetter = [];
  const toene = ["#5b6b2f", "#6e7a3a", "#4c5a2a", "#7d6a3c", "#8a7a4a", "#3f4a24"];
  for (let i = 0; i < 90; i++) {
    const w = r() * Math.PI * 2, d = Math.sqrt(r()) * 78;
    const x = 118 + Math.cos(w) * d * 1.25, y = 112 + Math.sin(w) * d * 0.85;
    const l = 7 + r() * 9, b = 2 + r() * 2.4, rot = r() * 180;
    blaetter.push(`<ellipse cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" rx="${l.toFixed(1)}" ry="${b.toFixed(1)}" transform="rotate(${rot.toFixed(0)} ${x.toFixed(1)} ${y.toFixed(1)})" fill="${toene[i % toene.length]}" opacity="${(0.55 + r() * 0.4).toFixed(2)}"/>`);
  }
  const tee = `color-mix(in srgb, ${farbe} 45%, #f2c766)`;
  return `<svg viewBox="0 0 400 220" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <defs><radialGradient id="tee" cx="45%" cy="40%" r="65%"><stop offset="0" style="stop-color:color-mix(in srgb, ${farbe} 25%, #fbe7a6)"/>
      <stop offset="1" style="stop-color:${tee}"/></radialGradient>
      <filter id="schatten" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="6" stdDeviation="8" flood-opacity=".18"/></filter></defs>
    <g>${blaetter.join("")}</g>
    <circle cx="262" cy="108" r="78" fill="#fff" filter="url(#schatten)"/>
    <circle cx="262" cy="108" r="66" fill="#f4f4f2"/>
    <circle cx="262" cy="108" r="58" fill="url(#tee)"/>
    <ellipse cx="244" cy="88" rx="22" ry="9" fill="#fff" opacity=".25" transform="rotate(-25 244 88)"/>
  </svg>`;
}

function formStarten(werte, art, id = null) {
  z.form = { art, id, ...STANDARD_WERTE, ...werte };
  z.offen = null;
}

const presetWerte = (p) => ({ name: p.name, temperatur: p.temperatur, menge: p.menge, ziehzeit: p.ziehzeit,
  aufguesse: p.aufguesse, ziehzeit_plus: p.ziehzeit_plus || 0, aufwecken: p.aufwecken, farbe: p.farbe });

const presetName = (p) => p.name;

function hellKlasse(hex) {
  // Auf hellen Teefarben (Gelb-, Grün-, Weißtee) ein dunkles Icon statt Weiß
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex || "");
  if (!m) return "";
  const [r, g, b] = m.slice(1).map((x) => parseInt(x, 16) / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.6 ? " hell" : "";
}

function presetText(p) {
  return [`${p.temperatur} °C`, `${p.menge} ml`, `${minSek(p.ziehzeit)} min`,
    p.aufguesse > 1 ? `${p.aufguesse} Aufgüsse` : null,
    p.aufguesse > 1 && p.ziehzeit_plus ? FORMAT.ziehzeit_plus(p.ziehzeit_plus) : null,
    p.aufwecken ? "Aufwecken" : null].filter(Boolean).join(" · ");
}

function letzterAufguss(f) {
  return `letzter Aufguss ${minSek(f.ziehzeit + (f.aufguesse - 1) * (f.ziehzeit_plus || 0))} min`;
}

function plusAktualisieren() {
  // Nur ein- und ausblenden bzw. Text tauschen, nicht neu zeichnen: sonst reißt das Ziehen am Regler ab
  const zeile = $("[data-plus-zeile]");
  if (zeile) zeile.hidden = !(z.form.aufguesse > 1);
  const letzter = $("[data-letzter]");
  if (letzter) letzter.textContent = letzterAufguss(z.form);
}

function zeile(feld, icon, titel, zusatz = "") {
  const offen = z.offen === feld;
  const gr = z.grenzen?.[feld] || {};
  const schritt = gr.stufe ?? 1;
  const sprung = { temperatur: 5, menge: 50, ziehzeit: 30, aufguesse: 1, ziehzeit_plus: 10 }[feld];
  return `<button type="button" class="ot-zeile" data-zeile="${feld}" aria-expanded="${offen}">${ic(icon)}
      <span class="ot-zeile-text"><span class="ot-zeile-wert" data-wert="${feld}">${FORMAT[feld](z.form[feld])}</span><small>${titel}${zusatz}</small></span>
      ${ic("chevron-right", "app-pfeil")}</button>
    <div class="ot-editor" ${offen ? "" : "hidden"}>
      <div class="ot-regler">
        <button type="button" class="app-knopf-leise" data-stufe="${feld}" data-um="-${sprung}" aria-label="${titel} weniger">${ic("minus")}</button>
        <input type="range" class="form-range" data-regler="${feld}" min="${gr.min ?? 0}" max="${gr.max ?? 100}" step="${schritt}" value="${z.form[feld]}" aria-label="${titel}">
        <button type="button" class="app-knopf-leise" data-stufe="${feld}" data-um="${sprung}" aria-label="${titel} mehr">${ic("plus")}</button>
      </div></div>
    <div class="ot-fehler" data-fehler="${feld}" hidden></div>`;
}

function formularHtml() {
  const f = z.form;
  const nameZeile = `<label class="ot-zeile">${ic("pencil")}<span class="ot-zeile-text">
      <input class="ot-name" data-feld="name" maxlength="${z.grenzen?.name?.max ?? 40}" value="${esc(f.name)}" placeholder="Name" autocomplete="off">
      <small>Name · am Gerät sind etwa 12 Zeichen sichtbar</small></span></label>
    <div class="ot-fehler" data-fehler="name" hidden></div>`;
  const aufwecken = `<label class="ot-zeile">${ic("sunrise")}<span class="ot-zeile-text"><span class="ot-zeile-wert">Aufwecken</span>
      <small>Teeblätter vor dem ersten Aufguss kurz anspülen</small></span>
      <span class="form-check form-switch app-schalter"><input class="form-check-input" type="checkbox" role="switch" data-schalter="aufwecken" ${f.aufwecken ? "checked" : ""} aria-label="Aufwecken"></span></label>`;
  // Länger ziehen je Aufguss nur bei mehreren Aufgüssen; ab dem zweiten Aufguss zählt openTemial die Zeit dazu
  const plus = `<div data-plus-zeile ${f.aufguesse > 1 ? "" : "hidden"}>${zeile("ziehzeit_plus", "clock-plus", "Länger ziehen",
    ` · <span data-letzter>${letzterAufguss(f)}</span>`)}</div>`;
  return `<div class="app-gruppe">${nameZeile}${zeile("ziehzeit", "timer", "Ziehzeit")}${zeile("temperatur", "thermometer", "Temperatur")}${zeile("menge", "glass-water", "Menge")}${zeile("aufguesse", "layers", "Aufgüsse")}${plus}${aufwecken}</div>`;
}

function hinweiseHtml(g) {
  if (!g) return `<div class="app-hinweis app-hinweis-info">${ic("info")} Noch kein Gerät verbunden.</div>`;
  if (offline(g)) {
    // Die übrigen Hindernisse stammen vom letzten Kontakt, deshalb nur dieser eine Hinweis
    return `<div class="app-liste mb-3"><div class="app-karte app-hinweiskarte py-2"><span class="app-blase">${ic("wifi-off")}</span>
      <div class="app-hinweiskarte-text"><b>Gerät nicht erreichbar</b><span>Letzte Meldung
      <span data-seit="${g.letzterKontakt || ""}">${seit(g.letzterKontakt)}</span>. Der Tee startet nur, wenn es sich
      innerhalb von 2 Minuten meldet.</span></div></div></div>`;
  }
  if (!g.hindernisse.length) return "";
  return `<div class="app-liste mb-3">${g.hindernisse.map((h) => `<div class="app-karte app-hinweiskarte py-2"><span class="app-blase">${ic("triangle-alert")}</span><div class="app-hinweiskarte-text"><b>${esc(h)}</b></div></div>`).join("")}</div>`;
}

function presetChip(p, aktiv, ziel) {
  return `<a class="app-chip" href="${ziel}" aria-pressed="${aktiv}">
      <span class="ot-farbpunkt klein" style="--farbe:${esc(p.farbe)};width:.8rem;height:.8rem"></span>${esc(presetName(p))}</a>`;
}

function bruehenSeite(r) {
  const preset = r.id ? z.presets.find((p) => p.id === r.id) : null;
  if (!z.form || z.form.art !== "bruehen" || z.form.quelle !== (r.id || "")) {
    formStarten(preset ? presetWerte(preset) : { ...gespeicherteWerte() }, "bruehen");
    z.form.quelle = r.id || "";
  }
  const chips = z.presets.map((p) => presetChip(p, p.id === r.id, `#/bruehen/${encodeURIComponent(p.id)}`)).join("");
  const herkunft = preset ? `${esc(presetName(preset))} · ${preset.quelle === "app" ? "App-Preset" : "Preset"}` : "Eigene Einstellung";
  return `<div class="ot-bild" data-bild>${teeBild(z.form.farbe || "#5f8a3a")}<a class="app-zurueck" href="#/" aria-label="Zurück">${ic("chevron-left")}</a></div>
    <div class="row justify-content-center"><div class="col-lg-8">
      <div class="ot-titel"><h1>Tee zubereiten</h1><p>${herkunft}</p></div>
      <div class="ot-auswahl"><a class="app-chip" href="#/bruehen" aria-pressed="${!r.id}">${ic("sliders-horizontal")}Eigene</a>${chips}</div>
      <div data-hinweise>${hinweiseHtml(geraet())}</div>
      <div data-formular>${formularHtml()}</div>
      <div class="app-speichern"><button type="button" class="app-knopf app-knopf-gross" data-aktion="starten">${ic("play")} Brühen starten</button></div>
      <div class="app-neben"><button type="button" class="app-knopf-leise" data-aktion="planen">${ic("alarm-clock")} Später starten</button>
        <button type="button" class="app-knopf-leise" data-aktion="als-preset">${ic("bookmark")} Als Preset speichern</button></div>
    </div></div>`;
}

function presetZeile(p) {
  const eigen = p.quelle === "eigen";
  const ziel = eigen ? `#/presets/${encodeURIComponent(p.id)}` : `#/bruehen/${encodeURIComponent(p.id)}`;
  const knopf = eigen
    ? `<a class="app-knopf-leise app-knopf-rund" href="#/bruehen/${encodeURIComponent(p.id)}" aria-label="${esc(p.name)} zubereiten" title="Zubereiten" data-stopp>${ic("play")}</a>`
    : `<a class="app-knopf-leise app-knopf-rund" href="#/presets/neu/${encodeURIComponent(p.id)}" aria-label="${esc(p.name)} als Vorlage für ein eigenes Preset" title="Als Vorlage verwenden" data-stopp>${ic("copy")}</a>`;
  return `<div class="app-gruppe-zeile" data-ziel="${ziel}" role="link" tabindex="0">
      <span class="ot-farbpunkt${hellKlasse(p.farbe)}" style="--farbe:${esc(p.farbe)}">${ic(p.aufwecken ? "sunrise" : "leaf")}</span>
      <span class="ot-zeile-text"><b>${esc(presetName(p))}</b><small>${esc(presetText(p))}</small></span>${knopf}</div>`;
}

function presetsSeite() {
  const eigene = z.presets.filter((p) => p.quelle === "eigen");
  const app = z.presets.filter((p) => p.quelle === "app");
  const eigeneHtml = eigene.length ? `<div class="app-gruppe">${eigene.map(presetZeile).join("")}</div>`
    : `<div class="app-karte app-leer mb-4"><span class="app-blase app-blase-gross">${ic("leaf")}</span><h2>Noch keine eigenen Presets</h2>
        <p>Lege deine Lieblingstees an${app.length ? " oder nimm ein App-Preset als Vorlage" : ""}.</p><a class="app-knopf" href="#/presets/neu">${ic("plus")} Neues Preset</a></div>`;
  const appHtml = app.length ? `<div class="app-abschnitt mt-4"><h2 class="app-titel m-0">App-Presets</h2>
      <a class="app-link" href="#/einstellungen">${ic("settings")} Anpassen</a></div>
      <p class="app-leise small">Teesorten aus der Vorwerk-Liste. Antippen zum Zubereiten, ${ic("copy")} als Vorlage für ein
        eigenes Preset.</p>
      <div class="app-gruppe">${app.map(presetZeile).join("")}</div>` : "";
  return `<div class="row justify-content-center"><div class="col-lg-8">
    <div class="app-seitenkopf app-abschnitt"><div><h1>Presets</h1><p>Deine Teesorten</p></div>
      <a class="app-knopf-leise" href="#/presets/neu">${ic("plus")} Neu</a></div>
    <h2 class="app-titel">Eigene</h2>${eigeneHtml}${appHtml}</div></div>`;
}

function presetSeite(r) {
  const neu = r.id === "neu";
  const preset = neu ? null : z.presets.find((p) => p.id === r.id && p.quelle === "eigen");
  const vorlage = neu && r.vorlage ? z.presets.find((p) => p.id === r.vorlage) : null;
  if (!neu && !preset) return `<div class="app-karte app-leer mt-4"><h2>Preset nicht gefunden</h2><a class="app-knopf" href="#/presets">Zu den Presets</a></div>`;
  if (!z.form || z.form.art !== "preset" || z.form.id !== r.id || z.form.vorlage !== (r.vorlage || "")) {
    formStarten(preset ? presetWerte(preset) : vorlage ? presetWerte(vorlage) : { ...NEUES_PRESET, farbe: FARBEN[0] }, "preset", r.id);
    z.form.vorlage = r.vorlage || "";
  }
  // Feste Farben und ein bunter Knopf für eine eigene Farbe (Farbwähler des Browsers). Eine Farbe außerhalb der Liste
  // zeigt der bunte Knopf in der Mitte.
  const gewaehlt = (z.form.farbe || FARBEN[0]).toLowerCase();
  const eigen = !FARBEN.includes(gewaehlt);
  const farben = FARBEN.map((f) => `<button type="button" class="ot-farbe" style="--farbe:${f}" data-farbe="${f}" aria-pressed="${f === gewaehlt}" aria-label="Farbe ${f}"></button>`).join("")
    + `<label class="ot-farbe ot-farbe-eigen${eigen ? " aktiv" : ""}" style="--farbe:${esc(gewaehlt)}" title="Eigene Farbe">
        <input type="color" data-farbwahl value="${esc(gewaehlt)}" aria-label="Eigene Farbe wählen"></label>`;
  const unter = vorlage ? `Vorlage: ${esc(presetName(vorlage))}` : "Wird nur auf diesem Server gespeichert";
  return `<div class="row justify-content-center"><div class="col-lg-8">
    <div class="app-seitenkopf app-seitenkopf-zurueck"><a class="app-zurueck" href="#/presets" aria-label="Zurück">${ic("chevron-left")}</a>
      <div><h1>${neu ? "Neues Preset" : "Preset bearbeiten"}</h1><p>${unter}</p></div></div>
    <div data-formular>${formularHtml()}</div>
    <h2 class="app-titel mt-4">Farbe</h2><div class="app-karte mb-3"><div class="ot-farben">${farben}</div></div>
    <div class="app-speichern"><button type="button" class="app-knopf app-knopf-gross" data-aktion="preset-speichern">${ic("check")} Speichern</button></div>
    ${neu ? "" : `<div class="app-neben"><button type="button" class="app-knopf-leise app-gefahr" data-aktion="preset-loeschen">${ic("trash-2")} Löschen …</button></div>`}
  </div></div>`;
}

function einstellungenSeite() {
  const aus = new Set(z.einstellungen.appPresetsAus);
  const zeilen = z.alleAppPresets.map((p) => `<label class="ot-zeile${aus.has(p.id) ? " ot-aus" : ""}">
      <span class="ot-farbpunkt${hellKlasse(p.farbe)}" style="--farbe:${esc(p.farbe)}">${ic("leaf")}</span>
      <span class="ot-zeile-text"><span class="fw-semibold">${esc(presetName(p))}</span><small>${esc(presetText(p))}</small></span>
      <span class="form-check form-switch app-schalter"><input class="form-check-input" type="checkbox" role="switch" data-app-preset="${esc(p.id)}" ${aus.has(p.id) ? "" : "checked"} aria-label="${esc(presetName(p))} anzeigen"></span></label>`).join("");
  return `<div class="row justify-content-center"><div class="col-lg-8">
    <div class="app-seitenkopf"><h1>Einstellungen</h1></div>
    <h2 class="app-titel">Darstellung</h2>
    <div class="app-gruppe mb-4"><div class="ot-zeile">${ic("sun-moon")}<span class="ot-zeile-text"><span class="fw-semibold">Farbschema</span>
        <small>Nur auf diesem Gerät</small></span>
      <span class="app-segment" role="group" aria-label="Farbschema">${[["auto", "Auto"], ["hell", "Hell"], ["dunkel", "Dunkel"]].map(([w, t]) =>
        `<button type="button" data-farbschema-wahl="${w}" aria-pressed="${window.farbschema?.wahl() === w}">${t}</button>`).join("")}</span></div></div>
    <div class="app-abschnitt"><h2 class="app-titel m-0">App-Presets anzeigen</h2>
      <span class="d-flex gap-2"><button type="button" class="app-knopf-leise" data-aktion="app-presets-alle">Alle</button>
      <button type="button" class="app-knopf-leise" data-aktion="app-presets-keine">Keine</button></span></div>
    <p class="app-leise small">Die neun Teesorten aus der Vorwerk-Liste mit ihren Werten. Ausgeblendete erscheinen weder in der
      Übersicht noch bei den Presets. Gilt für alle, die diese App nutzen.</p>
    <div class="app-gruppe">${zeilen || `<div class="ot-zeile app-leise">Wird geladen …</div>`}</div>
    <h2 class="app-titel mt-4">Über openTemial</h2>
    <div class="app-gruppe"><div class="ot-zeile">${ic("info")}<span class="ot-zeile-text"><span class="fw-semibold">Version</span>
        <small>Änderungen stehen im Changelog</small></span><span class="app-leise">${esc(versionText(z.info) || "unbekannt")}</span></div></div>
    <p class="app-leise small mt-3">openTemial ist inoffiziell und hat keine Verbindung zu Vorwerk. „Temial“ ist eine Marke von Vorwerk.</p>
  </div></div>`;
}

async function appPresetsSetzen(aus) {
  const r = await api("PUT", "/einstellungen", { appPresetsAus: aus });
  if (!r.ok) return meldung(r.daten?.fehler || "Speichern fehlgeschlagen", "fehler");
  z.einstellungen = r.daten;
  await presetsLaden();
  neuZeichnen();
}

async function alleAppPresetsLaden() {
  const r = await api("GET", "/presets?alle=1");
  if (r.ok) z.alleAppPresets = r.daten.filter((p) => p.quelle === "app");
}

// --- Verlauf und Statistik -----------------------------------------------------------------------------------------

// Herkunft kurz neben der Uhrzeit; „am Gerät“ steht schon im Namen
const QUELLEN = { app: "App", qr: "Vorwerk-Code", geraet: "" };
const WOCHENTAGE = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
const liter = (ml) => `${(ml / 1000).toLocaleString("de-DE", { maximumFractionDigits: 1 })}`;
const eintragName = (e) => e.name || (e.quelle === "geraet" ? "Am Gerät eingestellt" : "Tee");

function tagTitel(datum) {
  const heute = new Date(); heute.setHours(0, 0, 0, 0);
  const tag = new Date(datum); tag.setHours(0, 0, 0, 0);
  const diff = Math.round((heute - tag) / 86400000);
  if (diff === 0) return "Heute";
  if (diff === 1) return "Gestern";
  return tag.toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "long",
    ...(tag.getFullYear() !== heute.getFullYear() ? { year: "numeric" } : {}) });
}

function statistikHtml(s) {
  if (!s) return "";
  const liebling = s.sorten.find((x) => x.name);
  const kachel = (icon, titel, wert, klein, fuss = "") => `<div class="app-karte app-kachel">
      <span class="app-kachel-titel">${ic(icon, "app-kachel-ic")}${titel}</span>
      <span class="app-kachel-wert">${wert}${klein ? `<small>${klein}</small>` : ""}</span>${fuss ? `<span class="app-kachel-fuss">${fuss}</span>` : ""}</div>`;
  const kacheln = `<div class="app-kacheln ot-statistik mb-4">
      ${kachel("coffee", "Heute", s.heute.anzahl, s.heute.anzahl === 1 ? "Aufguss" : "Aufgüsse", s.heute.ml ? `${liter(s.heute.ml)} l` : "")}
      ${kachel("history", "7 Tage", s.woche, s.woche === 1 ? "Aufguss" : "Aufgüsse")}
      ${kachel("glass-water", "Gesamt", liter(s.gesamt.ml), "l", `${s.gesamt.anzahl} ${s.gesamt.anzahl === 1 ? "Aufguss" : "Aufgüsse"}`)}
      ${kachel("leaf", "Liebling", liebling ? esc(liebling.name) : "–", "", liebling ? `${liebling.anzahl}×` : "")}</div>`;
  const max = Math.max(1, ...s.tage.map((d) => d.anzahl));
  const balken = s.tage.map((d, i) => {
    const tag = new Date(d.datum);
    const letzter = i === s.tage.length - 1;
    return `<div class="ot-balken${letzter ? " heute" : ""}" title="${esc(tag.toLocaleDateString("de-DE"))}: ${d.anzahl}">
        <span class="ot-balken-flaeche"><span class="ot-balken-zahl">${d.anzahl || ""}</span><span class="ot-balken-saeule" style="--h:${(d.anzahl / max) * 100}%"></span></span>
        <span class="ot-balken-tag">${WOCHENTAGE[tag.getDay()]}</span></div>`;
  }).join("");
  const diagramm = `<h2 class="app-titel">Letzte 14 Tage</h2><div class="app-karte ot-diagramm mb-4" role="img"
      aria-label="Aufgüsse je Tag in den letzten 14 Tagen">${balken}</div>`;
  const maxSorte = Math.max(1, ...s.sorten.map((x) => x.anzahl));
  const sorten = s.sorten.length ? `<h2 class="app-titel">Am häufigsten</h2><div class="app-gruppe mb-4">${s.sorten.map((x) => `<div class="ot-zeile">
      <span class="ot-farbpunkt${hellKlasse(x.farbe)}" style="--farbe:${esc(x.farbe || "#8a6a3b")}">${ic("leaf")}</span>
      <span class="ot-zeile-text"><span class="fw-semibold">${esc(x.name || "Am Gerät eingestellt")}</span>
        <span class="ot-anteil"><span style="--anteil:${(x.anzahl / maxSorte) * 100}%"></span></span></span>
      <span class="ot-zeile-wert">${x.anzahl}</span></div>`).join("")}</div>` : "";
  return kacheln + `<div class="row g-4"><div class="col-lg-7">${diagramm}</div><div class="col-lg-5">${sorten}</div></div>`;
}

function eintragZeile(e) {
  const zeit = new Date(e.zeit * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  const werte = [e.aufguesse > 1 ? `Aufguss ${e.aufguss}/${e.aufguesse}` : null,
    e.temperatur != null ? `${e.temperatur} °C` : null, e.menge != null ? `${e.menge} ml` : null,
    e.ziehzeit != null ? `${minSek(e.ziehzeit)} min` : null, e.abgebrochen ? "abgebrochen" : null].filter(Boolean)
    .map((w) => `<span class="text-nowrap">${esc(w)}</span>`).join(" · ");
  return `<div class="app-gruppe-zeile ot-eintrag${e.abgebrochen ? " ot-aus" : ""}" data-nochmal="${e.id}" role="button" tabindex="0"
      aria-label="${esc(eintragName(e))} nochmal zubereiten">
      <span class="ot-farbpunkt${hellKlasse(e.farbe)}" style="--farbe:${esc(e.farbe || "#8a6a3b")}">${ic(e.aufwecken ? "sunrise" : "leaf")}</span>
      <span class="ot-zeile-text"><b>${esc(eintragName(e))}</b><small>${werte}</small></span>
      <span class="ot-eintrag-zeit"><span>${zeit}</span><small>${QUELLEN[e.quelle] || ""}</small></span>
      <button type="button" class="ot-eintrag-loeschen" data-verlauf-loeschen="${e.id}" aria-label="Eintrag löschen" title="Löschen" data-stopp>${ic("trash-2")}</button></div>`;
}

function wartungHtml() {
  // Letzte Wartung je Art. „Ausgusskammer leeren“ meldet das Gerät nicht, sie fehlt deshalb.
  const zeilen = Object.entries(WARTUNGEN).map(([art, name]) => {
    const ende = z.wartung.letzte[art];
    return `<div class="ot-zeile">${ic(art === "entkalken" ? "droplets" : "droplet")}<span class="ot-zeile-text"><span class="fw-semibold">${name}</span>
      <small>${ende ? new Date(ende * 1000).toLocaleDateString("de-DE", { day: "numeric", month: "long", year: "numeric" }) : "noch nicht erfasst"}</small></span>
      ${ende ? `<span class="ot-eintrag-zeit"><span data-seit="${ende}">${seit(ende)}</span></span>` : ""}</div>`;
  }).join("");
  return `<h2 class="app-titel">Wartung</h2><div class="app-gruppe mb-4">${zeilen}</div>`;
}

function verlaufSeite() {
  const v = z.verlauf;
  const kopf = `<div class="app-seitenkopf"><div><h1>Verlauf</h1><p>Deine Tees und Aufgüsse</p></div></div>`;
  if (!v.geladen) {
    return `<div class="row justify-content-center"><div class="col-lg-10">${kopf}<p class="app-leise">${v.fehler
      ? `${ic("wifi-off")} ${esc(v.fehler)}. Der Verlauf wird geladen, sobald die Verbindung wieder steht.` : "Wird geladen …"}</p></div></div>`;
  }
  if (!v.eintraege.length) {
    return `<div class="row justify-content-center"><div class="col-lg-10">${kopf}<div class="app-karte app-leer">
      <span class="app-blase app-blase-gross">${ic("history")}</span><h2>Noch kein Tee im Verlauf</h2>
      <p>Jeder fertige Aufguss erscheint hier, auch Tees, die am Gerät oder per Vorwerk-Code gestartet wurden.</p>
      <a class="app-knopf" href="#/bruehen">${ic("coffee")} Tee zubereiten</a></div><div class="mt-4">${wartungHtml()}</div></div></div>`;
  }
  const tage = [];
  for (const e of v.eintraege) {
    const datum = new Date(e.zeit * 1000).toDateString();
    if (!tage.length || tage[tage.length - 1].datum !== datum) tage.push({ datum, eintraege: [] });
    tage[tage.length - 1].eintraege.push(e);
  }
  const liste = tage.map((t) => `<h2 class="app-titel">${esc(tagTitel(t.datum))}</h2>
      <div class="app-gruppe mb-4">${t.eintraege.map(eintragZeile).join("")}</div>`).join("");
  const mehr = v.mehr ? `<div class="app-neben"><button type="button" class="app-knopf-leise" data-aktion="verlauf-mehr" ${v.laedt ? "disabled" : ""}>Ältere laden</button></div>` : "";
  return `<div class="row justify-content-center"><div class="col-lg-10">${kopf}${statistikHtml(v.statistik)}${wartungHtml()}
    <p class="app-leise small">Antippen, um einen Tee mit denselben Werten nochmal zuzubereiten.</p>${liste}${mehr}</div></div>`;
}

async function verlaufLaden(aeltere = false) {
  const v = z.verlauf;
  if (v.laedt) return;
  v.laedt = true;
  const vor = aeltere && v.eintraege.length ? `&vor=${v.eintraege[v.eintraege.length - 1].id}` : "";
  const [liste, statistik] = await Promise.all([api("GET", `/verlauf?anzahl=50${vor}`), aeltere ? null : api("GET", "/statistik")]);
  v.laedt = false;
  if (!liste.ok) {
    // Ohne Server keine Meldungsflut: Die Seite zeigt den Fehler, nach dem Wiederverbinden wird neu geladen.
    v.fehler = liste.daten?.fehler || "Verlauf nicht geladen";
    if (route().seite === "verlauf") neuZeichnen();
    return;
  }
  v.fehler = null;
  v.eintraege = aeltere ? [...v.eintraege, ...liste.daten.eintraege] : liste.daten.eintraege;
  v.mehr = liste.daten.mehr;
  if (statistik?.ok) v.statistik = statistik.daten;
  v.geladen = true;
  if (route().seite === "verlauf") {
    const y = window.scrollY;
    neuZeichnen();
    window.scrollTo(0, y);
  }
}

function nochmal(id) {
  const e = z.verlauf.eintraege.find((x) => x.id === Number(id));
  if (!e) return;
  const gr = z.grenzen || {};
  const passend = (feld, wert) => (wert == null ? STANDARD_WERTE[feld]
    : gr[feld] ? Math.min(gr[feld].max, Math.max(gr[feld].min, wert)) : wert);
  formStarten({ name: e.name || "Tee", temperatur: passend("temperatur", e.temperatur), menge: passend("menge", e.menge),
    ziehzeit: passend("ziehzeit", e.ziehzeit), aufguesse: passend("aufguesse", e.aufguesse), aufwecken: e.aufwecken,
    ...(e.farbe ? { farbe: e.farbe } : {}) }, "bruehen");
  z.form.quelle = "";
  location.hash = "#/bruehen";
}

async function eintragLoeschen(id) {
  const e = z.verlauf.eintraege.find((x) => x.id === Number(id));
  if (!e || !(await fragen("Eintrag löschen?", `„${eintragName(e)}“ wird aus dem Verlauf und der Statistik entfernt.`, "Löschen"))) return;
  const r = await api("DELETE", `/verlauf/${e.id}`);
  if (!r.ok && r.status !== 404) return meldung(r.daten?.fehler || "Löschen fehlgeschlagen", "fehler");
  await verlaufLaden();
}

// --- Geplanter Tee --------------------------------------------------------------------------------------------------
// Die Pläne liegen auf dem Server (/api/geplant), der zur Zeit einen normalen Brühauftrag sendet. Ist das Gerät dann nicht
// bereit, startet nichts und der Plan zeigt den Grund. Beim Einplanen warnt die App schon, was jetzt dagegen spricht.

const PLAN_OFFEN = ["geplant", "sendet"];
const zweistellig = (n) => String(n).padStart(2, "0");
const datumWert = (d) => `${d.getFullYear()}-${zweistellig(d.getMonth() + 1)}-${zweistellig(d.getDate())}`;
const uhrzeitWert = (d) => `${zweistellig(d.getHours())}:${zweistellig(d.getMinutes())}`;
const uhr = (epoch) => uhrzeitWert(new Date(epoch * 1000));

function tagIn(tage) {
  const d = new Date();
  d.setDate(d.getDate() + tage);
  return datumWert(d);
}

function planEpoch(pz) {
  if (!pz || !pz.datum || !pz.uhrzeit) return null;
  const t = new Date(`${pz.datum}T${pz.uhrzeit}`).getTime();
  return Number.isNaN(t) ? null : Math.round(t / 1000);
}

function naechsteZeit(uhrzeit) {
  // Heute, wenn die Uhrzeit noch mindestens zwei Minuten entfernt ist, sonst morgen
  const [h, m] = uhrzeit.split(":").map(Number);
  const d = new Date();
  d.setHours(h, m, 0, 0);
  if (d.getTime() < Date.now() + 120000) d.setDate(d.getDate() + 1);
  return { datum: datumWert(d), uhrzeit };
}

function gespeicherteUhrzeit() {
  try { return localStorage.getItem("plan-uhrzeit") || "07:00"; } catch { return "07:00"; }
}

function tagWort(epoch) {
  const d = new Date(epoch * 1000);
  const heute = new Date(); heute.setHours(0, 0, 0, 0);
  const tag = new Date(d); tag.setHours(0, 0, 0, 0);
  const diff = Math.round((tag - heute) / 86400000);
  if (diff === 0) return "heute";
  if (diff === 1) return "morgen";
  if (diff === -1) return "gestern";
  return d.toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "short" });
}

const grossAnfang = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const zeitText = (epoch) => `${grossAnfang(tagWort(epoch))}, ${uhr(epoch)}`;

function planWarnungen(g, zeit, ausser = null) {
  // Wie der Server (planer.py): Gerätezustand jetzt, erforderliche Wartung, lange kein Kontakt, Pläne kurz davor/danach
  if (!g) return ["Noch kein Gerät verbunden"];
  const w = [...g.geraeteHindernisse];
  for (const e of g.empfehlungen || []) if (e.stufe === 2) w.push(`${EMPFEHLUNGEN[e.art] || e.art} erforderlich`);
  if (!g.verbunden && g.letzterKontakt && Date.now() / 1000 - g.letzterKontakt > 300) w.push(`Gerät hat sich zuletzt ${seit(g.letzterKontakt)} gemeldet`);
  if (zeit) {
    for (const p of z.geplant) {
      if (p.id !== ausser && p.serie === g.serie && PLAN_OFFEN.includes(p.status) && Math.abs(p.zeit - zeit) < 1200) {
        w.push(`Um ${uhr(p.zeit)} ist schon „${p.parameter.name}“ geplant`);
      }
    }
  }
  return w;
}

function planHinweiseHtml(warnungen) {
  const karten = warnungen.map((h) => `<div class="app-karte app-hinweiskarte py-2"><span class="app-blase">${ic("triangle-alert")}</span>
      <div class="app-hinweiskarte-text"><b>${esc(h)}</b></div></div>`).join("");
  // Aufwecken spült Wasser in den Abwassertank. Ist er fast voll, hält das Gerät an, bis jemand ihn leert.
  const aufwecken = z.form?.aufwecken ? `<div class="app-liste mb-3"><div class="app-karte app-hinweiskarte py-2">
      <span class="app-blase">${ic("trash")}</span><div class="app-hinweiskarte-text"><b>Abwassertank vorher leeren</b>
      <span>Aufwecken spült Wasser in den Abwassertank. Ist er fast voll, hält das Gerät an, bis er geleert ist.</span></div></div></div>` : "";
  return `${karten ? `<p class="app-leise small mb-2">Stand jetzt, bitte bis zum Start beheben:</p><div class="app-liste mb-3">${karten}</div>` : ""}
    ${aufwecken}<p class="app-leise small">${ic("info")} Vorher den Tee in die Brühkammer geben, den Deckel schließen und genug Wasser einfüllen.</p>`;
}

function zeitzone() {
  // Zur Kontrolle beim Einplanen: Die App rechnet Datum und Uhrzeit in der Zeitzone dieses Browsers um
  const min = -new Date().getTimezoneOffset();
  const versatz = `UTC${min < 0 ? "−" : "+"}${Math.floor(Math.abs(min) / 60)}${Math.abs(min) % 60 ? `:${zweistellig(Math.abs(min) % 60)}` : ""}`;
  let name = "";
  try { name = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { /* ohne Namen geht es auch */ }
  return name ? `${name}, ${versatz}` : versatz;
}

function planZeitHinweis() {
  const e = planEpoch(z.planZeit);
  if (!e) return "Bitte Datum und Uhrzeit wählen.";
  if (e < Date.now() / 1000 + 60) return "Diese Zeit ist schon vorbei.";
  const tag = tagWort(e);
  const wann = ["heute", "morgen"].includes(tag) ? tag : `am ${tag}`;
  return `Startet ${wann} um ${uhr(e)} Uhr. Im Standby kann es bis etwa eine Minute später werden.`;
}

function zeitWahlHtml() {
  const pz = z.planZeit;
  const chip = (tage, text) => `<button type="button" class="app-chip" data-plan-tag="${tagIn(tage)}" aria-pressed="${pz.datum === tagIn(tage)}">${text}</button>`;
  return `<div class="ot-plan-tage">${chip(0, "Heute")}${chip(1, "Morgen")}</div>
    <div class="ot-planzeit"><input type="date" class="form-control" data-plan-datum value="${esc(pz.datum)}" min="${tagIn(0)}" max="${tagIn(7)}" aria-label="Datum">
      <input type="time" class="form-control" data-plan-uhrzeit value="${esc(pz.uhrzeit)}" aria-label="Uhrzeit"></div>
    <p class="app-leise small mt-2 mb-0" data-plan-text>${esc(planZeitHinweis())}</p>
    <p class="app-leise small mt-1 mb-0">Jetzt ist es <span data-uhr-jetzt>${uhrzeitWert(new Date())}</span> Uhr (${esc(zeitzone())}).</p>`;
}

function planAnzeigeAktualisieren() {
  // Nur Teile tauschen, damit die Eingabefelder den Fokus behalten
  document.querySelectorAll("[data-plan-tag]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.planTag === z.planZeit.datum)));
  const datum = $("[data-plan-datum]");
  if (datum && datum.value !== z.planZeit.datum) datum.value = z.planZeit.datum;
  const text = $("[data-plan-text]");
  if (text) text.textContent = planZeitHinweis();
  const warnungen = $("[data-plan-warnungen]");
  if (warnungen) warnungen.innerHTML = planHinweiseHtml(planWarnungen(geraet(), planEpoch(z.planZeit), z.form?.art === "geplant" ? z.form.id : null));
}

function planErgebnis(p) {
  // Gestartet: Läuft die Teerunde des Plans noch am Gerät, oder ist sie laut Verlauf fertig bzw. abgebrochen?
  // Verbunden über die uniqueId des Auftrags (reihe). Ältere Pläne haben keine und bleiben bei „Gestartet“.
  const g = geraet();
  const r = g && !offline(g) ? g.runde : null;
  if (p.reihe && r && r.reihe === p.reihe && !r.beendet) return `<span class="status status-gut">Läuft</span>`;
  if (p.ergebnis?.abgebrochen) return `<span class="status status-achtung">Abgebrochen</span>`;
  if (p.ergebnis) return `<span class="status status-gut">Fertig</span>`;
  return `<span class="status status-gut">Gestartet</span>`;
}

function planZeile(p) {
  const offen = PLAN_OFFEN.includes(p.status);
  const knopf = (attr, icon, titel) => `<button type="button" class="ot-eintrag-loeschen" ${attr} aria-label="${titel}" title="${titel}" data-stopp>${ic(icon)}</button>`;
  const status = p.status === "gestartet" ? planErgebnis(p) : {
    sendet: `<span class="status status-neutral">Wartet auf das Gerät</span>`,
    nicht_gestartet: `<span class="status status-achtung">Nicht gestartet</span>`,
  }[p.status] || "";
  const grund = p.status === "nicht_gestartet" && p.gruende.length ? `<small>${esc(p.gruende.join(" · "))}</small>` : "";
  let knoepfe = "";
  if (p.status === "geplant") knoepfe = knopf(`data-plan-loeschen="${esc(p.id)}"`, "trash-2", "Löschen");
  if (!offen) {
    knoepfe = (p.status === "nicht_gestartet" ? knopf(`data-plan-jetzt="${esc(p.id)}"`, "play", "Jetzt starten") : "")
      + `<a class="ot-eintrag-loeschen" href="#/geplant/neu/${encodeURIComponent(p.id)}" aria-label="Erneut einplanen" title="Erneut einplanen" data-stopp>${ic("calendar-plus")}</a>`
      + knopf(`data-plan-loeschen="${esc(p.id)}"`, "x", "Entfernen");
  }
  const ziel = p.status === "geplant" ? `#/geplant/${encodeURIComponent(p.id)}` : !offen ? `#/geplant/neu/${encodeURIComponent(p.id)}` : "";
  return `<div class="app-gruppe-zeile ot-plan${offen ? "" : " ot-plan-erledigt"}" ${ziel ? `data-ziel="${ziel}" role="link" tabindex="0"` : ""}>
      <span class="ot-farbpunkt${hellKlasse(p.parameter.farbe)}" style="--farbe:${esc(p.parameter.farbe)}">${ic("alarm-clock")}</span>
      <span class="ot-zeile-text"><b>${esc(zeitText(p.zeit))} · ${esc(p.parameter.name)}</b><small>${esc(presetText(p.parameter))}</small>
        ${grund}${status ? `<span class="mt-1">${status}</span>` : ""}</span>
      <span class="ot-plan-knoepfe">${knoepfe}</span></div>`;
}

function geplantHtml() {
  // Offene Pläne und was in den letzten 24 h gelaufen ist; ältere unter „Alle“
  const jetzt = Date.now() / 1000;
  const sichtbar = z.geplant.filter((p) => PLAN_OFFEN.includes(p.status) || jetzt - (p.ausgefuehrt || p.zeit) < 86400);
  if (!sichtbar.length) return "";
  const alle = z.geplant.length > sichtbar.length ? `<a class="app-link" href="#/geplant">Alle</a>` : "";
  return `<div class="app-abschnitt"><h2 class="app-titel m-0">Geplant</h2>${alle}</div>
    <div class="app-gruppe mb-4">${sichtbar.map(planZeile).join("")}</div>`;
}

function geplantSeite() {
  const liste = z.geplant.length ? `<div class="app-gruppe">${z.geplant.map(planZeile).join("")}</div>`
    : `<div class="app-karte app-leer"><span class="app-blase app-blase-gross">${ic("alarm-clock")}</span><h2>Nichts geplant</h2>
        <p>Beim Zubereiten „Später starten“ wählen, zum Beispiel abends für den Tee am Morgen.</p>
        <a class="app-knopf" href="#/bruehen">${ic("coffee")} Tee zubereiten</a></div>`;
  return `<div class="row justify-content-center"><div class="col-lg-8">
    <div class="app-seitenkopf app-seitenkopf-zurueck"><a class="app-zurueck" href="#/" aria-label="Zurück">${ic("chevron-left")}</a>
      <div><h1>Geplant</h1><p>Tees, die zu einer festen Zeit starten</p></div></div>${liste}</div></div>`;
}

function planSeite(r) {
  // #/geplant/<id>: offenen Plan bearbeiten. #/geplant/neu/<id>: mit denselben Werten erneut einplanen.
  const neu = r.id === "neu";
  const quelle = z.geplant.find((p) => p.id === (neu ? r.vorlage : r.id));
  if (!quelle) return `<div class="app-karte app-leer mt-4"><h2>Plan nicht gefunden</h2><a class="app-knopf" href="#/">Zur Übersicht</a></div>`;
  const erneut = neu || quelle.status !== "geplant";     // Gelaufenes lässt sich nur erneut einplanen
  const id = erneut ? "neu" : quelle.id;
  const schluessel = `${id}/${quelle.id}`;
  if (!z.form || z.form.art !== "geplant" || z.form.schluessel !== schluessel) {
    formStarten({ ...quelle.parameter }, "geplant", id);
    z.form.schluessel = schluessel;
    z.form.preset = quelle.preset || null;
    z.planZeit = erneut ? naechsteZeit(uhr(quelle.zeit)) : { datum: datumWert(new Date(quelle.zeit * 1000)), uhrzeit: uhr(quelle.zeit) };
  }
  return `<div class="row justify-content-center"><div class="col-lg-8">
    <div class="app-seitenkopf app-seitenkopf-zurueck"><a class="app-zurueck" href="#/" aria-label="Zurück">${ic("chevron-left")}</a>
      <div><h1>${erneut ? "Erneut einplanen" : "Geplanter Tee"}</h1><p>${erneut ? "Mit denselben Werten" : "Startet von selbst zur gewählten Zeit"}</p></div></div>
    <h2 class="app-titel">Start</h2><div class="app-karte mb-3">${zeitWahlHtml()}</div>
    <div data-plan-warnungen>${planHinweiseHtml(planWarnungen(geraet(), planEpoch(z.planZeit), id))}</div>
    <h2 class="app-titel mt-3">Tee</h2><div data-formular>${formularHtml()}</div>
    <div class="app-speichern"><button type="button" class="app-knopf app-knopf-gross" data-aktion="plan-speichern">${ic(erneut ? "alarm-clock" : "check")} ${erneut ? "Einplanen" : "Speichern"}</button></div>
    ${erneut ? "" : `<div class="app-neben"><button type="button" class="app-knopf-leise app-gefahr" data-aktion="plan-loeschen">${ic("trash-2")} Löschen …</button></div>`}
  </div></div>`;
}

function planenOeffnen() {
  // Blatt „Später starten“ auf der Seite Zubereiten: Werte aus dem Formular, nur noch die Zeit wählen
  if (!geraet()) return meldung("Noch kein Gerät verbunden.", "fehler");
  z.planZeit = naechsteZeit(gespeicherteUhrzeit());
  const el = $("#blatt-planen");
  $("[data-planen]", el).innerHTML = `${zeitWahlHtml()}<div class="mt-3" data-plan-warnungen>${planHinweiseHtml(planWarnungen(geraet(), planEpoch(z.planZeit)))}</div>`;
  el.addEventListener("hidden.bs.modal", () => { $("[data-planen]", el).innerHTML = ""; }, { once: true });
  bootstrap.Modal.getOrCreateInstance(el).show();
}

async function planSpeichern() {
  const g = geraet();
  if (!g) return meldung("Noch kein Gerät verbunden.", "fehler");
  const zeit = planEpoch(z.planZeit);
  if (!zeit || zeit < Date.now() / 1000 + 60) return meldung("Bitte eine Zeit in der Zukunft wählen.", "fehler");
  if (z.sendet) return;
  const f = z.form;
  const preset = f.art === "bruehen" ? f.quelle : f.preset;
  const daten = { ...formWerte(), serie: g.serie, zeit, ...(preset ? { preset } : {}) };
  const aendern = f.art === "geplant" && f.id !== "neu";
  z.sendet = true;
  navigation(route());
  const r = aendern ? await api("PUT", `/geplant/${encodeURIComponent(f.id)}`, daten) : await api("POST", "/geplant", daten);
  z.sendet = false;
  navigation(route());
  if (r.ok) {
    try {
      localStorage.setItem("plan-uhrzeit", z.planZeit.uhrzeit);
      localStorage.setItem("letzte-werte", JSON.stringify(formWerte()));
    } catch { /* ohne Speicher geht es auch */ }
    const w = r.daten.warnungen || [];
    const text = `${aendern ? "Gespeichert" : "Eingeplant"}: ${zeitText(r.daten.plan.zeit)} Uhr, ${r.daten.plan.parameter.name}.`;
    meldung(w.length ? `${text} Achtung: ${w.join(" · ")}` : text, w.length ? "warnung" : "info");
    bootstrap.Modal.getInstance($("#blatt-planen"))?.hide();
    await geplantLaden();
    z.form = null;
    location.hash = "#/";
    return;
  }
  if (r.status === 422) {
    const felder = r.daten.felder || {};
    fehlerZeigen(felder);
    meldung(felder.zeit ? `Zeit: ${felder.zeit}` : felder.serie ? "Gerät unbekannt" : "Bitte die markierten Werte prüfen.", "fehler");
  } else {
    meldung(r.daten?.fehler || "Speichern fehlgeschlagen", "fehler");
  }
}

async function planLoeschen(id) {
  const p = z.geplant.find((x) => x.id === id);
  if (!p) return;
  if (p.status === "geplant" && !(await fragen("Geplanten Tee löschen?",
    `„${p.parameter.name}“ startet dann nicht ${tagWort(p.zeit)} um ${uhr(p.zeit)} Uhr.`, "Löschen"))) return;
  const r = await api("DELETE", `/geplant/${encodeURIComponent(id)}`);
  if (!r.ok && r.status !== 404) return meldung(r.daten?.fehler || "Löschen fehlgeschlagen", "fehler");
  await geplantLaden();
  if (route().seite === "geplant" && route().id) {
    z.form = null;
    location.hash = "#/";
  } else {
    geplantAktualisieren();
  }
}

function planJetzt(id) {
  const p = z.geplant.find((x) => x.id === id);
  if (!p) return;
  formStarten({ ...p.parameter }, "bruehen");
  z.form.quelle = "";
  location.hash = "#/bruehen";
}

async function geplantLaden() {
  const r = await api("GET", "/geplant");
  if (r.ok) z.geplant = r.daten;
}

function geplantAktualisieren() {
  const r = route();
  if (r.seite === "uebersicht") setzen($('[data-teil="geplant"]'), geplantHtml());
  else if (r.seite === "geplant" && !r.id) {
    const y = window.scrollY;
    neuZeichnen();
    window.scrollTo(0, y);
  }
}

// --- Darstellung ----------------------------------------------------------------------------------------------------

let letzteSeite = null;
let vorigeSeite = null;     // ohne Nebenwirkung von neuZeichnen, um das Aufrufen einer Seite zu erkennen

function zeichnen() {
  const r = route();
  const schluessel = `${r.seite}/${r.id}/${r.vorlage}`;
  const v = z.verlauf;
  if (r.seite === "verlauf" && (vorigeSeite !== "verlauf" || (!v.geladen && !v.fehler)) && !v.laedt) verlaufLaden();
  vorigeSeite = r.seite;
  navigation(r);
  setzen($("[data-banner]"), updateHtml() + bannerHtml(geraet(), r));
  if (schluessel !== letzteSeite) {
    letzteSeite = schluessel;
    if (r.seite === "einstellungen" && !z.alleAppPresets.length) alleAppPresetsLaden().then(neuZeichnen);
    const html = { uebersicht, bruehen: bruehenSeite, presets: r.id ? presetSeite : presetsSeite,
      geplant: r.id ? planSeite : geplantSeite, einstellungen: einstellungenSeite, verlauf: verlaufSeite }[r.seite]?.(r)
      ?? `<div class="app-karte app-leer mt-4"><h2>Seite nicht gefunden</h2><a class="app-knopf" href="#/">Zur Übersicht</a></div>`;
    $("[data-inhalt]").innerHTML = html;
    window.scrollTo(0, 0);
    // gewähltes Preset in der Chip-Leiste sichtbar machen
    $('.ot-auswahl [aria-pressed="true"]')?.scrollIntoView({ block: "nearest", inline: "center" });
  } else if (r.seite === "uebersicht") {
    uebersichtAktualisieren();
  } else if (r.seite === "bruehen") {
    setzen($("[data-hinweise]"), hinweiseHtml(geraet()));
  }
  $("[data-sse-status]").textContent = z.sse ? "" : "Live-Verbindung getrennt …";
}

function neuZeichnen() {
  letzteSeite = null;
  zeichnen();
}

let letzteVerbindung = null;

function ticken() {
  const g = geraet();
  // Standby → nicht erreichbar ergibt sich nur aus der Zeit, ohne Ereignis vom Server
  const art = g ? verbindung(g).art : null;
  if (art !== letzteVerbindung) {
    const erstes = letzteVerbindung === null;
    letzteVerbindung = art;
    if (!erstes) zeichnen();
  }
  document.querySelectorAll("[data-seit]").forEach((el) => { el.textContent = seit(Number(el.dataset.seit)); });
  document.querySelectorAll("[data-uhr-jetzt]").forEach((el) => { el.textContent = uhrzeitWert(new Date()); });
  if (g && route().seite === "uebersicht") {
    const rest = restzeit(g);
    const el = $("[data-countdown]");
    if (el && rest !== null) el.textContent = minSek(rest);
    const ring = $("[data-ring]");
    if (ring && el) ring.setAttribute("stroke-dashoffset", String(2 * Math.PI * 52 * (1 - fortschritt(g))));
  }
}

// --- Formular-Bedienung ---------------------------------------------------------------------------------------------

function wertSetzen(feld, wert) {
  const gr = z.grenzen?.[feld];
  if (gr) wert = Math.min(gr.max, Math.max(gr.min, wert));
  z.form[feld] = wert;
  plusAktualisieren();
  const anzeige = $(`[data-wert="${feld}"]`);
  if (anzeige) anzeige.textContent = FORMAT[feld](wert);
  const regler = $(`[data-regler="${feld}"]`);
  if (regler && Number(regler.value) !== wert) regler.value = wert;
  fehlerZeigen({});
}

function farbeSetzen(farbe) {
  // Nur Markierungen tauschen, nicht neu zeichnen: sonst schließt sich der Farbwähler beim Ziehen
  farbe = farbe.toLowerCase();
  z.form.farbe = farbe;
  document.querySelectorAll("[data-farbe]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.farbe === farbe)));
  const wahl = $("[data-farbwahl]");
  if (!wahl) return;
  const knopf = wahl.closest(".ot-farbe-eigen");
  knopf.classList.toggle("aktiv", !FARBEN.includes(farbe));
  knopf.style.setProperty("--farbe", farbe);
  if (wahl.value !== farbe) wahl.value = farbe;
}

function fehlerZeigen(felder) {
  document.querySelectorAll("[data-fehler]").forEach((el) => {
    const text = felder[el.dataset.fehler];
    el.hidden = !text;
    el.textContent = text || "";
  });
}

function formWerte() {
  const f = z.form;
  return { name: f.name, temperatur: f.temperatur, menge: f.menge, ziehzeit: f.ziehzeit, aufguesse: f.aufguesse,
    ziehzeit_plus: f.aufguesse > 1 ? f.ziehzeit_plus || 0 : 0, aufwecken: f.aufwecken, ...(f.farbe ? { farbe: f.farbe } : {}) };
}

function gespeicherteWerte() {
  try { return JSON.parse(localStorage.getItem("letzte-werte")) || {}; } catch { return {}; }
}

async function starten() {
  const g = geraet();
  if (!g) return meldung("Noch kein Gerät verbunden.", "fehler");
  if (z.sendet) return;
  const warAus = offline(g);
  z.sendet = true;
  navigation(route());
  const werte = formWerte();
  const r = await api("POST", `/geraete/${encodeURIComponent(g.serie)}/bruehen`,
    z.form.quelle ? { ...werte, preset: z.form.quelle } : werte);
  z.sendet = false;
  if (r.status === 202) {
    try { localStorage.setItem("letzte-werte", JSON.stringify(werte)); } catch { /* ohne Speicher geht es auch */ }
    meldung(r.daten.status !== "wartet" ? "Tee wird zubereitet."
      : warAus ? "Gerät nicht erreichbar. Der Tee startet, wenn es sich innerhalb von 2 Minuten meldet."
        : "Gerät ist im Standby. Der Tee startet beim nächsten Kontakt.");
    z.form = null;
    location.hash = "#/";
    return;
  }
  navigation(route());
  if (r.status === 422) {
    fehlerZeigen(r.daten.felder || {});
    meldung("Bitte die markierten Werte prüfen.", "fehler");
  } else if (r.status === 409) {
    meldung((r.daten.gruende || ["Gerät ist nicht bereit"]).join(" · "), "fehler");
  } else {
    meldung(r.daten?.fehler || "Senden fehlgeschlagen", "fehler");
  }
}

async function presetSpeichern(alsNeu = false) {
  const f = z.form;
  const werte = { ...formWerte(), farbe: f.farbe || FARBEN[0] };
  const neu = alsNeu || f.id === "neu";
  const r = neu ? await api("POST", "/presets", werte) : await api("PUT", `/presets/${encodeURIComponent(f.id)}`, werte);
  if (r.ok) {
    await presetsLaden();
    meldung(neu ? `Preset „${r.daten.name}“ angelegt.` : "Gespeichert.");
    if (!alsNeu) {
      z.form = null;
      location.hash = "#/presets";
    }
    return;
  }
  if (r.status === 422) {
    fehlerZeigen(r.daten.felder || {});
    meldung("Bitte die markierten Werte prüfen.", "fehler");
  } else {
    meldung(r.daten?.fehler || "Speichern fehlgeschlagen", "fehler");
  }
}

async function presetLoeschen() {
  const f = z.form;
  if (!(await fragen("Preset löschen?", `„${f.name}“ wird gelöscht.`, "Löschen"))) return;
  const r = await api("DELETE", `/presets/${encodeURIComponent(f.id)}`);
  if (r.ok) {
    await presetsLaden();
    z.form = null;
    meldung("Preset gelöscht.");
    location.hash = "#/presets";
  } else {
    meldung(r.daten?.fehler || "Löschen fehlgeschlagen", "fehler");
  }
}

async function steuern(aktion) {
  const g = geraet();
  if (!g) return;
  if (aktion === "abbrechen") {
    const frage = g.ziehenBegonnen
      ? ["Ziehen jetzt beenden?", "Der Tee zieht nicht weiter und kann gleich am Gerät serviert werden.", "Ziehen beenden"]
      : ["Vorgang abbrechen?", "Der Tee wird abgebrochen. Danach muss die Kanne am Gerät geleert werden.", "Abbrechen"];
    if (!(await fragen(...frage))) return;
  }
  document.querySelectorAll(".ot-aktionen button").forEach((b) => { b.disabled = true; });
  const r = await api("POST", `/geraete/${encodeURIComponent(g.serie)}/${aktion}`);
  document.querySelectorAll(".ot-aktionen button").forEach((b) => { b.disabled = false; });
  if (!r.ok) meldung((r.daten?.gruende || [r.daten?.fehler || "Nicht möglich"]).join(" · "), "fehler");
}

document.addEventListener("click", (ev) => {
  const schema = ev.target.closest("[data-farbschema-wahl]");
  if (schema) {
    window.farbschema?.waehlen(schema.dataset.farbschemaWahl);
    document.querySelectorAll("[data-farbschema-wahl]").forEach((b) =>
      b.setAttribute("aria-pressed", String(window.farbschema?.wahl() === b.dataset.farbschemaWahl)));
    return;
  }
  const loeschen = ev.target.closest("[data-verlauf-loeschen]");
  if (loeschen) return void eintragLoeschen(loeschen.dataset.verlaufLoeschen);
  const plan = ev.target.closest("[data-plan-loeschen], [data-plan-jetzt], [data-plan-tag]");
  if (plan?.dataset.planLoeschen) return void planLoeschen(plan.dataset.planLoeschen);
  if (plan?.dataset.planJetzt) return planJetzt(plan.dataset.planJetzt);
  if (plan?.dataset.planTag && z.planZeit) {
    z.planZeit.datum = plan.dataset.planTag;
    return planAnzeigeAktualisieren();
  }
  const ziel = ev.target.closest("[data-aktion], [data-zeile], [data-stufe], [data-farbe], [data-ziel], [data-nochmal]");
  if (!ziel) return;
  if (ev.target.closest("[data-stopp]")) return;
  if (ziel.dataset.nochmal) return void nochmal(ziel.dataset.nochmal);
  if (ziel.dataset.zeile) {
    z.offen = z.offen === ziel.dataset.zeile ? null : ziel.dataset.zeile;
    setzen($("[data-formular]"), formularHtml());
  } else if (ziel.dataset.stufe) {
    const feld = ziel.dataset.stufe;
    wertSetzen(feld, z.form[feld] + Number(ziel.dataset.um));
  } else if (ziel.dataset.farbe) {
    farbeSetzen(ziel.dataset.farbe);
  } else if (ziel.dataset.ziel) {
    location.hash = ziel.dataset.ziel;
  } else {
    const a = ziel.dataset.aktion;
    if (a === "starten") starten();
    else if (a === "als-preset") presetSpeichern(true);
    else if (a === "preset-speichern") presetSpeichern();
    else if (a === "preset-loeschen") presetLoeschen();
    else if (HINWEISE[a]) meldung(HINWEISE[a]);
    else if (a === "neu-laden") location.reload();
    else if (a === "app-presets-alle") appPresetsSetzen([]);
    else if (a === "app-presets-keine") appPresetsSetzen(z.alleAppPresets.map((p) => p.id));
    else if (a === "verlauf-mehr") verlaufLaden(true);
    else if (a === "planen") planenOeffnen();
    else if (a === "einplanen" || a === "plan-speichern") planSpeichern();
    else if (a === "plan-loeschen") planLoeschen(z.form?.id);
    else steuern(a);
  }
});

document.addEventListener("keydown", (ev) => {
  const zeile = ev.target.closest?.("[data-ziel], [data-nochmal]");
  if (zeile && (ev.key === "Enter" || ev.key === " ")) {
    ev.preventDefault();
    zeile.click();
  }
});

document.addEventListener("change", async (ev) => {
  const el = ev.target;
  if (el.dataset.schalter && z.form) {
    z.form[el.dataset.schalter] = el.checked;
    if (z.planZeit && $("[data-plan-warnungen]")) planAnzeigeAktualisieren();   // Hinweis zum Abwassertank
  }
  if (el.dataset.appPreset) {
    const aus = new Set(z.einstellungen.appPresetsAus);
    if (el.checked) aus.delete(el.dataset.appPreset); else aus.add(el.dataset.appPreset);
    el.closest(".ot-zeile")?.classList.toggle("ot-aus", !el.checked);
    el.disabled = true;
    await appPresetsSetzen([...aus]);
  }
});

document.addEventListener("input", (ev) => {
  if (ev.target.dataset.regler) wertSetzen(ev.target.dataset.regler, Number(ev.target.value));
  if ("farbwahl" in ev.target.dataset && z.form) farbeSetzen(ev.target.value);
  if (z.planZeit && ("planDatum" in ev.target.dataset || "planUhrzeit" in ev.target.dataset)) {
    z.planZeit["planDatum" in ev.target.dataset ? "datum" : "uhrzeit"] = ev.target.value;
    planAnzeigeAktualisieren();
  }
  if (ev.target.dataset.feld === "name") {
    z.form.name = ev.target.value;
    fehlerZeigen({});
  }
});

// --- Daten ----------------------------------------------------------------------------------------------------------

function geraetSetzen(g) {
  const alt = z.geraete.get(g.serie);
  if (!alt || JSON.stringify(alt.bruehstatus) !== JSON.stringify(g.bruehstatus)) z.empfangen.set(g.serie, Date.now());
  z.geraete.set(g.serie, g);
}

async function wartungLaden() {
  const r = await api("GET", "/wartung");
  if (r.ok) z.wartung = r.daten;
}

async function presetsLaden() {
  const r = await api("GET", "/presets");
  if (r.ok) z.presets = r.daten;
}

function liveStarten() {
  const es = new EventSource("/api/ereignisse");
  const aufnehmen = (ev) => {
    const d = JSON.parse(ev.data);
    geraetSetzen(d.geraet);
    if (d.art === "verfallen") meldung("Das Gerät hat sich nicht rechtzeitig gemeldet, der Befehl ist verfallen.", "fehler");
    if (d.art === "wartung") wartungLaden().then(neuZeichnen);
    if (d.art === "vorgang") {
      if (route().seite === "verlauf") verlaufLaden(); else z.verlauf.geladen = false;
      // Ein Aufguss ist fertig: Ergebnis gestarteter Pläne (fertig, abgebrochen) neu holen
      if (z.geplant.some((p) => p.status === "gestartet")) geplantLaden().then(geplantAktualisieren);
    }
    zeichnen();
  };
  for (const art of ["stand", "verbindung", "geraetestatus", "bruehstatus", "vorgang", "warteschlange", "verfallen", "auftrag", "wartung"]) {
    es.addEventListener(art, aufnehmen);
  }
  es.addEventListener("geplant", (ev) => {
    z.geplant = JSON.parse(ev.data).geplant;
    geplantAktualisieren();
  });
  es.onopen = () => {
    z.sse = true;
    geplantLaden().then(geplantAktualisieren);
    versionPruefen().then(zeichnen);    // nach einem Server-Neustart: neue Version?
    if (z.verlauf.fehler) { z.verlauf.fehler = null; z.verlauf.geladen = false; }
    zeichnen();
  };
  es.onerror = () => { z.sse = false; zeichnen(); };
}

async function start() {
  const [grenzen, geraete, einstellungen] = await Promise.all([api("GET", "/grenzen"), api("GET", "/geraete"),
    api("GET", "/einstellungen"), presetsLaden(), wartungLaden(), geplantLaden(), versionPruefen()]);
  if (grenzen.ok) z.grenzen = grenzen.daten;
  if (einstellungen.ok) z.einstellungen = einstellungen.daten;
  if (geraete.ok) geraete.daten.forEach(geraetSetzen);
  z.laden = false;
  window.addEventListener("hashchange", zeichnen);
  neuZeichnen();
  liveStarten();
  setInterval(ticken, 1000);
  // PWA: nur in sicherem Kontext (HTTPS oder localhost) möglich, über http im LAN läuft die App ohne
  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").catch(() => { /* ohne Service Worker geht es auch */ });
  }
}

start();
