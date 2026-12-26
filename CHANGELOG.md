# Changelog

All notable changes to EASE are documented here.

## [Unreleased]

### Added
- Administrator-provisioned user accounts with analyst/viewer/admin roles and per-user saved-scenario ownership.
- Signed-in dashboard, account administration, password reset, session logout and CSRF-protected state changes.
- SQLite schema version 2 migration for users, sessions, and scenario ownership.
- CLI commands to create and list local user accounts.
- SQLite-backed saved scenario library with create, search, pagination, read, update, and delete operations.
- Responsive dashboard workspace for loading, updating, copying, searching, and deleting saved policy designs.
- Docker Compose deployment with persistent named storage and a restricted container runtime.
- SQLite readiness reporting in the health endpoint and configurable standard-library request logging.
- Deployment operations guide and SQLite backup instructions.

### Verification
- EASE 2.2 GitHub Actions run `51929699615` passed all 7 jobs on 2026-12-26, including Python 3.10-3.13, C++17, repository hygiene, and authenticated container restart-persistence.

### Security and reliability
- Salted scrypt password hashing, opaque hashed session tokens, 12-hour expiry, session revocation, and an in-process failed-login limit.
- HttpOnly/SameSite cookies, optional Secure cookie mode, CSRF verification, and last-active-administrator protection.
- Bound HTTP request concurrency to 16 workers and added a 10-second socket inactivity timeout.
- Reject duplicate JSON object properties, non-standard numeric constants, transfer-encoding requests, and ambiguous or excessively long content-length headers.
- Return a retryable HTTP 503 response when the worker budget is exhausted.
- Document loopback-only host port publishing for the unauthenticated Docker service.

## [2.0.0] - 2026-12-24

### Added
- Bottom-income eligibility targeting, expected eligible/participating households, and coverage of the poor.
- Foster-Greer-Thorbecke FGT(0), FGT(1), and FGT(2) poverty indices.
- Multi-scenario policy comparison with a cost-impact Pareto frontier.
- Bounded one-at-a-time sensitivity analysis with a common random seed.
- Dashboard policy comparison, transfer sensitivity, and JSON result export.
- CLI `compare` and `sensitivity` commands plus version reporting.

### Fixed
- Handle transfer amounts equal to or greater than the poverty line without a zero-threshold division.

## [1.0.0] - 2026-12-24

### Added
- Validated economic intervention scenario model.
- Reproducible Monte Carlo engine for baseline and transfer-programme outcomes.
- Lognormal income distribution, macro-income uncertainty, and beta-distributed take-up uncertainty.
- Poverty headcount, normalized poverty gap, transfer outlay, administration cost, public cost, and efficiency estimates.
- Responsive browser dashboard with scenario inputs, outcome KPIs, and percentile visualisation.
- Dependency-free JSON API and health endpoint.
- Python command-line runner and local dashboard server.
- C++17 deterministic reference calculator and CTest self-test.
- Python validation, unit, edge-case, and HTTP integration tests.
- GitHub Actions CI and non-root Docker deployment configuration.
- Comprehensive setup, configuration, model, API, security, and troubleshooting documentation.

### Changed
- Replaced the initial placeholder Python and C++ console output with a working simulation and reference calculation.
- Expanded CMake build configuration, repository ignores, and README.

### Security
- Added bounded JSON request handling, strict input validation, static path confinement, basic browser security headers, and secret-file ignore rules.
