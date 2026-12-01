// Bindung: der Service Worker. Er zeigt die Tagesmeldung, wenn der Server sie per Push
// schickt, oeffnet beim Klick darauf die App -- und zeigt `offline.html`, wenn der Server
// nicht antwortet. Mehr nicht: kein Offline-Betrieb, keine Person und keine Seite in einem
// Cache (PLAN.md, Abschnitt 7 und 13); die App braucht ihren Server.
"use strict";

var HUELLE = "bindung-huelle-v1";   // nur die Seite "nicht erreichbar"
var OFFLINE = "/statisch/offline.html";

self.addEventListener("install", function (ereignis) {
  ereignis.waitUntil(caches.open(HUELLE).then(function (c) { return c.add(OFFLINE); }));
  self.skipWaiting();
});

self.addEventListener("activate", function (ereignis) {
  ereignis.waitUntil(caches.keys().then(function (namen) {
    return Promise.all(namen.filter(function (n) { return n !== HUELLE; })
      .map(function (n) { return caches.delete(n); }));
  }).then(function () { return self.clients.claim(); }));
});

// Nur Seitenaufrufe: geht der Server nicht, die Seite "nicht erreichbar". Alles andere
// (HTMX, Formulare, Push-Anmeldung) laeuft am Worker vorbei wie ohne ihn.
self.addEventListener("fetch", function (ereignis) {
  if (ereignis.request.mode !== "navigate") { return; }
  ereignis.respondWith(fetch(ereignis.request).catch(function () { return caches.match(OFFLINE); }));
});

self.addEventListener("push", function (ereignis) {
  var daten = {};
  try { daten = ereignis.data ? ereignis.data.json() : {}; } catch (fehler) { /* kein JSON */ }
  var optionen = {
    body: daten.text || "",
    data: { url: daten.url || "/" },
    // Gleiche Kennung: eine neue Tagesmeldung ersetzt die alte, statt sich zu stapeln.
    tag: daten.tag || "tagesmeldung",
    renotify: true
  };
  // Das Symbol nennt der Server (`/statisch/symbol-192.png`); fehlt es, zeigt der Browser seines.
  if (daten.icon) { optionen.icon = daten.icon; }
  ereignis.waitUntil(self.registration.showNotification(daten.titel || "Bindung", optionen));
});

self.addEventListener("notificationclick", function (ereignis) {
  ereignis.notification.close();
  var ziel = new URL((ereignis.notification.data && ereignis.notification.data.url) || "/",
                     self.location.origin).href;
  ereignis.waitUntil((async function () {
    var fenster = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (var i = 0; i < fenster.length; i += 1) {
      try {
        await fenster[i].focus();
        if ("navigate" in fenster[i]) { await fenster[i].navigate(ziel); }
        return;
      } catch (fehler) { /* dieses Fenster geht nicht, das naechste oder ein neues */ }
    }
    await self.clients.openWindow(ziel);
  }()));
});
