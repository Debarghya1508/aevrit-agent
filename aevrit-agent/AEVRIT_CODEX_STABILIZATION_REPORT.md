# AEVRIT Codex stabilization report

## Baseline and preservation

Work continued on `codex/handover-audit`; `checkpoint/codex-handover-8c1d95c` remains unchanged. Before editing, all five pre-existing files (career applications, OAuth listener, two desktop icons and LinkedIn callback server) were copied to a separate local backup under the Codex visualization workspace and checked against their originals using SHA-256. The two overlapping Python files were revised as part of this authorized work; the icons and LinkedIn callback server remain untracked and unmodified. No credentials, production databases, knowledge indexes, sessions, schedules or documents were included in the backup or intentionally modified.

The backup is `C:\Users\rikde\.codex\visualizations\2026\12\18\01a28ad3-d41a-71b0-914f-ca63179d8c8f\aevrit-pre-stabilization`. Windows reports access for the user, system, administrators and inherited Codex sandbox users; it is local and not part of the repository.

## Defects and resolutions

- Internship search fabricated examples. The endpoint now returns an empty list with an explicit unavailable reason until a genuine provider exists; it preserves `jobs` and `count` and adds availability metadata. No fake employers or URLs are generated. Explicit `synthetic_fixture` records remain labeled and inspectable on request but are excluded from ordinary opportunity listings, ranking and automatic follow-up generation. No location or remote results are invented; a future provider must implement and test both filters. Existing Gmail, public-feed and manual discovery are separate.
- Follow-up updates raised `AttributeError` when the request omitted a date while one was already stored. The response now serializes the stored value. Isolated API tests cover creation, omission, change, persistence and explicit null; the existing contract treats null as omission, so clearing is not supported.
- The modified OAuth listener did not signal completion and could leave its port open. The listener now uses a completion event, closes the server in a `finally` block, bounds idle waiting, supports explicit stop, and preserves both `start_oauth_listener` and the original `run_oauth_listener` interface. Tests exercise synthetic success, cancellation, exchange failure, timeout, stop, blocking return, worker termination and port reuse. A backend exchange already in progress can take up to its existing 15-second HTTP timeout.
- Ordinary desktop tests touched actual HKCU startup settings and desktop shortcuts. Registry operations, shortcut creation and health checks now use in-memory/test fixtures; real Windows qualification remains separate and was not performed.
- The v3.5.1 operational commits follow tag v3.5.0; package versions, lockfile, backend default and diagnostics now identify 3.5.1. This aligns with the existing operational checkpoint and does not create a new release tag. An explicitly configured `AEVRIT_APP_VERSION` can still override the default.

## Qualification

- Reproduced the original follow-up `AttributeError` and post-callback live thread against isolated copies of the backed-up files; both tests failed as expected before fixes.
- Final isolated backend regression: **190 passed, 2 deselected, 26 warnings**. The deselected live-Hermes tests remain outside the safe suite. This includes targeted career, OAuth and desktop tests and existing integration/security tests; provider calls are mocked or isolated and are not live evidence.
- A Git archive of committed stabilization code, with no uncommitted files or local configuration, passed the internship route test (**1 passed**), confirming the endpoint no longer depends on the original uncommitted function.
- Frontend production build passed with output directed outside production `frontend/dist`; lint passed with existing warnings.
- Browser interaction attempted against an isolated loopback server with an empty test database and scheduler disabled. The in-app browser returned `ERR_CONNECTION_TIMED_OUT`; interactive UI qualification remains incomplete. The test server was stopped. No live account, provider or real desktop integration was qualified.
- One initially attempted rerun failed to enter a temporary directory and began from the repository; it was interrupted. Pytest's existing conftest isolated database, token, documents, skills and Hermes paths, but that interrupted run could load local configuration. The final reported suite was run from a fresh temporary source copy without `.env` or production data.

## Modified files

`backend/career/applications.py`, `backend/career/discovery.py`, `backend/core/configuration.py`, `backend/main.py`, `scripts/oauth_callback_listener.py`, Python/frontend package metadata and frontend lockfile; desktop and career/skill regression tests including `tests/unit/test_stabilization.py`; `docs/ARCHITECTURE.md`, `PROGRESS.md`, `ROADMAP.md`, and this report. No database migration or new dependency was introduced.

## Remaining work

Complete actual isolated browser interactions when the browser can reach the test server, and separately authorize and perform any real Windows/provider qualification. The new internship endpoint has no live search provider, and existing test/deprecation and lint warnings remain. Preserve approval gates and current OBSIDIAN UI. After stabilization is qualified, assess SENTINEL, extend the existing NEXUS foundation and scope VOICE. VISION, DEVELOPER and the mobile companion remain deferred; Instagram remains removed.
