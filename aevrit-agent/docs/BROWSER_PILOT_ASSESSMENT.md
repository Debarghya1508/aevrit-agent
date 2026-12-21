# Browser Pilot assessment

The requested voice-driven browser workflow is not implemented or qualified.
The existing Browser Intelligence service fetches allowlisted pages in read-only
mode; it does not control a browser. Desktop assistance uses a short-lived,
in-process action list and is not a trusted human-identity boundary.

An isolated Playwright experiment launched installed Edge with a fresh context,
JavaScript disabled, and all requests intercepted. It navigated between
synthetic pages, entered a synthetic search, and read the resulting text. This
was a standalone headless experiment, not AEVRIT integration, a voice test, or
a demonstration against a real website. Playwright 1.66.1 was installed into
the local virtual environment for the experiment; it is not a project dependency
or used by the application.

The remaining design must bind each action to a user-selected browser scope,
identify and present consequential actions for the existing review mechanism,
prevent instructions embedded in page content from granting permissions, and
stop pending and subsequent actions when the session ends. Blocking POST alone
does not prevent side effects: links and GET requests can change server state.
The existing approval system does not yet mediate arbitrary browser interactions.
No general browser execution was enabled, and no new desktop bundle installed.

The existing local draft service was exercised by isolated Gmail tests with
synthetic data; Gmail draft creation was mocked, and no email was sent. The
test did not demonstrate voice-driven draft creation.

Baseline verification: 303 backend tests passed, 2 live tests deselected;
18 targeted approval and browser-policy tests passed; frontend production build
and lint passed with existing warnings. Experimental wake detector tests were
excluded because that untracked work remains deferred. Production data,
credentials and unrelated working-tree changes were preserved. A checkpoint is
available at `checkpoint/pre-browser-pilot-b05a9f1`.
