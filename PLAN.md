# EASE implementation plan

## Purpose

Deliver a reproducible economic intervention scenario engine for comparing a household cash-transfer programme with a no-intervention baseline. Stay within poverty, welfare distribution, programme delivery, and fiscal evaluation.

## Definition of done

- [x] Confirm repository identity, default branch, and push permissions.
- [x] Preserve the starting commit in a `backup-before-agent` branch.
- [x] Inspect all existing files, commit history, issues, pull requests, and CI configuration.
- [x] Record baseline behavior and missing capabilities.
- [x] Implement explicit scenario models and strict input validation.
- [x] Implement a reproducible Monte Carlo engine with documented assumptions.
- [x] Calculate baseline/intervention poverty headcount and poverty-gap metrics.
- [x] Calculate transfer outlay, administration cost, total public cost, and efficiency measures.
- [x] Provide a browser dashboard and JSON API without third-party runtime dependencies.
- [x] Preserve a C++17 reference calculation and add a native self-test.
- [x] Add Python unit tests and HTTP integration tests.
- [x] Add continuous integration for Python, C++, JavaScript syntax, repository hygiene, and Docker runtime health.
- [x] Update README, CHANGELOG, `.env.example`, and `.gitignore`.
- [ ] Create and push the requested `backup-before-agent` Git tag (the available GitHub write integration exposes branch and commit operations, but no tag creation operation).
- [ ] Repeat the full README walkthrough from a manually created local clean clone (direct clone is blocked by DNS in this execution environment; GitHub Actions did perform a fresh checkout and completed the Python/C++ build and test commands).
- [x] Confirm GitHub Actions completes successfully on final `main` commit `7ffcf9f310be0f62026b8cdef109c0c35522a90f` (7/7 jobs passed).
- [ ] Create a release tag only after CI is green and all release requirements are met.

## EASE v2 advanced development

- [x] Add bottom-income eligibility with explicit perfect-ranking assumption.
- [x] Add FGT(2) poverty severity alongside headcount and poverty gap.
- [x] Add multi-scenario comparison and a cost-impact Pareto frontier.
- [x] Add bounded one-at-a-time sensitivity sweeps using a common seed.
- [x] Expose comparison and sensitivity through HTTP API and CLI.
- [x] Add dashboard controls and JSON export for single-run results.
- [x] Add validation, model, API, targeting, and boundary regression tests.
- [ ] Confirm the latest v2 CI run completes successfully on the final documentation commit.

## EASE 2.1 app-level development

- [x] Add a SQLite-backed named scenario library using only the Python standard library.
- [x] Add versioned schema initialization, transactional writes, indexed ordering, search, and bounded pagination.
- [x] Expose saved-scenario create/list/read/update/delete APIs with strict request validation.
- [x] Add dashboard workflows to save, load, update, copy, search, paginate, and delete scenarios.
- [x] Add Docker Compose deployment with persistent named volume, read-only root filesystem, dropped capabilities, and loopback-only port publishing.
- [x] Add SQLite online-backup guidance and deployment operations documentation.
- [x] Extend CI to verify saved-scenario data survives a container restart.
- [x] Confirm the complete EASE 2.1 CI matrix and container persistence workflow pass on PR head `8d93b7681b02b88030761ab97d1115da4087fed5` (7/7 jobs successful; run `51912419169`).
- [ ] Complete an authenticated multi-user deployment design before any public internet exposure.

## EASE 2.2 identity and access control

- [x] Add SQLite schema v2 for user accounts, server-side sessions, and owner-scoped scenarios.
- [x] Implement salted scrypt password hashes, username/password validation, and generic invalid-credential responses.
- [x] Add opaque 12-hour sessions, HttpOnly/SameSite cookies, logout/revocation, and optional Secure cookies.
- [x] Require CSRF tokens for state-changing API requests.
- [x] Add administrator, analyst, and viewer permissions with per-user scenario isolation.
- [x] Add administrator account creation, role changes, activation/deactivation, and password reset.
- [x] Add CLI initial-admin bootstrap and account listing; disable public registration.
- [x] Add in-process failed-login throttling and protect the last active administrator.
- [x] Add migration test for existing v1 scenario databases.
- [x] Verify EASE 2.2 Python 3.10-3.13, C++17, repository hygiene and authenticated hardened container CI on final PR head `27a72f2c832989a7ff0f50cf5018ac9857a6982e` (7/7 jobs passed; run `51929699615`).
- [ ] Complete TLS/reverse-proxy and distributed edge rate-limit configuration before public exposure.

## Prioritized milestones

1. **Preservation and baseline:** retain the initial commit, inventory repository contents, and document baseline smoke checks.
2. **Core model:** implement validated scenario inputs and reproducible Monte Carlo outcome calculations.
3. **Application interface:** provide a responsive dashboard, safe static-file handling, and a bounded JSON endpoint.
4. **Verification:** add deterministic, validation, edge-case, API, and C++ tests.
5. **Operations and documentation:** CI, container packaging, environment example, repository hygiene, and complete setup/usage/model documentation.
6. **Release verification:** verify the pushed commit, clean-checkout reproducibility, CI, and release metadata.

## Remaining external blockers

- The GitHub integration has no operation for creating Git tag objects/refs; the original commit is preserved on `backup-before-agent` instead.
- Direct local GitHub clone is blocked by execution-environment DNS. GitHub Actions checked out the pushed commit and passed its build/test jobs.
- Vercel project discovery is denied by the connected team scope, and no repository Vercel project configuration exists. No new hosting project or cost was created.

## Explicit assumptions and boundaries

- The Python implementation is the primary engine; C++ remains a deterministic reference calculator.
- Demonstration values are illustrative INR-denominated annual household amounts.
- Income is modelled as lognormal, with a shared mean-preserving macro shock per replication.
- Take-up uncertainty is modelled with a beta distribution.
- Transfer delivery is additive; behavioural response, causal identification, targeting error, spillovers, and general-equilibrium feedback are outside the current model.
- A local dashboard is provided. Public hosting is not assumed and no paid infrastructure is introduced.
