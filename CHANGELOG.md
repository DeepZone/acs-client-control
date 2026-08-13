# Changelog

Alle wesentlichen Änderungen an ACS Client Control werden in dieser Datei dokumentiert.

Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/). Die Versionsnummern folgen der [semantischen Versionierung](https://semver.org/lang/de/), soweit dies für den aktuellen Entwicklungsstand des Projekts möglich ist.

## [Unreleased]

## [1.36.1] – 2026-08-14

### Hinzugefügt

- DSL-Leitungsplausibilität: bewertet die vom DSLAM geschätzte Leitungslänge gemeinsam mit Downstream-Dämpfung, SNR-Marge und verfügbarer Synchronisationskapazität

### Hinweise

- Die Leitungslänge ist ausdrücklich als DSLAM-Schätzwert gekennzeichnet; die Bewertung liefert einen Service-Hinweis und ersetzt keine physikalische Leitungsprüfung

## [1.36.0] – 2026-08-13

### Hinzugefügt

- Gegenstelleninformationen auf der Anschlussseite: DSLAM-Hersteller, -Version, -Kennung und Linecarddaten, Cable-CMTS sowie OLT-/ONU-/SFP-Daten bei Fiber
- lesbare Dekodierung der von AVM hexkodiert gelieferten DSLAM-Kenndaten
- vollständige `WANDSLInterfaceConfig.Stats.Total`-Auswertung mit kumulativen Leitungs-, Fehler- und Resynchronisationszählern
- steuerbare DSL-Störsicherheit für Störabstand, INP, RFI-Erkennung und Upstream-Störschutz; jede Änderung erfordert eine ausdrückliche Bestätigung wegen der folgenden DSL-Neusynchronisation

## [1.35.8] – 2026-08-12

### Geändert

- FRITZ!Box-Hintergrundmotiv sichtbar vergrößert, bei unveränderter dezenter Transparenz und Position rechts unten

## [1.35.7] – 2026-08-12

### Hinzugefügt

- feststehendes, dezentes FRITZ!Box-Motiv in der rechten unteren Ecke als transparenter Hintergrund der Oberfläche

## [1.35.6] – 2026-08-11

### Hinzugefügt

- QLN-Karte mit Erläuterung zum Leitungsgrundrauschen und eigener Spektralgrafik, sobald AVM die Werte liefert
- transparenter Hinweis mit den erwarteten TR-069-Parametern, wenn eine FRITZ!Box QLN noch nicht übermittelt

## [1.35.5] – 2026-08-11

### Behoben

- DSL-HLOG-, QLN- und SNR-Spektren verwenden die AVM-Abtastung von 16 Trägern je Listenwert; die Grafik belegt damit die korrekte vollständige Trägerachse statt nur den linken Bereich

## [1.35.4] – 2026-08-11

### Geändert

- DSL-Spektren entsprechen nun der FRITZ!-artigen USP-Control-Darstellung: gefüllte Downstream-/Upstream-Flächen, Träger- und Frequenzachse sowie einheitliche Legende
- AVM-Skalierung der TR-069-Testparameter wird berücksichtigt: SNR und QLN in 0,5-dB-Schritten, HLOG in 0,1-dB-Schritten

## [1.35.3] – 2026-08-11

### Hinzugefügt

- TR-069-Spektraldiagramme für DSL: HLOG (Leitungsdämpfung), QLN (Grundrauschen) und SNR je Träger, jeweils für Downstream und Upstream
- DOCSIS-Frequenzdiagramme für Downstream-MSE und Upstream-Sendepegel auf Basis der tatsächlich von der FRITZ!Box gelieferten Kanäle

### Geändert

- OFDM/OFDMA wird nicht als angenommene Messquelle behandelt: Es erscheint ausschließlich, wenn ein Gerät konkrete entsprechende Parameter liefert
- nicht verfügbare Spektral- oder Kanalwerte bleiben ausgeblendet

## [1.35.2] – 2026-08-11

### Behoben

- USP-Controller-Formular merkt sich das Formularelement vor dem asynchronen Speichern; dadurch tritt nach erfolgreicher Übermittlung kein JavaScript-Fehler mehr beim Zugriff auf `elements` auf

## [1.35.1] – 2026-08-01

### Hinzugefügt

- administrativ konfigurierbare Vorlage für einen USP-Standardcontroller mit Endpoint-ID, Transport, Host, Port, MQTT-Topics, Zugangsdaten, Client-ID-Vorlage und Zugriffsrechten
- Ein-Klick-Einrichtung des gespeicherten USP-Standardcontrollers auf geeigneten FRITZ!Box-Geräten
- Platzhalter `[[SERIAL]]` und `[[DEVICE_ID]]` für gerätespezifische MQTT-Client-IDs

### Behoben

- GenieACS-`addObject`-Aufträge verwenden den AVM-Objektpfad ohne abschließenden Punkt, damit neue USP-Controller auch auf bislang unkonfigurierten Geräten angelegt werden können
- das Kennwort der USP-Vorlage wird verschlüsselt gespeichert, nicht an den Browser zurückgegeben und bei leerer Eingabe beibehalten

## [1.35.0] – 2026-08-01

### Hinzugefügt

- grafische Pegelanzeigen im einheitlichen FRITZ!-Design für Cable, DSL, Mobilfunk und Fiber
- farbige Qualitätsbereiche, Istwert-Markierung, Sollbereich und technische Einheit für jeden verfügbaren Messwert
- Cable-Auswertung für durchschnittliches MSE/MER, Upstream-Sendepegel und Pegelspreizung
- DSL-Auswertung für Störabstand und Leitungsdämpfung in beide Richtungen
- Mobilfunk-Auswertung für RSRP, RSRQ und RSSI
- Fiber-Auswertung für optischen Empfangs- und Sendepegel

### Geändert

- Qualitätsgrafiken werden nur angezeigt, wenn das Gerät den jeweiligen Messwert tatsächlich liefert

## [1.34.0] – 2026-08-01

### Hinzugefügt

- vollständige, modellkonforme Verwaltung von AVM-USP-/TR-369-Controllern unter „ACS- & USP-Verwaltung“
- Controller über MQTT oder WebSocket anzeigen, anlegen, bearbeiten, aktivieren, deaktivieren und löschen
- Unterstützung für Endpoint-ID, Host, Port, Benutzername, Kennwortwechsel, Pfad, Provisioning-Code, MQTT-Topics, MQTT-Client-ID und Client-Zertifikat
- granulare USP-Zugriffsrechte für WLAN, weitere Controller, Mesh, Internet, System und VoIP
- Anzeige der durch den Benutzer in der FRITZ!Box erteilten ACS-Freigabe sowie schreibgeschützter FRITZ!OS-Systemcontroller
- Inform-Abgleich für USP-Freigabe, Controllerinstanzen, Transportkonfiguration und Zugriffsrechte

### Sicherheit

- USP-Änderungen sind serverseitig ausschließlich Administratoren gestattet
- TLS ist für alle konfigurierten Controller verpflichtend aktiviert
- Kennwörter werden nie ausgelesen und nur bei ausdrücklicher Neueingabe übertragen
- Anlegen, Ändern und Löschen erfordern jeweils eine Sicherheitsbestätigung

## [1.33.0] – 2026-08-01

### Hinzugefügt

- eigener Bereich „Mobilfunktelefonie“ auf der Telefonieseite für native SIM-basierte Sprachdienste, klar getrennt von SIP-Konten
- Anzeige von Voice-/Datenregistrierung, Mobilfunkrufnummer (sofern vom CPE geliefert), Voice-PDN, Voice-APN, Voice-Benutzername, Provider und Funktechnik
- modellabhängige Konfiguration von Voice-PDN, Voice-APN und Zugangsdaten sowie von Mobilfunk-MSN und Anzeigename bei unterstützten USB-Mobilfunksticks
- Inform-Abgleich für integrierte LTE/5G-Modems, AVM-LTE-Objekte, USB-Mobilfunksticks und Telekom-spezifische SIM-/MSISDN-Werte

### Sicherheit

- Voice-Kennwörter werden nicht ausgelesen und nur bei ausdrücklicher Neueingabe an das Gerät übertragen
- die vom Provider vorgegebene Mobilfunkrufnummer bleibt bei integrierten Modems schreibgeschützt

## [1.32.2] – 2026-08-01

### Behoben

- Die Health-Bewertung berücksichtigt nur noch Qualitätswerte des aktiven Zugangsmediums. Veraltete Fiber-, Cable- oder Mobilfunkwerte können einen DSL-Anschluss nicht mehr fälschlich als kritisch markieren.
- ausschließlich unbekannte medienspezifische Werte werden als `Unbekannt` statt als `Gut` dargestellt.

## [1.32.1] – 2026-08-01

### Behoben

- Der Inform-Abgleich verwendet für virtuelle Health-Werte ausschließlich gültige, vollständig benannte GenieACS-Parameterpfade. Dadurch entstehen keine `Invalid parameter path`-Faults mehr.

## [1.32.0] – 2026-08-01

### Hinzugefügt

- neue GenieACS-Provision `acs_control_inform_sync` zum gezielten Nachladen fehlender oder veralteter AVM-Parameter während einer vom Gerät eröffneten Inform-Sitzung
- passendes AVM-Preset mit gestaffelten Aktualisierungsintervallen für Geräte-, WAN-, DNS-, Traffic-, LAN- und WLAN-Werte

### Geändert

- Änderungen bleiben auch bei nicht erreichbarem Connection-Request-Endpunkt als GenieACS-Auftrag erhalten und werden beim nächsten Inform verarbeitet
- umfangreiche Parameterbereiche werden abhängig von ihrer Änderungsfrequenz nur alle 5 Minuten, 15 Minuten, stündlich oder täglich nachgeladen

## [1.31.1] – 2026-07-31

### Geändert

- alle Tortendiagramme der allgemeinen Übersicht sind nun vertikal einheitlich ausgerichtet
- alle vier Infoboxen verwenden dasselbe anklickbare Design; „Geräte gesamt“ öffnet die vollständige Geräteliste
- die README zeigt die aktuelle Übersichtsseite mit durchgängiger Navigation und neutraler Bildbeschreibung

## [1.31.0] – 2026-07-31

### Geändert

- das bisherige Tortendiagramm „Aufträge & Fehler“ in der allgemeinen Übersicht wurde durch eine Health-Verteilung ersetzt
- das Health-Diagramm zeigt die Gerätezustände Gut, Warnung, Kritisch, Offline und Unbekannt anhand derselben Bewertung wie die Geräteliste

## [1.30.3] – 2026-07-31

### Behoben

- die Rückmeldung „Bridges-Tab wird aktiviert/deaktiviert“ entspricht nun dem sichtbaren Zustand des Tabs

## [1.30.2] – 2026-07-31

### Behoben

- PPPoE-Benutzername und -Kennwort werden nun in einem eigenen GenieACS-Auftrag übertragen
- die Umschaltung auf PPPoE wird erst nach erfolgreichem Abschluss des Zugangsdaten-Auftrags angelegt
- bei Gerätefehler oder Zeitüberschreitung findet keine Umschaltung statt

## [1.30.1] – 2026-07-31

### Sicherheit

- beim Wechsel auf PPPoE sind Benutzername und Kennwort zwingend erforderlich
- PPPoE-Zugangsdaten werden gemeinsam mit der Zugangsart in einem GenieACS-Auftrag übertragen und nicht protokolliert
- die Umschaltung wird abgelehnt, wenn kein beschreibbares PPP-Profil vorhanden ist

## [1.30.0] – 2026-07-31

### Hinzugefügt

- Anzeige der WAN-Zugangsart als DHCP (RBE), statische IP (RBE) oder PPPoE
- sichere Änderung zwischen RBE und PPPoE auf Geräten, die den AVM-Parameter schreibbar bereitstellen
- serverseitige Prüfung des Parameterpfads, der Schreibbarkeit und vorhandener PPPoE-Benutzerdaten
- Sicherheitsabfrage mit Alt- und Neuwert sowie Warnung vor Verbindungs- und ACS-Verlust

## [1.29.0] – 2026-07-31

### Hinzugefügt

- Dashboard-Diagramme für Zugangsmedien, offene Aufträge und aktive Fehler
- Unterstützung und eigene Darstellung für Ethernet-WAN als Zugangsmedium
- Anzeige und Verwaltung vorhandener GenieACS-Geräte-Tags
- Selbstbedienungsprofil für angemeldete Benutzer im Rahmen ihrer Rolle
- DNS-Konfiguration pro Gerät
- Verwaltung von GenieACS-Provision-Skripten und Presets
- getrennte Darstellung von Online- und Offline-WLAN-Clients
- integrierte Serviceprüfungen in den jeweils passenden Gerätebereichen
- FRITZ!Box-Ereignisse in der Geräteübersicht

### Geändert

- Gesamttraffic und Gerätetraffic verwenden eine echte Zeitachse mit aussagekräftiger Skalierung
- DSL-Leitungs- und Messwerte wurden in einer gemeinsamen Qualitätsbox zusammengeführt
- Mobilfunk- und Funkmesswerte wurden zusammengeführt und von Dubletten bereinigt
- Fiber-Qualität und optische Schnittstellenwerte wurden zusammengeführt
- WAN-Adressierung nutzt den verfügbaren Platz neben den Qualitätswerten
- Gerätediagnosen wurden auf die fachlich passenden Menüpunkte verteilt
- Geräte-Tags befinden sich kompakt unter den Geräte-Kennzahlen
- Dashboard, Screenshot und README wurden umfassend überarbeitet
- README wurde auf GenieACS GUI, TR-069/CWMP und CPE-Verwaltung ausgerichtet

### Behoben

- Aktualisierung der Anschlussqualität endet nicht mehr fehlerhaft
- leere SIP-Konfigurationen können korrekt angelegt werden
- technische Provider-Metadaten werden nicht mehr als Rufnummernbezeichnung dargestellt
- unnötige Markierungen und unruhige Punkte in Traffic-Diagrammen wurden entfernt

## [1.24.0] – 2026-07-29

### Hinzugefügt

- Fernzugriffsaktivierung beim Anlegen eines Servicebenutzers
- direkter Fernzugriffslink über WAN-Adresse und konfigurierten HTTPS-Port
- DNS over TLS in der zentralen DNS-Verwaltung

### Geändert

- Versionsanzeige auf 1.24.0 aktualisiert

## [1.23.0] – 2026-07-28

### Hinzugefügt

- erste öffentliche Version von ACS Client Control
- deutschsprachige GenieACS-Weboberfläche für TR-069-/CWMP-Geräte
- Geräteübersicht, Gerätesuche und Kundennummern
- medienbezogene Ansichten für Cable, DSL, Mobile und Fiber
- WLAN-, LAN-, Telefonie-, Sicherheits- und Diagnosefunktionen
- Aufgaben-, Fehler- und Traffic-Auswertung
- EspoCRM-, UDPST-/TR-471- und Branding-Konfiguration
- rollenbasierte Benutzerverwaltung

### Sicherheit

- Lizenzierung unter der NoiSens No-Derivatives Software License 1.0
- datenschutzsichere Projektdokumentation ohne produktive Kunden- oder Gerätedaten

[Unreleased]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.34.0...main
[1.34.0]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.33.0...main
[1.33.0]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.32.2...v1.33.0
[1.32.2]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.32.1...v1.32.2
[1.32.1]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.32.0...v1.32.1
[1.32.0]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.31.1...v1.32.0
[1.31.1]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.30.3...v1.31.1
[1.31.0]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.30.3...486f2a9
[1.30.3]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.30.2...v1.30.3
[1.30.2]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.30.1...main
[1.30.1]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.30.0...main
[1.30.0]: https://gitlab.noisens.de/nsens/acs-client-control/-/compare/v1.29.0...main
[1.29.0]: https://gitlab.noisens.de/nsens/acs-client-control/-/releases/v1.29.0
[1.24.0]: https://gitlab.noisens.de/nsens/acs-client-control/-/commit/5abeeed
[1.23.0]: https://gitlab.noisens.de/nsens/acs-client-control/-/commit/7cc5317
