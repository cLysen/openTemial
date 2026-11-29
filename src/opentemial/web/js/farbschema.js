// Bootstrap-Farbschema - im <head> geladen, damit nichts aufblitzt. Standard folgt der Systemeinstellung; der
// Umschalter in der Fußzeile ([data-farbschema-knopf]) wechselt Auto -> Hell -> Dunkel und merkt sich die Wahl
// im Browser (localStorage, je Gerät).
(function () {
  const SCHLUESSEL = "farbschema";
  const FOLGE = { auto: "hell", hell: "dunkel", dunkel: "auto" };
  const TEXT = { auto: "Auto", hell: "Hell", dunkel: "Dunkel" };
  const ICON = { auto: "sun-moon", hell: "sun", dunkel: "moon" };  // Lucide, stehen in web/lucide.txt
  const dunkel = window.matchMedia("(prefers-color-scheme: dark)");

  const gewaehlt = () => {
    try {
      const wert = localStorage.getItem(SCHLUESSEL);
      return wert in FOLGE ? wert : "auto";
    } catch (e) {
      return "auto";
    }
  };
  const beschriften = () => {
    document.querySelectorAll("[data-farbschema-knopf]").forEach((knopf) => {
      const wahl = gewaehlt();
      knopf.querySelector("[data-farbschema-text]").textContent = TEXT[wahl];
      // Icon auf ein anderes Symbol im selben Sprite umbiegen
      const use = knopf.querySelector("use");
      use.setAttribute("href", use.getAttribute("href").replace(/#.*$/, "#" + ICON[wahl]));
      knopf.title = "Farbschema: " + TEXT[wahl] + " (wechseln)";
    });
  };
  const setzen = () => {
    const wahl = gewaehlt();
    const aktiv = wahl === "auto" ? (dunkel.matches ? "dark" : "light") : wahl === "dunkel" ? "dark" : "light";
    document.documentElement.setAttribute("data-bs-theme", aktiv);
    beschriften();
  };

  setzen();
  dunkel.addEventListener("change", setzen);
  // Für die Einstellungsseite (js/app.js): Wahl lesen und direkt setzen
  window.farbschema = {
    wahl: gewaehlt,
    waehlen(wert) {
      if (!(wert in FOLGE)) return;
      try { localStorage.setItem(SCHLUESSEL, wert); } catch (e) { return; }
      setzen();
    },
  };
  document.addEventListener("DOMContentLoaded", beschriften);
  document.addEventListener("click", (ev) => {
    if (!ev.target.closest || !ev.target.closest("[data-farbschema-knopf]")) return;
    try {
      localStorage.setItem(SCHLUESSEL, FOLGE[gewaehlt()]);
    } catch (e) {
      return;  // ohne Speicher (privates Fenster) bleibt es bei der Systemeinstellung
    }
    setzen();
  });
})();
