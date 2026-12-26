# EASE deployment and operations guide

## Deployment scope

EASE 2.1 is packaged for a single-host, local-first deployment. The included Docker Compose profile is hardened for private workstation or trusted internal-network use. It is **not a public multi-tenant deployment**: the HTTP API has no user authentication, authorization, per-user data separation, TLS termination, or per-client rate limiting.

Do not expose port 8000 directly to the public internet. A shared deployment requires an authenticated reverse proxy or identity-aware gateway, TLS, an access-control design, operational monitoring, and a reviewed data-governance plan.

## Prerequisites

- Docker Engine with Docker Compose v2.
- A host port available for the dashboard (8000 by default).
- A writable Docker named volume for the SQLite database.

No Python packages, external database server, or hosted service are required.

## Start with Docker Compose

From the repository root:

```bash
docker compose --env-file .env.example config
docker compose --env-file .env.example up --build --detach
docker compose ps
docker compose logs --follow ease
```

Open http://127.0.0.1:8000.

To use a different host port, set `EASE_PUBLISHED_PORT` in an environment file or pass it on the command line:

```bash
EASE_PUBLISHED_PORT=8080 docker compose --env-file .env.example up --build --detach
```

On Windows PowerShell:

```powershell
$env:EASE_PUBLISHED_PORT = "8080"
docker compose --env-file .env.example up --build --detach
```

The Compose service publishes the host port on loopback only. Its container listens on port 8000 on the internal Docker network.

## Container safeguards

The supplied Compose service:

- Runs as the non-root `ease` user (UID 10001).
- Uses a read-only container root filesystem.
- Drops Linux capabilities and disables privilege escalation.
- Provides a small writable `/tmp` tmpfs.
- Restarts automatically unless explicitly stopped.
- Uses the Dockerfile health check against `/api/health`.
- Stores application data in the named `ease-data` volume.
- Publishes the host port on `127.0.0.1`, not all host interfaces.

These controls reduce container privileges; they do not replace authentication, network segmentation, host patching, or security review.

## Data location and persistence

Set `EASE_LOG_LEVEL` to a standard Python logging level such as `INFO`, `WARNING`, or `ERROR`. Logs are written to standard output for container log collection.

The application stores named policy scenario inputs in SQLite.

- Direct Python default: `data/ease.sqlite3`.
- Compose/container path: `/data/ease.sqlite3`.
- Container volume: `ease-data`.
- Schema version: SQLite `PRAGMA user_version = 1`.

The database directory is created on startup. SQLite connections are short-lived, use a 5-second busy timeout, and use write-ahead logging.

The named volume survives container replacement and `docker compose down`. The following command deletes the volume and its saved scenarios; use it only when intentionally resetting application data:

```bash
docker compose down --volumes
```

## Back up the database

Use SQLite's online backup API rather than copying the live database file while the application is active.

```bash
docker compose exec -T ease python -c "import sqlite3; source=sqlite3.connect('/data/ease.sqlite3'); backup=sqlite3.connect('/tmp/ease-backup.sqlite3'); source.backup(backup); backup.close(); source.close()"
docker compose cp ease:/tmp/ease-backup.sqlite3 ./ease-backup.sqlite3
```

Store backups outside the repository, restrict file access, and verify backup integrity before relying on them. The project does not currently schedule backups or upload backups to remote storage.

For a direct Python deployment:

```bash
python -c "import sqlite3; source=sqlite3.connect('data/ease.sqlite3'); backup=sqlite3.connect('ease-backup.sqlite3'); source.backup(backup); backup.close(); source.close()"
```

## Start directly with Python

Python 3.10 or later is required. The application uses only the standard library.

Linux/macOS:

```bash
EASE_HOST=127.0.0.1 EASE_PORT=8000 EASE_DB_PATH=data/ease.sqlite3 python main.py serve
```

Windows PowerShell:

```powershell
$env:EASE_HOST = "127.0.0.1"
$env:EASE_PORT = "8000"
$env:EASE_DB_PATH = "data/ease.sqlite3"
python main.py serve
```

Python reads environment variables from the process environment. It does not automatically parse `.env` files.

## Health and troubleshooting

Check service health. The endpoint checks both HTTP availability and whether the SQLite scenario table can be read; it returns HTTP 503 if storage is unavailable:

```bash
curl --fail http://127.0.0.1:8000/api/health
```

List saved scenarios:

```bash
curl --fail "http://127.0.0.1:8000/api/scenarios?limit=25&offset=0"
```

View application logs:

```bash
docker compose logs --tail=200 ease
```

Common issues:

| Symptom | Action |
|---|---|
| Host port is already in use | Set `EASE_PUBLISHED_PORT` to an available port. |
| Scenarios disappear after container recreation | Confirm the Compose `ease-data` volume is mounted at `/data`; do not run `down --volumes`. |
| Database is read-only | Confirm the mounted data volume is writable by UID 10001. |
| API returns HTTP 503 | The bounded request worker pool is full; reduce concurrent load and retry after the response's `Retry-After` value. |
| Dashboard loads but scenario list fails | Check `/api/health`, container logs, and database path/volume permissions. |

## Upgrade procedure

1. Back up the SQLite database.
2. Fetch the intended Git branch and review the code changes.
3. Run the Python and C++ test suites and review the GitHub Actions result.
4. Rebuild and restart with `docker compose --env-file .env.example up --build --detach`.
5. Verify `/api/health` and the saved-scenario list.
6. Retain the previous image and database backup until the new version is accepted.

The application initializes the schema on startup and checks the SQLite user version. A database created by a newer unsupported EASE version causes startup to fail rather than being silently downgraded.

## Production deployment gate

Before hosting EASE for multiple users or exposing it beyond a trusted private network, implement and validate:

- Authentication integrated with the intended identity provider.
- Authorization and a defined owner/tenant model for saved policy data.
- TLS termination and trusted proxy configuration.
- Per-client request quotas and abuse controls.
- Centralized structured logs, metrics, alerting, and an incident process.
- Scheduled, off-host encrypted backups with tested restoration.
- Data classification, retention, and access policies for imported administrative or survey data.
- Model validation, calibration, and independent review of decision-use assumptions.

The current container profile is a hardened single-host deployment baseline, not a certification or claim of production security for public multi-tenant use.
