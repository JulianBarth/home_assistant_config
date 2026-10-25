# Ortsnetz-Auslastung: vorbereitete Integration

Stand: 25.10.2026. **Installiert; Messübertragung und Beobachtung aktiviert.**
Die Batterie-Steuerung bleibt deaktiviert. Die Inbetriebnahme umfasst Backup,
Konfigurationsprüfung, Neustart, private Sensorzuordnung und Live-Readback.
Die Vorbereitung und diese Beobachtungs-Inbetriebnahme schreiben keine
Netzstützungs-Befehle in die Batterie-Register.

## Festgelegter Umfang

- Alle geeigneten, von der geprüften Upload-Integration unterstützten Felder:
  Phasenspannungen, Frequenz, Netzleistung, Ströme, Leistungsfaktor,
  Scheinleistung, vollständige Fünfminutenstatistiken, PV-Leistung/Prognose,
  SOC und nutzbare Batteriekapazität.
- Tatsächlicher HA-Standort ausschließlich in der privaten Upload-Konfiguration.
  Der externe Betreiber erhält diese Koordinaten ungerundet; die öffentliche
  Karte rastert sie. Dieser Datenumfang wurde vom Nutzer ausgewählt.
- Netzstatus und Empfehlung anzeigen. Eine Empfehlung allein startet nichts.
- Smartphone-Benachrichtigungen verlinken auf den lokalen Kostendialog.
- Jede Netzstützung benötigt eine frische, einmalige Freigabe; kein Dauer-Opt-in.
- Installation, Neustart, Upload-Freischaltung und Commit wurden vom Nutzer
  freigegeben. Ein Push wurde nicht beauftragt. Batterie-Steuerung bleibt
  bis zu einem kontrollierten Hardwaretest gesperrt.

## Dateien und Trennung privater Daten

| Ort | Inhalt | Öffentlich geeignet |
| --- | --- | --- |
| `custom_components/ortsnetz_support/` | Lokaler Messadapter, Kostenschätzung, Sitzungslogik | Ja, generischer Code |
| `www/ortsnetz-support-card.js` | Lokaler Dialog und Übersicht | Ja |
| `ui-lovelace.yaml` | Ortsnetz-Unteransicht und Link im Overview | Ja |
| `ortsnetz_private.example.yaml` | Vorlage ohne persönliche Werte | Ja |
| `ortsnetz_private.yaml` | Verifizierte lokale Einstellungen, Vergütung, Speicher-/Leistungsdaten | Nein, explizit ignoriert, Modus 0600 |
| `ortsnetz-upload-private.json` | Vorbereitete Feldzuordnung einschließlich Standort | Nein, explizit ignoriert, Modus 0600 |
| HA `.storage/` | Spätere Integrationseinrichtung und Zählerstände | Nein, ignoriert |
| `ortsnetz_support-YYYY-MM.jsonl` | Private Beobachtungs-/Sitzungsdaten | Nein, ignoriert |
| `diagnostics/2026-10-25/ortsnetz-private/` | Live-Baseline, API-Antworten und Prüfnachweise | Nein, ignoriert |
| `previews/ortsnetz.html` | Bedienbare Vorschau mit synthetischen Beispieldaten | Ja |

Persönliche Koordinaten, Gerätekennungen und echte Anlagenwerte stehen nicht in
den neu vorbereiteten öffentlichen Quellen oder dieser Dokumentation. Das ist
keine erneute Komplettprüfung der schon zuvor vorhandenen Git-Historie.

## Ermittlung und Leistungsgrenzen

Live-Konfiguration und lokale Ausgangsdateien waren beim ersten Readback für
`configuration.yaml`, `templates.yaml`, `modbus.yaml`, `automations.yaml`,
`scripts.yaml` und `ui-lovelace.yaml` identisch. Vor Deployment erneut vergleichen.

