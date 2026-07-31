<div align="center">
  <img src="static/branding/acs-control-logo.png" alt="ACS Client Control" width="90">
  <h1>ACS Client Control</h1>
  <p><strong>Die übersichtliche Administrationsoberfläche für GenieACS und AVM FRITZ!Box-Geräte.</strong></p>
  <p>
    <img alt="Version 1.26.0" src="https://img.shields.io/badge/Version-1.26.0-087f8c">
    <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776ab?logo=python&logoColor=white">
    <img alt="Docker" src="https://img.shields.io/badge/Docker-Compose-2496ed?logo=docker&logoColor=white">
    <img alt="GenieACS" src="https://img.shields.io/badge/GenieACS-NBI-0d9488">
    <img alt="Oberfläche Deutsch" src="https://img.shields.io/badge/Oberfläche-Deutsch-d97706">
    <img alt="Lizenz: Nutzung erlaubt, Änderungen verboten" src="https://img.shields.io/badge/Lizenz-Nutzung_erlaubt%20%C2%B7%20keine_%C3%84nderungen-7c3aed">
  </p>
</div>

ACS Client Control bündelt Geräteverwaltung, Anschlussdiagnose, TR-069-Aktionen und betriebliche Auswertungen in einer modernen Weboberfläche. Das Projekt ergänzt GenieACS um eine auf den täglichen Support- und Netzbetrieb ausgerichtete Bedienoberfläche – mit besonderem Fokus auf AVM FRITZ!Box Cable, DSL, Mobile und Fiber.

> **Projektstatus:** Version 1.26.0 befindet sich in aktiver Entwicklung. Vor dem Einsatz in produktiven Netzen sollten Funktionen und Datenmodellpfade mit den eingesetzten CPE-Modellen getestet werden.

## Einblick

![Datenschutzsichere Demo der ACS-Control-Übersicht](docs/acs-control-overview-demo.svg)

*Die Abbildung ist eine eigens erstellte Demo mit fiktiven Zahlen und enthält keine Geräte-, Kunden- oder Betriebsdaten.*

## Funktionen

| Bereich | Möglichkeiten |
| --- | --- |
| **Übersicht** | GenieACS-Verbindungsstatus, Gerätezahlen nach Zugangstechnik, Aufmerksamkeit, aktive Fehler, offene Aufträge und Gesamttraffic |
| **Geräte** | Suche, Kundennummer, CRM-Kundenname, Health, Onlinezustand, WAN-Informationen, Uptime und Firmwarestand |
| **Anschlussqualität** | Qualitätsbewertung und Detailwerte für Cable, DSL, Mobile und Fiber; DOCSIS-Kanal- und OFDM-Auswertung |
| **WLAN & LAN** | WLAN-Instanzen, SSIDs, Clients, Kanäle, Verschlüsselung, Heimnetzgeräte, Ethernet-Ports, DHCP und IPv6 |
| **Telefonie** | Rufnummern, SIP-Konten, Registrierungsstatus, Endgerätezuordnung und Qualitätszähler |
| **Sicherheit** | Fernzugriff, Servicebenutzer, 2FA-Hinweise, UPnP, Portfreigaben, Exposed Host und DNS over TLS |
| **Diagnose** | Ping, kombinierte Schnellprüfung sowie LAN-, WLAN- und Telefoniediagnosen mit nachvollziehbarem Auftragsstatus |
| **Betrieb** | Aufgaben und Fehlermeldungen, Aktivitäten, Dateien, Parameteransicht, Rohdaten und Expertenmodus |
| **Integrationen** | Konfigurierbare GenieACS-NBI, EspoCRM-Kundenzuordnung, UDPST/TR-471 und individuelles Unternehmenslogo |

## Architektur

```mermaid
flowchart LR
    U["Administrator / Support"] -->|HTTPS| C["ACS Client Control"]
    C -->|GenieACS NBI| G["GenieACS"]
    G -->|TR-069 / CWMP| D["CPE / FRITZ!Box"]
    C -.->|optional, lesend| E["EspoCRM"]
    D -.->|optional, TR-471| T["UDPST-Server"]
    C --> S[("SQLite-Datenvolume")]
```

ACS Client Control spricht nicht direkt mit den Endgeräten. Geräteabfragen und Änderungen werden als GenieACS-Aufträge verarbeitet. Optionale Dienste lassen sich vollständig über die Admin-Konfiguration verwalten.

## Voraussetzungen

- Docker Engine mit Docker Compose
- ein erreichbarer GenieACS-NBI-Endpunkt
- ein gemeinsames Docker-Netzwerk oder anderweitige Erreichbarkeit zwischen ACS Client Control und GenieACS
- für den externen Betrieb: Reverse Proxy und gültiges TLS-Zertifikat

