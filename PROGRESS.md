# EASE progress log

## 2026-12-26 EASE 2.2 authentication and authorization

### Implemented on `feat/api-hardening-container-safety`

- Migrated SQLite schema from version 1 to 2, adding `users`, `user_sessions`, and `saved_scenarios.owner_user_id` with supporting indexes.
- Added safe migration of existing version-1 databases. The first administrator provisioned after migration adopts legacy scenarios with no owner.
- Added password hashing using salted scrypt, username/password validation, generic invalid-credential responses, and 10-failed-attempts-per-IP/60-second in-process sign-in throttling.
- Added opaque random 12-hour sessions; only SHA-256 session token hashes are stored. Logout, deactivation, and password reset revoke sessions.
- Added HttpOnly/SameSite=Strict cookies and optional Secure cookie mode for HTTPS-terminated deployments.
- Protected POST/PUT/DELETE API operations with a synchronizer CSRF token.
- Added administrator, analyst, and viewer authorization. Analysts can manage their own scenarios; viewers are read-only; administrators can manage accounts and all scenarios.
- Added protection against demoting/disabling the last active administrator.
- Added `python main.py users create` and `python main.py users list` for out-of-band account provisioning; public account registration is disabled.
- Added dashboard sign-in, sign-out, role-specific scenario controls, administrator account creation, role changes, account activation/deactivation, and password reset.
- Added tests for authentication, session revocation, CSRF, role permissions, cross-user scenario isolation, password policy, login throttling, last-admin protection, and version-1 database migration.
- Updated API, CLI, and CMake version metadata to 2.2.0 and documented secure deployment configuration.
- EASE 2.2 GitHub Actions run `51929699615` completed successfully on commit `27a72f2c832989a7ff0f50cf5018ac9857a6982e`: all 7 jobs passed (Python 3.10, 3.11, 3.12, 3.13; C++17; repository hygiene; authenticated container build/health/restart-persistence).


## 2026-12-26 EASE 2.1 application development

### Implemented on `feat/api-hardening-container-safety`

- Added `ease/storage.py`, a standard-library SQLite repository for named scenario inputs, with versioned schema initialization, transactional create/update/delete operations, safe parameterized queries, literal search, bounded pagination, and an indexed update ordering.
- Added `GET/POST /api/scenarios` and `GET/PUT/DELETE /api/scenarios/{id}`; requests use the same strict JSON parser and scenario validation as the existing API.
- Added API tests for scenario CRUD, search/pagination validation, and health metadata.
- Added seven SQLite repository tests for persistence across store instances, updates, search, wildcard escaping, pagination, deletion, constraints, schema version, and indexes.
- Added a dashboard scenario workspace to save, load, update, copy, search, paginate, and delete policy designs. Scenario content is rendered with DOM text nodes rather than interpolated HTML.
- Added a named Docker data volume and configurable `EASE_DB_PATH`; updated the container to prepare a writable data directory for the non-root user.
- Added a hardened Docker Compose profile with loopback-only port publishing, read-only root filesystem, dropped Linux capabilities, no-new-privileges, and a small writable tmpfs.
- Extended container CI to test saved-scenario persistence across container restart.
- Updated application, CLI, CMake, and health endpoint version metadata to 2.1.0.
- Added `DEPLOYMENT.md`, SQLite backup guidance, and README API/deployment documentation.
- EASE 2.1 CI run `51912419169` passed all 7 jobs on commit `8d93b7681b02b88030761ab97d1115da4087fed5`, including Python 3.10-3.13, C++17, repository hygiene, and authenticated-to-be-updated container persistence check. EASE 2.2 authentication validation is tracked separately below.


## 2026-12-26 API hardening

### Repository inspection

- Inspected the complete recursive default-branch tree (24 files), README and project notes, Python model/engine/API/CLI, browser JavaScript/HTML/CSS, C++ reference target, tests, Docker configuration, CI workflow, environment examples, branch refs, and recent commits.
- Confirmed `main` at `ef44e209dea17f62c8d510a1e5d2a086b28008d1`; the existing `backup-before-agent` branch remains at `31c1486666fc3cdc7658aa25b316ffbc608773f9`.
- Confirmed latest pre-change CI run `51503205989` completed successfully. Repository issue and pull-request listings were empty at inspection time.
- GitHub exposes committed branch contents only; local uncommitted workspace changes cannot be inspected. A local `git clone` attempt failed because this execution environment could not resolve `github.com`.

### Implemented on `feat/api-hardening-container-safety`

- Added a 16-worker semaphore limit, bounded accept backlog, 10-second socket inactivity timeout, and retryable HTTP 503 response under saturation.
- Hardened JSON parsing to reject duplicate object keys and non-standard `NaN`/`Infinity` constants.
- Reject unsupported `Transfer-Encoding` and repeated/non-decimal and excessively long `Content-Length` request framing.
- Added API regression tests for strict JSON parsing, worker saturation, invalid worker limits, and extremely long `Content-Length` headers.
- Changed documented Docker host publishing and CI mapping to loopback-only binding; documented container-network binding and authentication/TLS limitations.
- GitHub Actions validation for this branch is pending; no test result is claimed until the workflow completes.

