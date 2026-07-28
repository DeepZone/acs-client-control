# ACS Client Control

ACS Client Control is a web-based administration interface for GenieACS. It combines device search, health and access-technology views, TR-069 actions, task and fault handling, traffic histories, diagnostics, user management, and optional EspoCRM integration in one responsive interface.

The interface is currently provided in German and has extensive support for AVM FRITZ!Box data models (Cable, DSL, Mobile and Fiber).

## Features

- GenieACS connection status, device overview, tasks, faults, files and activity log
- Device pages with categorized connection, traffic, WLAN, LAN, telephony and security data
- Cable, DSL, mobile and fiber quality evaluation
- Role-based users: administrator, operator and viewer
- TR-069 parameter refreshes, writes, object operations and device actions
- Configurable GenieACS NBI, EspoCRM and OB-UDPST integration
- Persistent traffic sampling and selectable chart periods
- Docker deployment with a persistent SQLite data volume

## Requirements

- Docker with Docker Compose
- A reachable GenieACS NBI endpoint
- An existing Docker network shared with GenieACS, or an adjusted `GENIEACS_NETWORK`

## Quick start

```bash
cp .env.example .env
```

Set a strong administrator password and generate a random session secret, for example:

```bash
openssl rand -hex 32
```

Then start the application:

```bash
docker compose up -d --build
```

By default the service listens only on `127.0.0.1:8088`. Use a reverse proxy with TLS for external access. Change `BIND_ADDRESS` only when direct network access is intended.

## Configuration

The initial GenieACS endpoint and administrator credentials come from `.env`. After login, administrators can configure the GenieACS NBI URL, EspoCRM integration, UDPST server and company branding in the web interface.

Runtime settings, encrypted integration credentials, users, audit events and traffic samples are stored in the `user_data` volume. Never commit `.env` or the data volume.

## Security

ACS Client Control can modify managed customer-premises equipment. Keep it on a trusted management network, restrict reverse-proxy access, use TLS, and assign the least-privileged application role required. The application uses HTTP-only session cookies, CSRF protection, password hashing and encrypted storage for integration credentials.

## Version

Current application version: **1.23**

## Copyright

Copyright © 2026 NoiSens Services. No license has been granted yet; a public repository alone does not waive copyright.
