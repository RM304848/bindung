// Bindung: der Push-Teil des Service Workers. Er zeigt die Tagesmeldung, wenn der Server sie
// per Push schickt, und oeffnet beim Klick darauf die App. Den Rest (die Seite "nicht
// erreichbar", der Cache fuer das Stylesheet) bringt die Vorlage von gefuehl; routen/push.py
// haengt beide zu einer Datei zusammen, die unter /sw.js ausgeliefert wird. Keine Person und
// keine Seite in einem Cache (PLAN.md, Abschnitt 7 und 13); die App braucht ihren Server.
"use strict";

self.addEventListener("push", function (ereignis) {
  var daten = {};
  try { daten = ereignis.data ? ereignis.data.json() : {}; } catch (fehler) { /* kein JSON */ }
  var optionen = {
    body: daten.text || "",
    data: { url: daten.url || self.registration.scope },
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
  // Ohne Adresse: die Startseite der App, unter dem Basispfad (der Umfang des Workers).
  var ziel = new URL((ereignis.notification.data && ereignis.notification.data.url)
                     || self.registration.scope, self.location.origin).href;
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