## 2026-12-24

### Completed

- Verified repository `ATULPANDEYIITR/EASE_Economic_Intervention_Simulation_and_Evaluation_System`, default branch `main`, and connected-account admin/push permissions.
- Inspected all five root files, the two-commit history, issues, pull requests, and workflow inventory.
- Created `backup-before-agent` from starting commit `31c1486666fc3cdc7658aa25b316ffbc608773f9`.
- Baseline: Python placeholder ran; C++17 compiled and ran; CMake configured and built; no tests, application logic, UI, or CI existed.
- Implemented validated scenario inputs and a reproducible Monte Carlo intervention engine.
- Added a responsive dashboard, JSON health/simulation endpoints, Python CLI, and local server.
- Added a C++17 deterministic reference calculation and CTest self-test.
- Added Python model, simulation, validation, and HTTP integration tests.
- Added GitHub Actions CI, Dockerfile, environment example, standard-library dependency note, and expanded ignore rules.
- Replaced the placeholder README and added PLAN, PROGRESS, and CHANGELOG documentation.
- Local reconstructed-worktree verification: 26 Python tests passed, CMake build passed, CTest passed, Python byte-compilation passed, JavaScript syntax check passed, CLI smoke test passed, and the secret-pattern hygiene scan found no matches.
- Pushed final verification fix as `bec923a2bd55b9ace01e4fdc910a099ba7075fb6`; removed escaping artifacts from GitHub Actions expressions, browser JavaScript, and Markdown code formatting.
- GitHub Actions run `51500289455` passed all 6 jobs: Python 3.10, 3.11, 3.12, 3.13, C++17 build/CTest, and repository hygiene. Run URL: https://github.com/ATULPANDEYIITR/EASE_Economic_Intervention_Simulation_and_Evaluation_System/actions/runs/51500289455.
- Added `.dockerignore` to keep credentials, local environments, build outputs, and unrelated files out of the container build context.
- Added CI validation for JavaScript syntax plus Docker image build, container startup, and `/api/health` response.
- Final GitHub Actions run `51500769518` passed all 7 jobs on `main` commit `7ffcf9f310be0f62026b8cdef109c0c35522a90f`: Python 3.10/3.11/3.12/3.13, C++17 build/CTest, repository hygiene/JavaScript syntax, and container build/health. Run URL: https://github.com/ATULPANDEYIITR/EASE_Economic_Intervention_Simulation_and_Evaluation_System/actions/runs/51500769518.
- Final remote refs verified: `main` is `7ffcf9f310be0f62026b8cdef109c0c35522a90f`; `backup-before-agent` remains the original `31c1486666fc3cdc7658aa25b316ffbc608773f9`.

### EASE v2 work added

- Added `eligible_share` bottom-income eligibility, including a deterministic tie-handling rule for zero-variance incomes.
- Expanded welfare analysis to FGT(0), FGT(1), and FGT(2) poverty measures.
- Added policy comparison (2–8 scenarios), Pareto frontier identification, and cost-per-person-lifted ranking.
- Added one-at-a-time sensitivity analysis for transfer size, take-up, eligibility share, and administration rate (2–12 ascending values; common seed).
- Exposed `/api/compare` and `/api/sensitivity`; expanded CLI with `compare`, `sensitivity`, and `--version`.
- Added an advanced dashboard policy lab, transfer-size stress table, policy comparison table, and latest-result JSON export.
- Added regression tests for zero/above-poverty-line transfers, targeted equal-income populations, FGT metrics, comparison, sensitivity, API validation, and eligibility bounds.
- Bumped application and CMake version to 2.0.0.

### Decisions

- Use Python standard library only to avoid runtime dependency and installation risk.
- Keep C++ as a deterministic reference target, not a duplicate Monte Carlo implementation.
- Make the web service local-first and bind to loopback by default.
- Treat dashboard values as illustrative; clearly label uncertainty and causal-inference limitations.
- Preserve baseline on a branch because the available GitHub write actions do not include tag creation.
- Do not claim a hosted deployment; no hosting target or credentials were provided.

### Pending verification

- [x] Verify the final pushed tree and key files by fetching them from GitHub.
- Run a manual local clean-clone walkthrough if direct GitHub DNS access becomes available; GitHub Actions has already performed a fresh checkout and successful build/test run.
- [x] Confirm GitHub Actions completes successfully on final `main` (7/7 jobs passed, including Docker build and runtime health).
- Create the requested backup tag if a tag-capable write path becomes available (original commit currently preserved by backup branch).
- Create a release tag only when a tag-capable write path is available; CI is green.

### Blockers

- Direct `git clone` is blocked because the execution environment cannot resolve `github.com`.
- The connected GitHub integration can create branches, blobs, trees, commits, and branch updates, but exposes no tag-object/ref creation method.
- Vercel project discovery returned a 403 for the connected team scope; no existing project configuration could be inspected. No new project or paid resource was created.
- No live hosting target was available, so deployment is prepared in Docker but not live.
- EASE v2 CI is running on the latest commits; final pass/fail state must be read from the current head's workflow run.
