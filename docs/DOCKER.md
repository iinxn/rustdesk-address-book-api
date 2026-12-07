# RustDesk Manager in Docker: reference

Detailed reference for the `iinxn/rustdesk-manager` image. The short guide is
the Docker Hub page ([`docs/DOCKERHUB.md`](DOCKERHUB.md)): requirements,
Quick Start with Docker Compose, client setup, main settings, backup and
upgrade. This file covers everything else.

Related documents:

- all environment variables and limits: [`README.md`, Configuration](../README.md#configuration);
- the KX shim and the secure handshake: [`docs/en.md`, §6](en.md#6-shim);
- general troubleshooting: [`docs/en.md`, §9](en.md#9-troubleshooting);
- threat model and accepted risks: [`docs/SECURITY.md`](SECURITY.md).

Contents: [Other Compose layouts](#other-compose-layouts) ·
[Docker CLI](#running-with-the-docker-cli) ·
[Building the image](#building-the-image-yourself) ·
[The agent](#the-rustdesk-manager-agent) ·
[Working with hbbs](#working-with-hbbs) ·
[Image details](#image-details) ·
[Troubleshooting](#troubleshooting) ·
[Security](#security)

## Other Compose layouts

The Quick Start file on Docker Hub runs `hbbs`, `hbbr` and RustDesk Manager
together; the agent is an optional extra service ([below](#the-rustdesk-manager-agent)).

**`hbbs` elsewhere.** If `hbbs` runs on another host or in another compose
project, keep only the `rustdesk-manager` service and change:

```yaml
    volumes:
      - ./data/manager:/app/data
      # copy of the hbbs PRIVATE key (file name id_ed25519), readable by UID 1000
      - ./keys/id_ed25519:/app/keys/id_ed25519:ro
    environment:
      SHIM_ENABLED: "1"
      SHIM_UPSTREAM: "<hbbs-host>:21116"
```

Clients then use the RustDesk Manager host as their ID server, so it must
receive UDP 21116 too: add `"21116:21116/udp"` to its ports. The shim relays
UDP, and `hbbs` sees every device from one address; with many devices the
`hbbs` registration limit is hit (see [Working with hbbs](#working-with-hbbs)).
If `hbbs` is on the same host, it has to give up port 21116: start it with
`hbbs -p 21166` and set `SHIM_UPSTREAM` to that port. The agent cannot be
used in this layout: it must share the network namespace of the `hbbs`
container.

**API and panel only, no shim.** Set `SHIM_ENABLED: "0"`, drop the
`/app/keys` volume and the `21116` port. The address book works, but clients
logged in to the API may fail to connect with
`Failed to secure tcp: deadline has elapsed` (open-source `hbbs` limitation).

## Running with the Docker CLI

The same stack with plain `docker run`. Run from the directory with
`data/hbbs` and `data/manager` prepared as in the Quick Start (step 1).

```bash
docker network create rustdesk

docker run -d --name hbbr --network rustdesk --restart unless-stopped \
  -v "$PWD/data/hbbs:/root" \
  -p 21117:21117 -p 21119:21119 \
  rustdesk/rustdesk-server:1.1.16 hbbr -k _

docker run -d --name hbbs --network rustdesk --restart unless-stopped \
  -v "$PWD/data/hbbs:/root" \
  -p 21115:21115 -p 21116:21116/udp -p 21118:21118 \
  rustdesk/rustdesk-server:1.1.16 hbbs -k _

docker run -d --name rustdesk-manager --network rustdesk --restart unless-stopped \
  -v "$PWD/data/manager:/app/data" \
  -v "$PWD/data/hbbs:/app/keys:ro" \
  -p 21114:21114 -p 21116:21116/tcp \
  -e SHIM_ENABLED=1 -e SHIM_UPSTREAM=hbbs:21116 \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  iinxn/rustdesk-manager:0.2.0

# optional agent
docker run -d --name rustdesk-manager-agent --network container:hbbs --restart unless-stopped \
  -e HBBS_UNBLOCK_INTERVAL=1h \
  --read-only --cap-drop ALL --security-opt no-new-privileges --no-healthcheck \
  --entrypoint python iinxn/rustdesk-manager:0.2.0 /usr/local/bin/hbbs_unblock.py
```

Create the administrator:

```bash
docker exec -it rustdesk-manager docker-entrypoint.sh python -m app.cli create-admin
```

With the CLI, the agent is tied to the `hbbs` container that existed when the
agent was created. After recreating `hbbs` (for example to update it),
recreate the agent too: `docker rm -f rustdesk-manager-agent` and the same
`docker run` again. Until then it may still show `Up`, but it does nothing.

## Building the image yourself

```bash
git clone https://github.com/iinxn/rustdesk-address-book-api.git rustdesk-manager
cd rustdesk-manager
docker build -t rustdesk-manager:local .
```

Then use `image: rustdesk-manager:local` in the compose file. The Dockerfile
builds the React panel in a Node stage and the runtime on
`python:3.13-slim-trixie`. It builds with BuildKit and with the legacy builder
(`DOCKER_BUILDKIT=0`, old docker-compose v1). Optional build arguments for
the image labels: `--build-arg VERSION=0.2.0 --build-arg REVISION=$(git rev-parse HEAD)`.

## The RustDesk Manager agent

**Problem.** `hbbs` refuses new device registrations from one IP address
when that address registers more than 30 new keys within a minute, or more
than 300 different IDs within a day. A refused device is not saved, and
connecting to it gives `ID doesn't exist`, even though it may already be in
the address book (the address book is stored by RustDesk Manager, the ID
registry by `hbbs`). `hbbs` logs nothing about it. The per-minute block lifts a minute after the
last accepted registration; the daily one lasts up to 24 hours or until
`hbbs` restarts.

**What the agent does.** On start and then every `HBBS_UNBLOCK_INTERVAL` it
asks `hbbs` for its limiter table and removes only the entries over the
limit. Blocked devices succeed on their next registration attempt, which
the client repeats on its own. `hbbs`
accepts these commands only from its own loopback, so the agent shares the
`hbbs` network namespace (`network_mode: "service:hbbs"`). It has no ports,
volumes, secrets or capabilities.

**Settings.**

| Variable | Default | Meaning |
|---|---|---|
| `HBBS_UNBLOCK_INTERVAL` | `0` | How often to clear: `3600`, `90s`, `30m`, `1h`. `0` = one pass and exit. At least 60 s. |
| `HBBS_ADMIN_PORT` | `21115` | `hbbs` admin port |
| `CLEAR_ALL` | unset | `1` = clear every tracked IP, not only blocked ones |
| `DRY_RUN` | unset | `1` = only print, change nothing |

**Logs.**

```bash
docker compose logs rustdesk-manager-agent
# hbbs-unblock: started: every 3600s, port 21115
# hbbs-unblock: blocked ::ffff:203.0.113.10 registrations=1 (last 10s ago) distinct_ids=301 (last 135s ago)
# hbbs-unblock: tracked=1 cleared=1
```

**One pass right now**, without waiting for the timer:

```bash
docker compose run --rm -e DRY_RUN=1 rustdesk-manager-agent --interval 0   # only show
docker compose run --rm rustdesk-manager-agent --interval 0                # clear now
```

**Restarts.** If `hbbs` restarts (`docker restart hbbs`, host reboot), the
agent follows on its own. If the `hbbs` container is **recreated** (new image,
`docker compose up -d --force-recreate hbbs`), the agent stays attached to the
old, removed container: it can still show `Up` until its next pass, but it no
longer reaches `hbbs`, and then it cannot restart. Run `docker compose up -d`
(without a service name) and Compose recreates the agent.

**Trade-off.** The limit protects `hbbs` against mass registration of
foreign IDs. With the agent, one address can register up to 300 new IDs per
interval instead of per day. Use it only when you really have many devices
behind one address. If possible, fix the cause first: publish UDP 21116
directly from `hbbs` (as in the Quick Start) and give LAN clients the server's internal
address instead of an external name through router hairpin NAT.

## Working with hbbs

- **TCP and UDP 21116 go to different containers.** TCP goes to the shim,
  which completes the secure handshake and forwards to `hbbs:21116`. UDP is
  published by `hbbs` itself. Registrations then keep the real client
  address, and the `hbbs` per-IP limit counts each address separately.
  Routing UDP through the shim makes every device appear from the shim
  address, and new devices are refused after about 30 within a minute.
- **The key.** `hbbs -k _` creates `id_ed25519` (private) and
  `id_ed25519.pub` (public) in its data folder on first start, mode 644. The
  shim needs the private file. The Quick Start mounts the whole `hbbs` folder
  read-only into `/app/keys`, so the key appears there as soon as `hbbs`
  creates it. Mounting the single file is fragile on a fresh install: if the
  file does not exist yet, Docker creates an empty directory in its place,
  and `hbbs` can no longer write its key.
- **Startup order.** If RustDesk Manager starts before the key exists, it
  prints `FATAL: SHIM_ID_KEY must point at hbbs id_ed25519`, exits and is
  restarted by Docker until the key is there.
- **Shim and `hbbs` on one host without Compose networking.** Move `hbbs`
  to another port (`hbbs -p 21166`), set
  `SHIM_UPSTREAM: "host.docker.internal:21166"` and add
  `extra_hosts: ["host.docker.internal:host-gateway"]`. Inside a container
  `127.0.0.1` is the container itself.
- **`SHIM_UPSTREAM` is the rendezvous port** (`21116` or the port moved with
  `-p`), never the relay port `21117`.

## Image details

- Base: `python:3.13-slim-trixie` (Debian 13); the panel is built in a
  `node:22-slim` stage. Platform: `linux/amd64`.
- Runs as UID/GID `1000:1000` (`appuser`). Application code belongs to root
  and is read-only for the process; only `/app/data` (and `/tmp` with
  `read_only: true`) is written.
- Preset environment: `HOST=0.0.0.0`, `PORT=21114`,
  `SHIM_LISTEN=0.0.0.0:21116`, `SHIM_ID_KEY=/app/keys/id_ed25519`.
- Entrypoint `docker-entrypoint.sh`: checks that `/app/data` is writable
  (otherwise stops with a message), generates missing `DEVICE_SECRET` and
  `WEB_SECRET` into `/app/data/.secrets.env` (mode 600, never printed), then
  runs `python -m app`. That applies database migrations and serves the API,
  the panel and, with `SHIM_ENABLED=1`, the shim.
- Health check: `GET /health/ready` every 30 s, first after 30 s. The
  response reports the database and shim state (`running`, `disabled`, or
  `down` after repeated crashes).
- `docker stop` shuts down cleanly. The project compose file sets
  `stop_grace_period: 30s` so the shim and the audit log can finish.
- Running as root (`user: "0:0"`) works only if `/app/data` belongs to root;
  with `cap_drop: [ALL]` root cannot write other users' files. This weakens
  isolation and is not recommended.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `/app/data is not writable by uid 1000` | Data folder owned by another user: `sudo chown -R 1000:1000 <data-dir>`, or `user: "UID:GID"` of the owner |
| `FATAL: DEVICE_SECRET is not set` in an admin command | Run it through `docker-entrypoint.sh`, which loads the generated secrets |
| `FATAL: SHIM_ID_KEY must point at hbbs id_ed25519` | Key not mounted or not created yet. Check the `/app/keys` volume and that `id_ed25519` exists |
| `/health/ready` shows shim `down` | The shim crashed repeatedly: wrong key, port busy or `hbbs` unreachable. See the container logs |
| Shim: `KX open failed`, nothing signed | `SHIM_ID_KEY` is the 44-byte `.pub` file; it must be the private `id_ed25519` |
| `Failed to secure tcp: deadline has elapsed` | Client TCP 21116 does not reach the shim. Check `SHIM_ENABLED=1` and that TCP 21116 is published by RustDesk Manager, not `hbbs` |
| `ID doesn't exist` for new devices | `hbbs` per-IP registration limit. Check that UDP 21116 goes to `hbbs`; if many devices share one address, use the agent |
| `ID doesn't exist`, device is in the address book | The address book and the `hbbs` ID registry are separate. Check whether `hbbs` knows the ID: `sqlite3 -readonly data/hbbs/db_v2.sqlite3 "select id from peer where id='<ID>';"` |
| Client reports `LICENSE_MISMATCH` | The client Key must equal `id_ed25519.pub` of this `hbbs` |
| Login returns `429` | Too many login attempts from one IP; wait a minute |
| `413` when saving a large address book | Request over 5 MB; raise `MAX_BODY_BYTES` |
| Container does not start on old Docker (`Operation not permitted`, threads) | Upgrade Docker to 20.10.10 or newer |
| Agent `Up` but logs show nothing new, or `exited` | `hbbs` was recreated; run `docker compose up -d` |

## Security

- The panel and API speak plain HTTP. Beyond a trusted LAN or VPN, put a
  reverse proxy with TLS in front, publish `21114` on loopback only
  (`"127.0.0.1:21114:21114"`) and set `TRUSTED_PROXIES` to the proxy
  address. A proxy on the Docker host is seen as the Docker network gateway
  (for example `172.18.0.1`, see `docker network inspect`), not `127.0.0.1`.
  For an HTTPS-only panel set `SESSION_COOKIE_SECURE=1`.
- Keep `EXPOSE_DOCS=0` in production: `/docs` lists the whole API.
- Do not commit a compose file with explicit secrets; keep it `chmod 600`.
  In compose values a literal `$` is written as `$$`.
- `/api/heartbeat`, `/api/sysinfo` and `/api/audit/*` accept requests
  without login, because the stock client sends them that way. They are
  rate limited and do not grant access to address books.
- The shim does not authenticate clients at the protocol level; protection
  is its connection limits and the network.
- The agent weakens the `hbbs` registration limit (see its trade-off above).
- Full threat model: [`docs/SECURITY.md`](SECURITY.md).