Ermittelt wurden HA/HACS, der Netzübergabezähler über die lokale Solar API,
Batteriekapazität/SOC, konfigurierte PV-Leistung, Solcast-Anlagenkonfiguration,
Energie-Dashboard-Vergütung sowie Fronius-SunSpec-Modelle 1, 120 und 124.
Konkrete Werte und die kleine Abweichung zwischen konfigurierter PV-Leistung und
Solcast stehen ausschließlich in den privaten Unterlagen.

Die AC-Nennleistung des konkreten Geräts, seine maximale DC-Batterieleistung
und der SunSpec-WChaMax-Bezugswert sind verschiedene Größen. Die Modellgrenze
begrenzt das Angebot; der tatsächlich gelesene WChaMax-Bezugswert skaliert die
Prozentbefehle. Der bisherige konfigurierbare HA-Leistungshelfer wird dafür nicht
als Geräte-Nennleistung übernommen. Bestehende Optimierungshelfer werden durch
diese Vorbereitung nicht auf neue Werte gesetzt.

## Architektur

Der lokale Adapter fragt den Smart Meter alle zehn Sekunden über die Solar API
und den Speicher etwa jede Minute ab. Dies erzeugt kein zusätzliches dauerhaftes
Modbus-Polling. Genau ein aktivierter Zähler am Netzübergabepunkt muss vorliegen.
API-Status und Zeitstempel werden geprüft. Bei fehlenden Daten oder Inselbetrieb
bleiben Upload-Spannungssensoren nicht verfügbar; fehlende Werte werden nicht Null.

Die stabile HACS-Integration übernimmt den HTTPS-Upload alle fünf Minuten.
Geprüfter Quellstand: `fd17d720e21dc291a1444f67f4f8eb77b447b49b`.
Die Feldzuordnung ist privat vorbereitet; sie wird erst nach Freigabe über den
normalen Einrichtungsdialog angewendet. Keine direkte Änderung an HA-Config-Entries.

Fünfminutenstatistiken benötigen ein vollständiges, lückenfreies Fenster. Mittel-
werte werden zeitgewichtet berechnet; Anlaufzeiten und Lücken werden nicht als
vollständige Statistik ausgegeben. Fronius-Ströme und Leistungsfaktor werden als
Beträge übertragen, da deren Vorzeichen die Flussrichtung kennzeichnet und die
Upload-API dort positive Werte verlangt. Die Netzleistung bleibt vorzeichenrichtig.
Die Hauptanlagenprognose wird mit der Hauptanlagenleistung verknüpft; die AC-
Leistungsangabe des Balkonkraftwerks wird nicht als dessen installierte DC-kWp addiert.

## Dialog und begrenzte Netzstützung

Das Standardangebot beschreibt bis zu 1 kW Batterieleistung für 15 Minuten.
Die Dienstschnittstelle begrenzt Angebote auf 250–2.000 W und 5–30 Minuten.
SOC, Platz im Speicher, Eigenverbrauch und Geräteleistung können das Angebot
weiter reduzieren oder sperren. Angebote gelten 60 Sekunden.

- Laden: begrenzte Aufnahme; maximal 95 % SOC.
- Entladen: Freigabe für Eigenverbrauch bei begrenzter Leistung, keine
  erzwungene Einspeisung. Ohne geeigneten Eigenverbrauch gibt es kein Angebot.
- Reserve: mindestens bestehende Reserve plus Sicherheitsabstand bzw.
  der höhere aktuelle Optimierungsbedarf.
- Netzfreigabe, frischer Roh-SOC und API-SOC müssen zueinander passen.
- Manuelles Laden und Fahrzeugladen haben Vorrang. Fehlende Daten, geänderte
  Empfehlung, Preis außerhalb des Angebots, Zeit-/Kostenlimit oder nicht
  nachweisbare physische Wirkung beenden eine laufende Sitzung.
- Zustimmung und Sitzungsabsicht werden vor einer Hardwareaktion gespeichert.
  Ein Neustart stellt nur den Aufräumauftrag wieder her, keine aktive Freigabe.

