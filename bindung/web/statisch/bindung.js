// Bindung: das bisschen Skript, das HTMX nicht kann.
// Auf dem Telefon ist immer genau eine Spalte offen (stil.css, data-ansicht).
(function () {
  "use strict";

  // Der Basispfad hinter dem oeffentlichen Host (leer am eigenen Rechner): die Seite sagt ihn.
  var B = (document.querySelector('meta[name="gefuehl-base"]') || {}).content || "";

  function zeigen(spalte) {
    var app = document.getElementById("app");
    if (app) { app.dataset.ansicht = spalte; }
    window.scrollTo(0, 0);
    // In der installierten Telefon-App scrollt .gf-huelle statt des Dokuments (gefuehl 0.9.1).
    var huelle = document.querySelector(".gf-huelle");
    if (huelle) { huelle.scrollTop = 0; }
  }

  // Der Zurueck-Pfeil im Kopf einer Spalte.
  document.addEventListener("click", function (ereignis) {
    var knopf = ereignis.target.closest("[data-zeige]");
    if (knopf) { zeigen(knopf.dataset.zeige); }
  });

  // Die Auswahl der Ansicht am Telefon: sie klickt die (dort unsichtbare) Pille, so bewirkt sie
  // genau dasselbe wie diese. Der Fokus geht weg, damit die Tastatur der Combobox zugeht.
  document.addEventListener("change", function (ereignis) {
    if (!ereignis.target.matches("[data-ansichtwahl]")) { return; }
    var wahl = ereignis.target.value;
    var pille = Array.from(document.querySelectorAll("#seitenleiste a.eintrag"))
      .find(function (a) { return a.getAttribute("href") === wahl; });
    if (document.activeElement) { document.activeElement.blur(); }
    if (pille) { pille.click(); }
  });

  // „Beenden“ gibt es nur in der Mac-App (die Seitenleiste zeigt den Knopf nur dort): der Server
  // hoert auf, und die Seite sagt, dass es vorbei ist, statt eine tote Liste stehen zu lassen.
  document.addEventListener("click", function (ereignis) {
    if (!ereignis.target.closest("[data-beenden]")) { return; }
    fetch(B + "/api/beenden", { method: "POST" }).catch(function () { /* der Server ist schon weg */ })
      .then(function () {
        var haupt = document.createElement("main");
        haupt.className = "anmeldung";
        var titel = document.createElement("h1");
        titel.className = "anmeldung-titel";
        titel.textContent = "Bindung ist beendet.";
        var text = document.createElement("p");
        text.className = "anmeldung-text";
        text.textContent = "Du kannst diesen Tab schließen. Zum Starten öffnest du Bindung wieder.";
        haupt.append(titel, text);
        document.body.className = "seite-anmeldung";
        document.body.replaceChildren(haupt);
      });
  });

  // Das Blatt „Touchpoint eintragen“ liegt ueber der Seite: Abbrechen, Escape und ein Klick
  // daneben schliessen es, ohne den Server zu fragen (nichts wurde gespeichert).
  // Solange das Blatt offen ist, ist nur das Blatt bedienbar: alle Geschwister entlang des Weges
  // vom Blatt bis body werden inert. Was schon inert war, lassen wir; was wir setzen, markieren
  // wir, damit blattFreigeben genau das wieder zurücknimmt.
  function blattSperren(blatt) {
    var el = blatt;
    while (el && el.parentElement && el !== document.body) {
      var geschwister = el.parentElement.children;
      for (var i = 0; i < geschwister.length; i++) {
        var g = geschwister[i];
        if (g === el || g.hasAttribute("inert")) { continue; }
        g.setAttribute("inert", "");
        g.setAttribute("data-inert-durch-blatt", "");
      }
      el = el.parentElement;
    }
  }
  function blattFreigeben() {
    document.querySelectorAll("[data-inert-durch-blatt]").forEach(function (g) {
      g.removeAttribute("inert");
      g.removeAttribute("data-inert-durch-blatt");
    });
  }
  function blattSchliessen() {
    var blatt = document.querySelector("[data-blatt]");
    if (blatt) {
      blatt.remove();
    }
    blattFreigeben();
  }
  document.addEventListener("click", function (ereignis) {
    if (ereignis.target.closest("[data-schliessen]") || ereignis.target.matches("[data-blatt]")) {
      blattSchliessen();
    }
  });
  document.addEventListener("keydown", function (ereignis) {
    if (ereignis.key === "Escape") { blattSchliessen(); }
  });

  // Das Suchfeld der Auswahl „In der App“ sitzt in einem Formular; Enter soll dort nicht
  // speichern, sondern nur die Suche in Ruhe lassen.
  document.addEventListener("keydown", function (ereignis) {
    if (ereignis.key === "Enter" && ereignis.target.matches("[data-ohne-enter]")) {
      ereignis.preventDefault();
    }
  });

  // „Kopieren“ neben einer Adresse (Einstellungen): der Wert des Feldes in die Zwischenablage.
  // `navigator.clipboard` gibt es nur auf sicheren Seiten (https, localhost); sonst bleibt das
  // alte `execCommand`, und im schlimmsten Fall ist der Text markiert und man kopiert selbst.
  function kopiert(knopf) {
    var vorher = knopf.dataset.text || knopf.textContent;
    knopf.dataset.text = vorher;
    knopf.textContent = "Kopiert";
    window.setTimeout(function () { knopf.textContent = vorher; }, 2000);
  }
  document.addEventListener("click", function (ereignis) {
    var knopf = ereignis.target.closest("[data-kopieren]");
    if (!knopf) { return; }
    var feld = document.getElementById(knopf.dataset.kopieren);
    if (!feld) { return; }
    feld.focus();
    feld.select();
    function ersatz() {
      try { if (document.execCommand("copy")) { kopiert(knopf); } } catch (fehler) { /* markiert bleibt es */ }
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(feld.value).then(function () { kopiert(knopf); }, ersatz);
    } else {
      ersatz();
    }
  });

  // Der Server sagt mit HX-Trigger {"spalte": ...}, wohin die Antwort fuehrt.
  // Die Kopfzeile der Shell zieht mit: ist eine Person oder ein Formular offen, steht oben links
  // der Pfeil zurueck statt des Knopfs zum Launchpad (wie beim Laden der Seite vom Server).
  var START = null;
  function kopfAnpassen(spalte) {
    var kopf = document.querySelector(".gf-kopf");
    if (!kopf) { return; }
    var links = kopf.querySelector(".gf-start-oben, .gf-zurueck");
    if (!START && links && links.classList.contains("gf-start-oben")) { START = links.cloneNode(true); }
    if (spalte === "person" && links && links.classList.contains("gf-start-oben")) {
      var zurueck = document.createElement("a");
      zurueck.className = "gf-rund gf-zurueck";
      zurueck.setAttribute("href", B + "/");
      zurueck.setAttribute("aria-label", START.getAttribute("data-zurueck") || "Zurück");
      zurueck.innerHTML = '<svg class="gf-symbol" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><use href="#i-zurueck"/></svg>';
      links.replaceWith(zurueck);
    } else if (spalte !== "person" && links && links.classList.contains("gf-zurueck") && START) {
      links.replaceWith(START.cloneNode(true));
    }
  }
  document.addEventListener("spalte", function (ereignis) {
    zeigen(ereignis.detail.value);
    kopfAnpassen(ereignis.detail.value);
  });

  // ------------------------------------------------------ Offene Person, Tasten
  // Ist eine Person zu sehen, meint „Touchpoint“ diese Person: der Knopf ihrer Seite oeffnet
  // gleich das Blatt, ohne „Mit wem?“.
  function offenePersonKnopf() {
    var app = document.getElementById("app");
    if (!app) { return null; }
    if (app.dataset.ansicht !== "person" && !window.matchMedia("(min-width: 840px)").matches) { return null; }
    return document.querySelector("#personenseite article[data-person] .kontakt-aktion button");
  }
  document.addEventListener("click", function (ereignis) {
    if (ereignis.metaKey || ereignis.ctrlKey || ereignis.shiftKey) { return; }
    if (!ereignis.target.closest('a[href="' + B + '/?touchpoint=1"]')) { return; }
    var knopf = offenePersonKnopf();
    if (knopf) { ereignis.preventDefault(); knopf.click(); }
  });

  // Am Computer: „/“ sucht, „n“ legt eine Person an, „t“ traegt einen Touchpoint ein.
  document.addEventListener("keydown", function (ereignis) {
    if (ereignis.metaKey || ereignis.ctrlKey || ereignis.altKey || ereignis.repeat) { return; }
    if (!document.getElementById("app") || document.querySelector("[data-blatt]")) { return; }
    if (ereignis.target.closest("input, textarea, select, [contenteditable]")) { return; }
    var ziel = null;
    if (ereignis.key === "/") {
      ziel = document.getElementById("suche");
      if (ziel && ziel.offsetParent) { ereignis.preventDefault(); ziel.focus(); }
      return;
    }
    if (ereignis.key === "n") { ziel = document.querySelector(".liste-anlegen button"); }
    if (ereignis.key === "t") { ziel = offenePersonKnopf() || document.querySelector('.gf-nav-link[href="' + B + '/?touchpoint=1"]'); }
    if (ziel && ziel.offsetParent) { ereignis.preventDefault(); ziel.click(); }
  });

  // Nach jedem Tausch: der Titel des Tabs nennt, was offen ist, und ein gerade gespeicherter
  // Touchpoint ist zu sehen.
  document.addEventListener("htmx:afterSettle", function (ereignis) {
    // Nach dem Tausch gilt die Sperre neu: ist kein Blatt mehr da, wird alles freigegeben.
    blattFreigeben();
    var blatt = document.querySelector("[data-blatt]");
    if (blatt) { blattSperren(blatt); }
    var titel = document.querySelector("#personenseite .person-name") || document.getElementById("listentitel");
    if (titel) { document.title = titel.textContent.trim() + " · Bindung"; }
    if (ereignis.target.id === "personenseite") {
      var neu = ereignis.target.querySelector(".verlauf-neu");
      if (neu) { neu.scrollIntoView({ block: "nearest" }); }
    }
  });
}());
