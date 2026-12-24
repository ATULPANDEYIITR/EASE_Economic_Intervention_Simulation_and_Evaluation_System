# Changelog

All notable changes to EASE are documented here.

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
