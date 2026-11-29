// Service Worker von openTemial: Die App-Hülle (HTML, CSS, JS, Icons) liegt im Cache, damit die App auch ohne Server
// startet. Die API (/api/…) und die Live-Updates gehen nie über den Cache: Gerätestatus muss frisch sein.
// Browser nutzen Service Worker nur über HTTPS (oder localhost).

const CACHE = "opentemial-3";
const HUELLE = [
  "/", "/static/css/app.css", "/static/css/opentemial.css", "/static/js/app.js", "/static/js/farbschema.js",
  "/static/icon.svg", "/static/vendor/bootstrap-5.3.8/bootstrap.min.css",
  "/static/vendor/bootstrap-5.3.8/bootstrap.bundle.min.js", "/static/vendor/lucide-1.53.0/sprite.svg",
];

self.addEventListener("install", (ev) => {
  // cache: "reload" holt die Hülle am HTTP-Cache des Browsers vorbei, sonst landen alte Stände im neuen Cache
  ev.waitUntil(caches.open(CACHE).then((c) => c.addAll(HUELLE.map((u) => new Request(u, { cache: "reload" }))))
    .then(() => self.skipWaiting()));
});

self.addEventListener("activate", (ev) => {
  ev.waitUntil(caches.keys()
    .then((namen) => Promise.all(namen.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
    .then(() => self.clients.claim()));
});

async function netzZuerst(anfrage, schluessel) {
  // Seite und eigene Dateien: frisch vom Server (cache: "no-cache" fragt auch am HTTP-Cache des Browsers vorbei
  // nach), ohne Verbindung aus dem Cache. So ist ein Update nach einmal Neuladen da, nicht erst beim übernächsten Start.
  // Eine Umleitung (z. B. zum Login eines Proxys) geht unverändert an den Browser.
  const cache = await caches.open(CACHE);
  try {
    const antwort = await fetch(anfrage, { cache: "no-cache" });
    if (antwort.ok) {
      await cache.put(schluessel, antwort.clone());
      return antwort;
    }
    return (anfrage.mode !== "navigate" && await cache.match(schluessel)) || antwort;
  } catch {
    return (await cache.match(schluessel)) || Response.error();
  }
}

async function cacheZuerst(anfrage) {
  // Gepinnte Fremddateien (Pfad mit Version) ändern sich nie
  const treffer = await caches.match(anfrage);
  if (treffer) return treffer;
  const antwort = await fetch(anfrage);
  if (antwort.ok) (await caches.open(CACHE)).put(anfrage, antwort.clone());
  return antwort;
}

self.addEventListener("fetch", (ev) => {
  const anfrage = ev.request;
  const url = new URL(anfrage.url);
  if (anfrage.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  // Das Lucide-Sprite wächst mit jedem neuen Icon unter demselben Pfad, es zählt deshalb als eigene Datei
  const fremd = url.pathname.startsWith("/static/vendor/") && !url.pathname.endsWith("/sprite.svg");
  if (anfrage.mode === "navigate") ev.respondWith(netzZuerst(anfrage, "/"));
  else if (fremd) ev.respondWith(cacheZuerst(anfrage));
  else if (url.pathname.startsWith("/static/")) ev.respondWith(netzZuerst(anfrage, anfrage));
});
