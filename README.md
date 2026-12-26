# EASE — Economic Intervention Simulation and Evaluation System

![CI](https://github.com/ATULPANDEYIITR/EASE_Economic_Intervention_Simulation_and_Evaluation_System/actions/workflows/ci.yml/badge.svg?branch=main)

EASE is a local-first policy analysis application for modelling the distributional and fiscal implications of household cash-transfer interventions. It combines a reproducible Monte Carlo engine, a responsive browser dashboard, a JSON API, a command-line interface, and a C++17 reference calculator.

> **Decision-use boundary:** EASE is a transparent scenario model, not a forecasting system or a causal impact evaluator. Demonstration values are synthetic. Replace them with representative administrative or survey data and validate assumptions before using outputs to inform a public programme.

## What it does

- Models annual household income using a lognormal distribution parameterized by the arithmetic mean and standard deviation.
- Compares a no-intervention baseline with a transfer programme.
- Supports universal eligibility and perfect-ranking bottom-income targeting at a configurable population share.
- Represents implementation take-up uncertainty with a beta distribution.
- Applies a mean-preserving lognormal economy-wide income shock in each Monte Carlo replication.
- Estimates the Foster-Greer-Thorbecke poverty indices: FGT(0) headcount, FGT(1) poverty gap, and FGT(2) poverty severity.
- Estimates transfer outlay, variable administration costs, fixed administration costs, and total public cost.
- Reports means, medians, 5th and 95th percentiles, and reproducible sample outputs.
- Provides a responsive dashboard, JSON API, Python CLI, SQLite-backed saved-scenario library, administrator-provisioned accounts, role-based access control, and per-user scenario isolation, with unit tests, integration tests, and a C++17 reference implementation.
- Compares up to eight policy designs, identifies cost-impact Pareto-efficient options, and runs bounded one-at-a-time sensitivity sweeps.

## Quick start

Check the application version with `python main.py --version`.

**Requirements:** Python 3.10 or later. The Python application uses only the standard library.

```bash
python main.py
```

The default command runs the illustrative scenario and prints a summary.

Create the initial administrator account (the password is entered interactively and is not echoed):

```bash
python main.py users create --username admin --role admin
```

The first administrator adopts any legacy saved scenarios that do not yet have an owner. Public account registration is disabled. Administrators can create analyst and viewer accounts in the dashboard.

Launch the browser dashboard:

```bash
python main.py serve
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

Use a different interface address or port:

```bash
python main.py serve --host 127.0.0.1 --port 8080
```

Saved policy scenarios are stored in `data/ease.sqlite3` by default and remain available after the server restarts. Set `EASE_DB_PATH` to move the database.

The optional `.env.example` documents environment variables; copy them into your shell or deployment environment as needed. The application reads `EASE_HOST`, `EASE_PORT`, `EASE_DB_PATH`, `EASE_LOG_LEVEL`, and `EASE_COOKIE_SECURE` from its process environment. Run `python main.py users list` to view provisioned accounts.

## Run a simulation

```bash
python main.py simulate \
  --population 50000 \
  --mean-income 180000 \
  --income-std-dev 90000 \
  --poverty-line 120000 \
  --transfer 24000 \
  --take-up-rate 0.8 \
  --administration-rate 0.08 \
  --fixed-admin-cost 500000 \
  --replications 1000 \
  --income-volatility 0.05 \
  --uptake-concentration 80 \
  --seed 42
```

Print the complete result as JSON:

```bash
python main.py simulate --replications 100 --json
```

All monetary values must use the same currency unit and time basis. The dashboard displays the illustrative inputs in Indian rupees (₹); the calculation engine itself is currency-agnostic.

## Configuration reference

| Parameter | Meaning | Validation |
|---|---|---|
| `population` | Eligible household count | Integer from 1 to 2,000,000 |
| `mean_income` | Arithmetic mean of annual household income | Greater than 0 |
| `income_std_dev` | Standard deviation of annual household income | 0 or greater |
| `poverty_line` | Annual household poverty threshold | Greater than 0 |
| `transfer_per_household` | Annual transfer paid to each recipient | 0 or greater |
| `take_up_rate` | Expected participating share among eligible households | 0 to 1 |
| `eligible_share` | Share of the lowest-income population eligible for the transfer; 1 means universal eligibility | 0 to 1 |
| `administration_rate` | Variable administration share of transfer outlay | 0 to 1 |
| `fixed_admin_cost` | Fixed programme administration cost | 0 or greater |
| `replications` | Number of Monte Carlo replications | Integer from 50 to 10,000 |
| `income_volatility` | Standard deviation of the log macro shock | 0 to 0.75 |
| `uptake_concentration` | Beta-distribution concentration; higher means less variation | 2 to 10,000 |
| `seed` | Pseudorandom seed | Integer from 0 to 4,294,967,295 |

The API accepts the same fields as JSON. It rejects unknown properties, duplicate object keys, non-standard `NaN`/`Infinity` tokens, non-finite numbers, invalid ranges, non-UTF-8 payloads, ambiguous request framing, and request bodies larger than 64 KiB.

## Runtime configuration

| Variable | Default | Purpose |
|---|---|---|
| `EASE_HOST` | `127.0.0.1` | HTTP bind interface |
| `EASE_PORT` | `8000` | HTTP port |
| `EASE_DB_PATH` | `data/ease.sqlite3` | SQLite scenario database path |
| `EASE_LOG_LEVEL` | `INFO` | Standard-library server log level |
| `EASE_PUBLISHED_PORT` | `8000` | Docker Compose host loopback port |
| `EASE_COOKIE_SECURE` | `0` | Add the Secure cookie attribute when HTTPS is provided by a trusted TLS terminator |

The Python process reads environment variables; it does not automatically load a `.env` file. Docker Compose can read one with `--env-file`.

## Model and interpretation

### Income distribution

For each scenario replication, annual household income is represented by a lognormal distribution. Given arithmetic mean \(m\) and standard deviation \(s\), the model derives the lognormal parameters:

\[
\sigma^2 = \ln\left(1 + \frac{s^2}{m^2}\right),
\qquad
\mu = \ln(m) - \frac{\sigma^2}{2}.
\]

The distribution is a practical positive-income approximation. It should be tested against the actual income distribution for the population being studied.

### Intervention and uncertainty

Each replication applies a shared, mean-preserving lognormal income shock. The implementation take-up rate is sampled from a beta distribution whose mean is the configured expected take-up. Participating households receive the configured cash transfer. The model assumes no behavioural response, spillover, displacement, tax response, or general-equilibrium feedback.

Poverty headcount is the share of households below the poverty line. The normalized poverty gap is the expected shortfall from the poverty line divided by that line. The intervention calculation treats the transfer as an additive amount and computes recipient outcomes using the income distribution below the adjusted threshold.

### Targeting and poverty severity

The eligibility rule selects the lowest-income `eligible_share` of households from the lognormal distribution. A value of 1.0 is universal eligibility; 0.4 selects the bottom 40% by modelled income rank. The model assumes perfect income ranking and does not estimate administrative exclusion, inclusion, or classification errors. For a zero-variance income distribution, the eligible share is treated as a randomly selected fraction of households tied at the same income.

EASE reports the Foster-Greer-Thorbecke family: FGT(0) is the poverty headcount, FGT(1) is the normalized poverty gap, and FGT(2) is poverty severity (the squared normalized poverty gap). The latter places more weight on deeper poverty. All three are distributional scenario estimates.

### Fiscal cost and efficiency

- **Transfer outlay:** population × realized take-up share × transfer amount.
- **Administration cost:** transfer outlay × administration rate + fixed administration cost.
- **Public cost:** transfer outlay + administration cost.
- **Poverty-gap reduction:** baseline minus intervention poverty-gap shortfall, multiplied by the poverty line and population.
- **Cost per ₹1 poverty-gap reduction:** average public cost divided by average aggregate poverty-gap reduction, when the denominator is positive.

The estimate of households lifted above the poverty line is the modelled change in headcount multiplied by the target population. It is an expected aggregate, not a count of identified households.

### Uncertainty ranges

The 5th and 95th percentiles describe the modelled distribution across the configured simulations. They are **not** survey sampling confidence intervals, causal confidence intervals, or a measure of all possible model uncertainty. Parameter uncertainty, targeting errors, household responses, and data-quality risks are not fully represented.

## Architecture

```text
Browser dashboard (web/)
        |
        | HttpOnly session cookie + CSRF / HTTP JSON
        v
Authentication and role checks (ease/auth.py)
        |
        v
Python standard-library HTTP server (ease/api.py)
        |
        +---- Scenario validation (ease/models.py)
        |
        +---- Owner-scoped scenario library (SQLite, ease/storage.py)
        |
        v
Monte Carlo evaluation engine (ease/engine.py)
        |
        +---- Summary metrics and percentile ranges
        |
        +---- CLI output (main.py)

C++17 reference calculator (main.cpp)
```

The Python engine is the primary simulation implementation. The C++17 target is a small deterministic reference calculator for the core poverty calculations; it does not implement the Monte Carlo sampler or HTTP interface.

## API

### Health check

```http
GET /api/health
```

The health response includes the application version, enabled capabilities, and SQLite readiness/schema status. It returns HTTP 503 when the scenario database is unavailable.


### Authentication and roles

All analysis and scenario APIs require a signed-in account. The static dashboard and `/api/health` remain available so the browser can load and sign-in can start. There is no public registration endpoint.

Create the first administrator from the machine that owns the database:

```bash
python main.py users create --username admin --role admin
python main.py users list
```

For Docker Compose, create the first administrator inside the running container so it uses the persistent volume:

```bash
docker compose exec ease python main.py users create --username admin --role admin
docker compose exec ease python main.py users list
```

Administrators can create accounts from the dashboard, assign roles, deactivate/reactivate accounts, and reset passwords. Passwords must contain at least 12 characters and are stored as salted scrypt hashes. Sign-in sessions use random opaque tokens stored as SHA-256 hashes, expire after 12 hours, and are revoked on logout, account deactivation, or password reset. The session cookie is `HttpOnly` and `SameSite=Strict`; set `EASE_COOKIE_SECURE=1` when HTTPS is terminated by a trusted reverse proxy.

| Role | Capabilities |
|---|---|
| `admin` | Run analyses, manage accounts, and view/manage all saved scenarios |
| `analyst` | Run analyses and create/read/update/delete only their own saved scenarios |
| `viewer` | Run analyses and read only their own saved scenarios |

State-changing API requests require the session's CSRF token in the `X-CSRF-Token` header. The dashboard obtains it from `/api/auth/me` and attaches it automatically. Failed sign-ins are limited to 10 per source IP per 60-second window in the running application process. Put a trusted edge rate limiter in front of EASE for shared deployments; this local guard does not provide distributed rate limiting.

Authentication endpoints:

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/auth/login` | Sign in with username/password |
| `GET` | `/api/auth/me` | Read signed-in user and CSRF token |
| `POST` | `/api/auth/logout` | Revoke current session |
| `GET` | `/api/users` | List accounts (admin only) |
| `POST` | `/api/users` | Create account (admin only) |
| `PUT` | `/api/users/{id}` | Change role/status or reset password (admin only) |

Schema version 2 adds users, sessions and `owner_user_id` to saved scenarios. Existing version-1 databases are migrated automatically; unowned legacy scenarios are assigned to the first administrator created after migration. Back up the database before an upgrade.

### Run a simulation

```http
POST /api/simulate
Content-Type: application/json
```

Example body:

```json
{
  "population": 50000,
  "mean_income": 180000,
  "income_std_dev": 90000,
  "poverty_line": 120000,
  "transfer_per_household": 24000,
  "take_up_rate": 0.8,
  "administration_rate": 0.08,
  "fixed_admin_cost": 500000,
  "replications": 1000,
  "income_volatility": 0.05,
  "uptake_concentration": 80,
  "seed": 42
}
```

The response contains the validated scenario, model assumptions, baseline outcomes, intervention outcomes, FGT indices, impact and fiscal metrics, uncertainty summaries, and a bounded sample for visualisation. Invalid input returns HTTP 400 with an actionable error message.

### Saved scenario library

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/scenarios?q=targeted&limit=25&offset=0` | Search and paginate saved designs |
| `POST` | `/api/scenarios` | Save a validated scenario |
| `GET` | `/api/scenarios/{id}` | Retrieve one saved design |
| `PUT` | `/api/scenarios/{id}` | Update name, notes and scenario inputs |
| `DELETE` | `/api/scenarios/{id}` | Delete a saved design |

Save a scenario:

```http
POST /api/scenarios
Content-Type: application/json
```

```json
{
  "name": "Universal transfer baseline",
  "notes": "Reference policy design for appraisal",
  "scenario": {
    "population": 50000,
    "replications": 1000,
    "seed": 42
  }
}
```

Unspecified scenario properties use the same validated defaults as the simulation API. Names are limited to 80 characters, notes to 500 characters, page size to 100 records, and search text to 100 characters. Scenario records store input assumptions, not simulation result snapshots or household microdata.

### Compare policy designs

`POST /api/compare` accepts `{"scenarios":[{"name":"Universal","scenario":{"replications":500}},{"name":"Targeted","scenario":{"eligible_share":0.4,"replications":500}}]}`. The request must contain 2 to 8 uniquely named scenarios.

### Sensitivity analysis

`POST /api/sensitivity` accepts `{"scenario":{"replications":500},"parameter":"transfer_per_household","values":[12000,24000,36000]}`. It returns welfare and fiscal metrics for each value using the same random seed.

## Advanced policy analysis

Compare policy designs through the dashboard or API. The comparison endpoint accepts 2 to 8 named scenarios, requires a common random seed, and returns modelled mean outcomes, cost per person lifted, and the non-dominated cost-impact Pareto frontier.

Run a transfer sensitivity sweep while holding the other assumptions and random seed constant:

```bash
python main.py sensitivity --parameter transfer_per_household --values 12000,24000,36000 --replications 500
```

Compare universal and targeted eligibility designs:

```bash
python main.py compare --eligible-shares 1,0.4,0.2 --replications 500
```

The sensitivity API permits only `transfer_per_household`, `take_up_rate`, `eligible_share`, and `administration_rate`, with 2 to 12 unique ascending values. These are one-at-a-time stress tests; they do not capture parameter interactions or uncertainty in the assumptions themselves.

## Test and build

Run Python unit and integration tests:

```bash
python -m unittest discover -s tests -v
```

Build and test the C++17 reference executable:

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
ctest --test-dir build --output-on-failure
```

Run the C++ reference calculator:

```bash
./build/ease_cli
```

Run its built-in test:

```bash
./build/ease_cli --self-test
```

## Container deployment

Recommended single-host deployment uses Docker Compose. The service binds the published host port to loopback, runs with a read-only root filesystem, drops Linux capabilities, disables privilege escalation, and stores the SQLite database in a named volume.

```bash
docker compose --env-file .env.example up --build --detach
docker compose ps
docker compose logs --follow ease
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The named `ease-data` volume survives container replacement and `docker compose down`. Do not use `docker compose down --volumes` unless you intend to delete the saved scenario database.

Stop the service:

```bash
docker compose down
```

For a one-off container without Compose, build and run the included image:

```bash
docker volume create ease-data
docker build -t ease:local .
docker run --rm -p 127.0.0.1:8000:8000 --mount source=ease-data,target=/data ease:local
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The image runs as a non-root user, includes a health check, and has no third-party Python runtime dependencies. No hosted deployment or paid service is required.

## Database backup

For local Python deployment, create a consistent SQLite backup using the SQLite online backup API:

```bash
python -c "import sqlite3; source=sqlite3.connect('data/ease.sqlite3'); backup=sqlite3.connect('ease-backup.sqlite3'); source.backup(backup); backup.close(); source.close()"
```

For Docker Compose, create the backup inside the container and copy it to the host:

```bash
docker compose exec -T ease python -c "import sqlite3; source=sqlite3.connect('/data/ease.sqlite3'); backup=sqlite3.connect('/tmp/ease-backup.sqlite3'); source.backup(backup); backup.close(); source.close()"
docker compose cp ease:/tmp/ease-backup.sqlite3 ./ease-backup.sqlite3
```

Keep backups outside the repository and test restore procedures before relying on them. See [DEPLOYMENT.md](DEPLOYMENT.md) for operational guidance.

## Security and operational notes

- The HTTP server binds to `127.0.0.1` by default. Bind to an externally reachable interface only behind an appropriately configured trusted network or reverse proxy.
- The API accepts JSON only and caps request bodies at 64 KiB.
- Static-file paths are resolved and constrained to the `web/` directory.
- Responses include basic browser security headers and a restrictive content security policy.
- The server caps active request workers at 16, applies a 10-second socket inactivity timeout, and returns HTTP 503 with `Retry-After` when all workers are occupied.
- The API requires authenticated sessions, role-based authorization, per-user scenario ownership, CSRF tokens on state-changing requests, and rate-limited sign-in attempts.
- Session cookies are `HttpOnly` and `SameSite=Strict`; enable `EASE_COOKIE_SECURE=1` when a trusted TLS terminator serves the application over HTTPS.
- The local sign-in rate limiter is in-memory and per process; general API request quotas, TLS termination and public multi-tenant operations are not included. Do not expose the service directly to the public internet.
- SQLite schema version 2 stores user accounts, hashed session tokens, and owner-scoped named policy inputs; it does not store individual simulation result snapshots or household microdata. Version-1 databases are migrated on startup, and the first administrator adopts legacy unowned scenarios.
- The container listens on all interfaces inside its network namespace for Docker bridge access. Publish the host port only on loopback (`127.0.0.1:8000:8000`); avoid `-p 8000:8000`, which may expose the unauthenticated service on other host interfaces.
- Never commit `.env` files, credentials, survey data containing personal information, or sensitive administrative records.

## Troubleshooting

| Symptom | Resolution |
|---|---|
| `python` is not found | Install Python 3.10+ and ensure it is on `PATH`. |
| Port 8000 is already in use | Run `python main.py serve --port 8080`. |
| CMake is missing | Install CMake 3.20+ and a C++17 compiler; Python operation does not require CMake. |
| Invalid scenario response | Check the parameter ranges and ensure all monetary values use the same annual basis. |
| Results vary after changing the seed | This is expected; reuse the same input values and seed for reproducibility. |
| Results look implausible | Check the income mean, dispersion, poverty line, take-up assumption, and whether the lognormal approximation fits the target population. |

## Project status

See [PLAN.md](PLAN.md), [PROGRESS.md](PROGRESS.md), and [CHANGELOG.md](CHANGELOG.md) for the definition of done, implementation history, and current verification status.