Hardwareaktionen laufen über die vorhandene serielle Batteriekoordination.
Normale verzögerte Lade-/Halte-/Watchdog-Skripte sind während einer Sitzung
blockiert. Die bisherigen Schutzpfade bleiben vorrangig. Nach Ende wird die
normale Regelung neu ausgewertet; alte Preis-/Ladeentscheidungen werden nicht
blind wiederhergestellt.

**`control_enabled: false` bleibt gesetzt.** Das vorbereitet implementierte
Steuern ist offline geprüft, aber mit HA Core geladen, aber noch nicht an der Hardware erprobt. Vor Einschalten benötigt es einen kontrollierten Leistungstest und den
Nachweis des Rückwegs, insbesondere bei HA-Ausfall. Ein Hardware-Rückfalltimer
wird nicht ohne Bestätigung seiner tatsächlichen Fronius-Wirkung behauptet.

## Kostenauswertung: was die Zahlen bedeuten

Der Tibber-Tarif selbst ändert sich durch Teilnahme nicht. Untersucht wird die
Stromrechnung bzw. der wirtschaftliche Effekt einer anderen Speichernutzung.

1. **Rechnungsdifferenz im Angebotszeitraum:** Bezugskosten und entgangene
   Einspeisevergütung gegenüber unveränderter momentaner Batterieleistung,
   unter Berücksichtigung der abgedeckten Viertelstundenpreise.
2. **Modell-Mehrkosten inklusive Speicherwert:** Zusätzlich Wirkungsgrade,
   angesetzter Verschleiß und Wert der verbleibenden bzw. später nachzuladenden
   Energie. Der Zwölfstunden-Vergleichspreis ist eine Annahme, kein Nachweis
   des späteren realen Lade-/Verbrauchszeitpunkts.
3. **Budgetansatz:** Konservativer Modellansatz ohne Abzug zukünftiger Vorteile;
   Freigabe und laufender Abbruch prüfen diesen Ansatz. Keine garantierte
   Euro-Obergrenze bei veränderlichen Lasten, Preisen oder verzögerter Hardware.
4. **Gemessene Netzenergie und berechneter Netzsaldo:** Der gesamte
   Hausanschluss, einschließlich des normalen Haushalts. Das sind keine
   kausal gemessenen Mehrkosten der Netzstützung.

Über längere Zeit bleiben Gesamtzähler, Messabdeckung und letzte Sitzungen in
privater HA-Storage gespeichert. Numerische Energie-/Kostensensoren ermöglichen
HA-Langzeitstatistiken. Monatliche private JSONL-Dateien bewahren Empfehlungen,
Tarife, Leistung, Modellparameter und Freigaben für spätere Auswertungen.

Die Momentaufnahmen-Hochrechnung ist ausdrücklich kein durchgängiger virtueller
Speicherverlauf. Sie darf nicht als belegte jährliche Ersparnis dargestellt werden.
Lücken, Neustarts und unklar zuordenbare Tarifwechselintervalle werden ausgewiesen.
Die tatsächliche kontrafaktische Rechnung ohne Eingriff ist nicht beobachtbar.

## Prüfung und noch offene Inbetriebnahme

Lokal geprüft: Python-Syntax; YAML/Jinja; vorhandene Batterie-, Netz-, Preis- und
Dashboard-Regressionen; neue Modell-, Statistik-, Freigabe-, Neustart-, Timeout-
und Rückwegfälle; JS-Dialogbedienung; Desktop und 390-Pixel-Mobilansicht.
Ergebnis nach den angeforderten Zusatzprüfungen: 198 Python-Tests und
10 JavaScript-Tests bestanden.
Die Live-Prüfung ergänzt Fälle für unveränderte 0-W-Templatewerte und den
SunSpec-Wert `65535` eines unbenutzten PV-Eingangs: Ein einzelner solcher Eingang
ist zulässig, zwei nicht auswertbare Eingänge oder veraltete/fehlende Rohwerte
bleiben ungültig. Zeitstempel der physischen Rohwerte entscheiden über Frische.
HA-Laufzeitschnittstellen sind in den neuen Python-Tests gedoppelt. Zusätzlich
wurde die tatsächliche HA-Konfiguration mit `ha core check` geprüft und die
Integration live geladen. Die Tests sind kein physischer Batterie-Hardwaretest.

