# Car Radar — Schritt 7: Produkt-Verpackung (Entscheidungsvorlage, 2026-12-29)

Stand: Favoriten sind seit 2026-12-28 live (Stern nur in der Detailansicht,
Segmented-Tabs „XX Releases | ★ Favourites", localStorage `cwr-favourites`,
EN/DE) und am 2026-12-29 live verifiziert (EN/dunkel + DE/hell, Persistenz
nach Reload, Leerzustand; Filter-Zeile bei 390 px und 360 px ohne
Abschneidung gerendert geprüft). Update-/Delay-Badges und der News-Tab
(„letzte 7 Tage") sind ebenfalls live. Dieses Dokument legt die drei
offenen Richtungsentscheidungen vor, statt sie allein zu treffen:
Benachrichtigungen, Marken-Folgen, Store-Weg. Dazu die Legal-Checkliste.

## 1. Benachrichtigungen — was geht, was es kostet

Auslöser, die sich lohnen (in dieser Reihenfolge): Änderung an einem
Favoriten (Update/Delay-Badge, `updatedAt`/`updateKind` liegen schon in
den Daten), neue Ankündigung einer gefolgten Marke (falls Marken-Folgen
kommen), Release-Termin eines Favoriten rückt in die nächsten 7 Tage.

| Variante | Wie | Laufende Kosten | Einschränkung |
|---|---|---|---|
| A. In-App (Status quo+) | News-Tab + Badges; optional „Seit deinem letzten Besuch"-Markierung per localStorage-Zeitstempel | 0 € | Nur sichtbar, wenn die App geöffnet wird |
| B. Lokale Erinnerung beim Öffnen | Service Worker zeigt beim App-Start eine System-Benachrichtigung, wenn sich Favoriten seit dem letzten Besuch geändert haben (Notification API, Opt-in in den Settings) | 0 €, kein Server | Kein Push bei geschlossener App; iOS nur für installierte PWA (ab iOS 16.4), Android/Chrome ok |
| C. Echter Web Push (PWA) | VAPID-Schlüssel + Push-Abonnements müssen serverseitig gespeichert und nach jedem Crawl versendet werden | Server nötig (kleinste Stufe oft 0–5 €/Monat, aber Betrieb + Datenschutz für Abo-Endpunkte); GitHub Pages allein kann das nicht | iOS nur installierte PWA; Abo-Verwaltung, Missbrauchs-/Spam-Schutz |
| D. Täglicher Digest ohne App-Push | GitHub Actions öffnet nach dem Crawl ein Issue / sendet Mail an Timo (nur für Timo, nicht für Nutzer) | 0 € (Actions im öffentlichen Repo frei) | Nur für Timo persönlich, kein Nutzer-Feature; Workflow-Datei muss Timo einspielen (`.github/` nicht schreibbar) |
| E. Native Push (Capacitor) | FCM (Android) + APNs (iOS) über Capacitor-Plugin, Versand weiterhin braucht einen Server oder einen Push-Dienst | Store-Kosten (siehe §3) + Server/Dienst wie C | Erst mit Store-Apps sinnvoll |

Empfehlung: A ist live. B ist die kleinste sinnvolle Ausbaustufe ohne
Server und ohne laufende Kosten und nutzt die vorhandenen
Update-/Delay-Daten; sie braucht nur ein Opt-in in den Settings (dort
steht heute der Platzhalter „Release notifications"). C/E erst, wenn es
echte Nutzer gibt, die Push bei geschlossener App erwarten — dann ist
der Server die eigentliche Entscheidung, nicht die Technik. D nur, wenn
Timo selbst täglich per Mail/Issue über Favoriten-Änderungen informiert
werden will (der 8-Uhr-Crawl-Check meldet heute nur Probleme).

Wichtig für alle Varianten: Favoriten liegen nur auf dem Gerät
(localStorage). Für C/E müssten Favoriten/Marken pro Gerät an den Server
gemeldet werden — das ist eine Datenschutz-Entscheidung (siehe §4).

## 2. Marken-Folgen („alles Neue von Marke X")

Noch nicht gebaut, Entscheidung offen. Umsetzung wäre klein: gefolgte
Marken in localStorage, Folgen-Knopf z. B. in der Detailansicht neben dem
Favoriten-Stern (nicht auf Listenkarten, UI_V2-Ruhe), eigener Abschnitt
oder Filter im News-Tab („Neu von gefolgten Marken"), Anknüpfung an
Variante B oben. Offene Frage dazu: Sollen Favoriten, die ins Archiv
wandern (Release-Monat vorbei), im Favourites-Tab sichtbar bleiben?
Heute verschwinden sie dort (sie bleiben im Archiv auffindbar).

## 3. Android/iOS — Capacitor-Pfad vs. PWA

Die Web-App bleibt die einzige Codebasis; Capacitor verpackt sie als
native Hülle (Grundgerüst steht schon in der README, Abschnitt
„Android & iOS path"). Konkret nötig:

- Projektstruktur: `capacitor.config.ts` + `android/` + `ios/` im Repo,
  Web-Dateien als `webDir`; `data/releases.json` weiterhin von der
  GitHub-Pages-URL laden (Daten-Updates ohne App-Release), gebündelte
  Kopie als Offline-Fallback. App-ID festlegen (z. B.
  `com.monkeycar.carradar` — nach Store-Einreichung nicht mehr änderbar).
- Accounts/Kosten: Google Play Developer 25 $ einmalig; Apple Developer
  Program 99 $/Jahr (laufend!). Dazu Store-Listings (Screenshots,
  Beschreibung EN/DE, Datenschutz-Angaben), Altersfreigabe, Review.
- Builds: Android geht ohne Mac (Android Studio oder CI). iOS braucht
  einen Mac mit Xcode oder einen Cloud-Build-Dienst (laufende Kosten
  bzw. begrenzte Free-Tiers) — ohne Mac ist iOS der eigentliche Blocker.
- Nutzen gegenüber PWA: Store-Auffindbarkeit, natives Push (Variante E),
  kein „Zum Home-Bildschirm hinzufügen"-Umweg auf iOS. Die PWA kann
  heute schon: Installation, Offline-Shell (Service Worker), Favoriten,
  Benachrichtigung beim Öffnen (Variante B).

Empfehlung: PWA bleibt, bis Push bei geschlossener App oder
Store-Präsenz ein echtes Ziel ist. Wenn Store, dann Android zuerst
(25 $ einmalig, kein Mac nötig), iOS erst mit Mac/Cloud-Build und
bewusst akzeptierten 99 $/Jahr.

## 4. Legal-Checkliste (kein Rechtsrat, offene Punkte)

Ist-Zustand (2026-12-29): Kein Impressum, keine Datenschutzerklärung in
der App; README enthält „Legal notes". 84 von 131 Einträgen haben ein
Foto, alle mit `imageSource` + `imageCreditUrl`, in der Detailansicht als
„Foto: <Quelle>" verlinkt (offizielle Pressefotos bzw. Wikimedia
Commons, dort CC BY-SA/CC0 mit Link auf die Dateiseite).

- [ ] Impressum (Web): Anbieter, Kontakt — für eine öffentlich
      erreichbare Seite in DE in der Regel nötig, sobald sie nicht rein
      privat ist. Entscheidung: Name/Adresse öffentlich oder
      Impressum-Dienst.
- [ ] Datenschutzerklärung (Web): GitHub Pages (Server-Logs durch
      GitHub), localStorage (Favoriten/Sprache/Theme/Währung — rein
      lokal, keine Übertragung), keine Tracker/Cookies. Für Stores
      zusätzlich Pflicht-URL + Data-Safety-/Privacy-Labels.
- [ ] Bildrechte Pressefotos: Nutzungsbedingungen der jeweiligen
      OEM-Presseportale prüfen (editorielle Nutzung meist erlaubt,
      aber nicht garantiert); Takedown-Prozess festhalten (Kontakt im
      Impressum), Credit-Anzeige ist schon umgesetzt.
- [ ] Wikimedia-CC-Fotos: CC BY-SA verlangt Namensnennung + Lizenzlink
      (über `imageCreditUrl` auf die Dateiseite gegeben) und
      Weitergabe unter gleicher Lizenz für Bearbeitungen — prüfen, ob
      die Detailansicht die Lizenz ausdrücklich nennen soll statt nur
      der Quelle. Aktuell 16 Einträge mit Wikimedia-Quelle.
- [ ] Marken/Logos: nominative Nutzung zur Identifikation (README),
      keine Endorsement-Darstellung; Logo-Quellen Simple Icons (CC0)
      und Wikimedia dokumentiert.
- [ ] Quellen-Attribution: jeder Eintrag verlinkt seine Quelle;
      Crawler respektiert robots.txt, speichert nur kurze Fakten,
      keine Artikel-Volltexte (README). Übersetzungen der
      Beschreibungen sind eigene Kurztexte.
- [ ] Store-spezifisch: Datenschutz-URL, Support-Kontakt,
      Inhaltsrechte-Erklärung (Apple/Google fragen nach Rechten an
      Bildern/Logos), ggf. USt-/Händlerstatus bei Monetarisierung.
- [ ] Lizenz der eigenen App/des Codes festlegen (Repo ist öffentlich,
      aktuell ohne LICENSE-Datei = „alle Rechte vorbehalten").

## Offene Entscheidungen für Timo

1. Benachrichtigungen: A (Status quo), B (lokale Erinnerung beim
   Öffnen, 0 €), C/E (echter Push mit Server) oder D (Digest nur für
   Timo)?
2. Marken-Folgen bauen ja/nein? Und: archivierte Favoriten im
   Favourites-Tab behalten ja/nein?
3. Store-Weg: PWA weiter, Android zuerst (25 $ einmalig) oder gleich
   beide Stores (99 $/Jahr + Mac/Cloud-Build für iOS)?
4. Legal: Impressum/Datenschutz als nächste kleine Umsetzung ja/nein
   (braucht Timos Angaben fürs Impressum)?