## Schnellstart

Repository klonen und Konfiguration vorbereiten:

```bash
git clone https://gitlab.noisens.de/nsens/acs-client-control.git
cd acs-client-control
cp .env.example .env
```

Einen sicheren Session-Schlüssel erzeugen:

```bash
openssl rand -hex 32
```

Anschließend mindestens `ADMIN_PASSWORD` und `SESSION_SECRET` in `.env` setzen und den Container starten:

```bash
docker compose up -d --build
```

Die Anwendung ist standardmäßig ausschließlich unter `127.0.0.1:8088` erreichbar. Diese sichere Voreinstellung eignet sich für die Veröffentlichung über einen lokalen Reverse Proxy.

## Umgebungsvariablen

| Variable | Standard | Beschreibung |
| --- | --- | --- |
| `ACS_NBI_URL` | `http://genieacs:7557` | URL der GenieACS-NBI |
| `ADMIN_USER` | `admin` | initialer Administratorname |
| `ADMIN_PASSWORD` | – | erforderliches initiales Administratorkennwort |
| `SESSION_SECRET` | – | erforderlicher zufälliger Schlüssel für Sitzungen und verschlüsselte Einstellungen |
| `BIND_ADDRESS` | `127.0.0.1` | lokale Bind-Adresse des veröffentlichten Ports |
| `PORT` | `8088` | Host-Port der Weboberfläche |
| `ENABLE_TRAFFIC_SAMPLER` | `true` | aktiviert die regelmäßige Traffic-Erfassung |
| `GENIEACS_NETWORK` | `genieacs-docker_genieacs_network` | Name des externen GenieACS-Docker-Netzwerks |

## Benutzer und Rollen

- **Administrator:** vollständige Verwaltung einschließlich Benutzer, Integrationen und Branding
- **Operator:** Geräte bedienen, Aufgaben bearbeiten und zulässige TR-069-Aktionen ausführen
- **Viewer:** ausschließlich lesender Zugriff auf Übersichten und Gerätedaten

Benutzer, Rollen, Audit-Ereignisse, Traffic-Messwerte und verschlüsselte Integrationseinstellungen werden im persistenten Volume `user_data` gespeichert.

## Sicherheit

ACS Client Control kann Konfigurationsänderungen auf verwalteten Endgeräten auslösen und gehört deshalb in ein geschütztes Managementnetz.

- Veröffentlichung nach außen nur über HTTPS und einen abgesicherten Reverse Proxy
- starke, individuelle Kennwörter und möglichst restriktive Rollen verwenden
- Zugriff auf GenieACS-NBI und CRM auf die notwendigen Systeme begrenzen
- `.env`, Datenbanken, Volumes und Sicherungen niemals einchecken
- regelmäßige Sicherung des persistenten Datenvolumes vorsehen
- CPE-Schreiboperationen zunächst mit Testgeräten validieren

Die Anwendung nutzt HTTP-only-Sitzungscookies, CSRF-Schutz, gehashte Kennwörter und verschlüsselte Speicherung für Integrationstoken. API-Schlüssel werden nicht an den Browser zurückgegeben.

## Hinweise zum AVM-Datenmodell

Die sichtbaren Funktionen hängen von den Parametern ab, die das jeweilige FRITZ!OS über TR-069 bereitstellt. Nicht gelieferte Werte werden nicht erfunden und sollten in der Oberfläche ausgeblendet oder als unbekannt gekennzeichnet werden. Schreiboperationen können je nach Modell, FRITZ!OS-Version und Providerprofil eingeschränkt sein.

## Mitwirken

Fehlerberichte und nachvollziehbare Verbesserungsvorschläge sind willkommen. Bitte niemals produktive Gerätedumps, Seriennummern, Kundennummern, Zugangsdaten, öffentliche IP-Adressen oder vollständige Ereignisprotokolle in Issues veröffentlichen. Für Beispiele ausschließlich anonymisierte Daten verwenden.

## Lizenz und Copyright

Copyright © 2026 NoiSens Services.

Die Software darf kostenlos privat und kommerziell genutzt sowie ausschließlich in unveränderter Form weitergegeben werden. Änderungen, Bearbeitungen und abgeleitete Werke sind nicht gestattet. Laufzeitkonfigurationen über die vorgesehenen Einstellungen und Umgebungsvariablen bleiben selbstverständlich erlaubt.

Es handelt sich damit um **Source-available Software, nicht um Open Source**. Maßgeblich ist die vollständige [NoiSens No-Derivatives Software License 1.0](LICENSE.md).
