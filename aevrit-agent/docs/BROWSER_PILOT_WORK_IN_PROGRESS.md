# Browser Pilot work in progress — not deployed

The working tree contains an unqualified Google-search-only pilot. It starts
from an active desktop-assistance session, launches a temporary Edge profile,
allows only the exact Google landing and requested search document URLs, blocks
other network requests, extracts page text as untrusted data, and requests a
local Ollama summary. It does not control the user's existing browser profile,
support arbitrary sites or page actions, or mediate consequential browser actions.
Google receives the search terms. Voice command parsing and a typed UI are
implemented but neither is verified in the real desktop app.

Stop sets a cancellation event; later steps and returned results are rejected.
Browser operations already in progress can take until their timeout to unwind;
immediate process termination has not been qualified. The same-user desktop
bridge is not a human-identity boundary. The narrow URL allowlist is not a
general mechanism for deciding whether an arbitrary GET is consequential.

Playwright 1.66.1 (Apache-2.0) is installed locally and declared in the desktop
extra. Microsoft Edge is expected at its standard Windows installation path.
The normal suite runs without launching a browser; the opt-in synthetic Edge
test uses `AEVRIT_RUN_BROWSER_PILOT_TESTS=1` and must run with Windows desktop
access. Launching Edge in the ordinary sandbox failed with `TargetClosedError`.
The request for a Windows-access test was not executed because automatic approval
review reached a usage limit. Do not deploy or commit as qualified until that
test, the integrated UI and voice workflow, stop behavior, and a harmless public
search have passed. No new bundle was installed or desktop process restarted.

The safe suite recorded 305 passed, one browser qualification test skipped and
two live tests deselected (before the final additional cancellation unit test).
Targeted tests after that addition recorded 11 passed and one skipped. Frontend
build and lint passed with existing warnings. Experimental wake-word work was
excluded and remains untouched. The pre-change checkpoint is
`checkpoint/pre-scoped-browser-pilot-77e8b34`; unrelated work was privately
backed up before changes.
