# RustDesk Manager

RustDesk Manager is a self-hosted address book server and web panel for the
stock, unmodified RustDesk client. It runs next to the open-source RustDesk
Server (`hbbs` / `hbbr`) and does not replace it: IDs, rendezvous and relay
stay with `hbbs` and `hbbr`.

| Image | Tags | Platform | Source |
|---|---|---|---|
| `iinxn/rustdesk-manager` | `0.2.0`, `latest` | `linux/amd64` | [GitHub](https://github.com/iinxn/rustdesk-address-book-api) |

## Features

- **Address book API.** Personal and shared address books with devices, aliases, tags, notes and device passwords, synced with the RustDesk client.
- **Web panel.** Users, books, devices and tags in the browser at `/app/`, plus an admin event log.
- **Access control.** Shared books with read, read-write and full-control rights per user.
- **KX shim.** Lets clients logged in to the API connect through the open-source `hbbs`, which otherwise fails with `Failed to secure tcp: deadline has elapsed`.
- **Device inventory and presence.** Hostname, OS, CPU, RAM and client version reported by the client, online status, and devices seen by the shim.
- **RustDesk Manager agent** (optional). Clears the `hbbs` per-IP registration limit for many devices behind one address.

## Architecture

```text
                    TCP 21114 ──► RustDesk Manager (API + web panel) ──► SQLite
RustDesk client ─┬─ TCP 21116 ──► RustDesk Manager (KX shim) ──► hbbs:21116
                 ├─ UDP 21116 ──────────────────────────────────► hbbs
                 └─ TCP 21117 ──► hbbr (relay)
```

| Port | Protocol | Container | Purpose |
|---|---|---|---|
| 21114 | TCP | rustdesk-manager | API and web panel (HTTP) |
| 21116 | TCP | rustdesk-manager | KX shim, forwards to `hbbs` |
| 21116 | UDP | hbbs | Device registration, directly to `hbbs` |
| 21115 | TCP | hbbs | NAT type test |
| 21117 | TCP | hbbr | Relay |
| 21118, 21119 | TCP | hbbs, hbbr | Web client (optional) |

UDP 21116 must go to `hbbs`, not through the shim: `hbbs` limits registrations per source IP, and through the shim all devices would share one address.

## Requirements

- Docker Engine 20.10.10 or newer with the Compose plugin (`docker compose`).
- An `x86_64` (amd64) host. ARM is not published.
- The open-source RustDesk Server; the Quick Start runs it in the same Compose file.
- The ports from the table above free on the host and open in the firewall.

## Quick Start

### 1. Create the data folders

```bash
mkdir -p /opt/rustdesk && cd /opt/rustdesk
mkdir -p data/hbbs data/manager
sudo chown -R 1000:1000 data/manager
```

RustDesk Manager runs as UID/GID 1000, not root, so `data/manager` must belong to UID 1000. `data/hbbs` stays as it is: `hbbs` runs as root.

### 2. Create `docker-compose.yml`

```yaml
services:
  hbbs:
    container_name: hbbs
    image: rustdesk/rustdesk-server:1.1.16
    command: hbbs -k _
    volumes:
      - ./data/hbbs:/root
    ports:
      - "21115:21115/tcp"
      - "21116:21116/udp"
      - "21118:21118/tcp"
    depends_on:
      - hbbr
    restart: unless-stopped

  hbbr:
    container_name: hbbr
    image: rustdesk/rustdesk-server:1.1.16
    command: hbbr -k _
    volumes:
      - ./data/hbbs:/root
    ports:
      - "21117:21117/tcp"
      - "21119:21119/tcp"
    restart: unless-stopped

  rustdesk-manager:
    container_name: rustdesk-manager
    image: iinxn/rustdesk-manager:0.2.0
    ports:
      - "21114:21114/tcp"
      - "21116:21116/tcp"
    volumes:
      - ./data/manager:/app/data
      - ./data/hbbs:/app/keys:ro
    environment:
      SHIM_ENABLED: "1"
      SHIM_UPSTREAM: "hbbs:21116"
      SESSION_DAYS: "30"
      TRUSTED_PROXIES: ""
      LOG_LEVEL: "INFO"
    depends_on:
      - hbbs
    restart: unless-stopped
    stop_grace_period: 30s
    read_only: true
    tmpfs:
      - /tmp
    cap_drop: [ALL]
    security_opt:
      - no-new-privileges:true
```

Notes on this file:

- TCP 21116 is published by `rustdesk-manager` (the shim), UDP 21116 by `hbbs`.
- `./data/manager` holds the database and the generated secrets. Back it up and never delete it.
- `./data/hbbs` is mounted read-only so the shim can read the `hbbs` private key `id_ed25519`.
- `SHIM_UPSTREAM` is the `hbbs` service, port 21116. Never the relay port 21117.
- `DEVICE_SECRET` and `WEB_SECRET` are not set on purpose: they are generated on first start.
- The last four settings harden the container; the image works with them.

### 3. Optional: add the agent

`hbbs` refuses new devices from one IP address after more than 30 new registrations in a minute or 300 different IDs in a day. Those devices then get `ID doesn't exist`. Add the agent only if many devices reach the server from one address, for example an office of hundreds of PCs behind one NAT. Otherwise skip this step.

Add this service to `docker-compose.yml`:

```yaml
  rustdesk-manager-agent:
    container_name: rustdesk-manager-agent
    image: iinxn/rustdesk-manager:0.2.0
    network_mode: "service:hbbs"
    entrypoint: ["python", "/usr/local/bin/hbbs_unblock.py"]
    environment:
      HBBS_UNBLOCK_INTERVAL: "1h"
    depends_on:
      - hbbs
    restart: unless-stopped
    read_only: true
    cap_drop: [ALL]
    security_opt:
      - no-new-privileges:true
    healthcheck:
      disable: true
```

Every `HBBS_UNBLOCK_INTERVAL` (`90s`, `30m`, `1h`, at least 60 s) it clears the IPs that hit the limit. It shares the `hbbs` network because `hbbs` accepts these commands only from its own loopback. It weakens that `hbbs` protection; details and settings are in the [agent documentation](https://github.com/iinxn/rustdesk-address-book-api/blob/main/docs/DOCKER.md#the-rustdesk-manager-agent).

### 4. Start and check

```bash
docker compose up -d
docker compose logs -f rustdesk-manager
```

Wait for `migrations ok` and `shim listening 0.0.0.0:21116 -> upstream hbbs:21116`. A warning `shim listens on 0.0.0.0 (external)` is normal in a container. On the very first start the manager may restart once while `hbbs` creates its key.

```bash
curl http://127.0.0.1:21114/health/ready
```

Expected: `{"status":"ready","db":"up","shim":{"state":"running",...}}`. `docker compose ps` shows `rustdesk-manager` as `healthy`.

### 5. Create the first administrator

```bash
docker compose exec rustdesk-manager docker-entrypoint.sh python -m app.cli create-admin
```

It asks for a username and a password. Always run admin commands through `docker-entrypoint.sh`: it loads the generated secrets.

### 6. Open the web panel

Go to `http://<server>:21114/app/` and log in with that administrator.

## Connecting RustDesk clients

In the client, open **Settings → Network → ID/Relay server**:

| Field | Value |
|---|---|
| ID server | `<server>` |
| Relay server | `<server>` |
| API server | `http://<server>:21114` |
| Key | contents of `data/hbbs/id_ed25519.pub` |

```bash
cat /opt/rustdesk/data/hbbs/id_ed25519.pub
```

Give clients only the `.pub` file content. `id_ed25519` without `.pub` is the server private key: whoever has it can impersonate your server.

Then log in to the client with a panel user. The address book appears in the client and syncs both ways.

## Configuration

All settings are environment variables. Only the secrets are required, and they are generated automatically.

| Variable | Default | Description |
|---|---|---|
| `SHIM_ENABLED` | `0` | `1` starts the KX shim |
| `SHIM_UPSTREAM` | `127.0.0.1:21166` | Address of the real `hbbs` rendezvous port, never `21117` |
| `SHIM_ID_KEY` | `/app/keys/id_ed25519` | Path to the `hbbs` private key inside the container |
| `SESSION_DAYS` | `30` | Days until a login expires (`0` = never, not recommended) |
| `TRUSTED_PROXIES` | empty | Reverse proxy IPs whose `X-Forwarded-For` is trusted |
| `SESSION_COOKIE_SECURE` | `auto` | Panel cookie `Secure` flag: `auto` (on HTTPS), `1`, `0` |
| `MAX_PEER_ONE_AB` | `0` | Devices per address book (`0` = unlimited) |
| `DATABASE_URL` | empty | Empty = SQLite `/app/data/base.db` |
| `AUDIT_RETENTION_DAYS` | `90` | Event log retention, 30–90 days |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `EXPOSE_DOCS` | `0` | `1` serves the API docs at `/docs`; keep `0` in production |
| `DEVICE_SECRET`, `WEB_SECRET` | generated | See "Storage and security" below |

In Compose quote every value (`"1"`) and write a literal `$` as `$$`. Rate limits, shim capacity and all other variables: [full configuration reference](https://github.com/iinxn/rustdesk-address-book-api/blob/main/README.md#configuration).

## Storage and security

| Path | Access | Contents |
|---|---|---|
| `/app/data` | read-write | SQLite database `base.db`, `.secrets.env`, backups |
| `/app/keys` | read-only | `hbbs` private key `id_ed25519`, used only by the shim |

- **Data.** Everything lives in one SQLite database in `/app/data`. Always mount it as a volume, otherwise the data is lost with the container.
- **Secrets.** If `DEVICE_SECRET` and `WEB_SECRET` are not set, they are generated on first start, saved to `/app/data/.secrets.env` (mode 600) and reused on every restart. They are never printed. Keep this file with the database: a new `DEVICE_SECRET` makes stored device passwords unreadable, a new `WEB_SECRET` logs out panel users. Explicit values always take priority.
- **User.** The container runs as UID/GID 1000. `/app/data` must be writable by it, otherwise the container stops with a clear error. To keep another owner, set `user: "UID:GID"` to that owner.
- **Hardening.** The image works with `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]` and `no-new-privileges`. It writes only to `/app/data` and `/tmp`.
- **HTTPS.** The API and panel speak plain HTTP. For access beyond a trusted LAN or VPN, put a reverse proxy with TLS in front, publish `21114` on loopback only (`"127.0.0.1:21114:21114"`) and set `TRUSTED_PROXIES` to the proxy address.
- **Private key.** Mount the `hbbs` key read-only and never share `id_ed25519` (without `.pub`). The shim logs only key fingerprints.
- **Compose file.** If you write secrets into it, keep it private (`chmod 600`) and out of version control.

## Backup and upgrade

Backup:

```bash
docker compose exec rustdesk-manager docker-entrypoint.sh python -m app.cli backup
```

This writes a checked copy `backup-<date>.db` to `data/manager`. Keep `data/manager/.secrets.env` together with your backups.

Upgrade:

```bash
docker compose exec rustdesk-manager docker-entrypoint.sh python -m app.cli backup
# change the image tag in docker-compose.yml, then:
docker compose pull
docker compose up -d
docker compose logs -f rustdesk-manager
```

Database migrations run automatically on start.

**From 0.1.0.** Version 0.1.0 ran as root; 0.2.0 runs as UID 1000. Before the first start of 0.2.0, run once `sudo chown -R 1000:1000 <manager-data-dir>`. Also remove `HEARTBEAT_PER_MINUTE_PER_IP: "300"` if the old file has it: it lets only about 75 devices behind one NAT report presence.

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `/app/data is not writable by uid 1000` | Data folder owned by another user | `sudo chown -R 1000:1000 <data-dir>` |
| `FATAL: DEVICE_SECRET is not set` (admin command) | Command run without the entrypoint, secrets not loaded | Prefix it with `docker-entrypoint.sh` |
| `FATAL: SHIM_ID_KEY must point at hbbs id_ed25519` | Key not mounted or not created yet | Check the `/app/keys` volume and that `id_ed25519` exists |
| `Failed to secure tcp: deadline has elapsed` | Client TCP 21116 does not reach the shim | `SHIM_ENABLED: "1"`; TCP 21116 published by `rustdesk-manager`, not `hbbs` |
| `ID doesn't exist` for new devices | `hbbs` per-IP registration limit | Make sure UDP 21116 goes to `hbbs`; with many devices behind one address add the agent |
| `LICENSE_MISMATCH` in the client | Client Key differs from the `hbbs` key | Set Key to the content of `id_ed25519.pub` |

More cases: [extended troubleshooting](https://github.com/iinxn/rustdesk-address-book-api/blob/main/docs/DOCKER.md#troubleshooting).

## Documentation

- [Docker reference](https://github.com/iinxn/rustdesk-address-book-api/blob/main/docs/DOCKER.md): Compose without `hbbs`, Docker CLI, building the image, the agent, working with `hbbs`, troubleshooting, security.
- [Full configuration reference](https://github.com/iinxn/rustdesk-address-book-api/blob/main/README.md#configuration): every environment variable and limit.
- [Project documentation](https://github.com/iinxn/rustdesk-address-book-api/blob/main/docs/en.md): architecture, API, KX shim ([Русская версия](https://github.com/iinxn/rustdesk-address-book-api/blob/main/docs/ru.md)).
- [Source code and issues](https://github.com/iinxn/rustdesk-address-book-api).