Inbetriebnahmefolge (Backup, Installation und Einrichtung bereits erfolgt):

1. Frische Live-Hashes abgleichen, vollständiges Backup und Rollback vorbereiten.
2. Exakten HACS-Stand herunterladen; privaten Adapter samt privater Konfiguration,
   Ressourcen und gekoppelten YAML-Dateien bereitstellen.
3. HA-Konfiguration prüfen, neu starten und vorhandene Batterie-/Wallboxfunktion
   sowie neue Entitäten und Messfrische prüfen.
4. Upload mit vereinbartem Datenumfang/Standort einrichten. **Speichern des
   Einrichtungsdialogs löst bereits den ersten externen Upload aus.**
5. Ersten Upload und mindestens zwei weitere Intervalle prüfen; sämtliche
   optionalen Felder sowie Statistik-Anlauf und Fehlverhalten kontrollieren.
6. UI, Benachrichtigung und Kostendialog mit echten Daten abnehmen.
7. Steuerung erst nach kontrollierter Erprobung freischalten. Anschließend ist
   weiterhin jeder Beitrag einzeln im Dialog zu bestätigen.

Rückweg: Upload-Integration deaktivieren; laufende Netzstützung beenden und
Registerfreigabe prüfen; bei Bedarf die gesicherten Dateien/Ressourcen
wiederherstellen und HA neu starten. Bereits extern gespeicherte Messdaten
werden durch Deaktivierung nicht automatisch gelöscht.

## Quellen

- [Upstream-Integration](https://github.com/thomaslehmann1234/ha_ortsnetz_auslastung)
- [Erfassungsprojekt und API](https://github.com/thomaslehmann1234/datenerfassung-ortsnetz-auslastung)
- [Fronius technische Produktdaten](https://www.fronius.com/en/help-center/solar-energy/products/solar-inverters/gen24/symo-gen24-plus/fronius-symo-gen24-6-0-plus)
- [SunSpec Modell 120](https://github.com/sunspec/models/blob/master/json/model_120.json)
- [SunSpec Modell 124](https://github.com/sunspec/models/blob/master/json/model_124.json)
- [HA WebSocket-Dienstantworten](https://contributors.home-assistant.io/core/internals/websocket-api/)

## Zusätzlich abgedeckte Randfälle bei der Inbetriebnahme

- Gleichzeitige Freigaben, erneut verwendete und abgelaufene Tokens.
- Fehlgeschlagene Speicherung: kein ausführbarer Auftrag im Arbeitsspeicher.
- Erhöhte Reserve, geänderte Preise, aufgehobene Steuerungsfreigabe.
- Unterbrechung während einer Registeroperation: Aufräumen und Weitergabe
  der Unterbrechung; fehlgeschlagenes Aufräumen behält den Wiederholungsauftrag.
- Fehlende physische Wirkung, Budgetgrenze und zeitliche Endgrenze.
- Gerätefehler, veraltete oder fehlerhafte API-Antworten, mehrere Netzübergabezähler.
- Boolesche, nichtendliche und fehlende Messwerte; zukünftige Zeitstempel.
- Inselbetrieb, Statistik-Anlauf, Statistiklücken, widersprüchliche Preise,
  negative Preise, Rückspeiseerlöse und Zeitumstellung.
- Ausfall des Push-Dienstes unterbricht weder Erfassung noch Sicherheitsprüfung.
- Stabile abgeleitete 0-W-Sensoren: Frische wird an den physischen Rohquellen
  geprüft, nicht am Zeitpunkt der letzten Änderung eines Templatesensors.
- UI-Fehler bei Angebot und Freigabe sowie Maskierung fremder Meldungstexte.

Exakte Backup-/Rollback-Angaben, private Zuordnungen, Prüflogs und Screenshots
liegen im ignorierten Diagnoseverzeichnis. Keine privaten Anlagenwerte werden
für diese Dokumentation in das öffentliche Repository übernommen.
