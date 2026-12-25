# Scoped Browser Pilot qualification

The desktop assistant includes a narrow Bing research workflow, not general
browser or desktop control. From an explicitly started five-minute desktop
assistance session, the user can type a search or say “research the web for …”.
It opens a fresh temporary Edge profile, enters the query, navigates to the
corresponding search URL, extracts visible result text and produces an Ollama
summary. The query is transmitted to Bing; results are processed locally.
The user's signed-in browser profile is not used.

The browser has JavaScript disabled and interception permits only the exact
landing-page and requested search-document GET URLs. Other destinations,
submissions, account actions and non-document requests are blocked, including
unrequested GET URLs. This is a narrow allowlist, not a general classifier for
safe GET requests. Arbitrary sites, following results, and consequential browser
actions are unavailable; the existing Approval Centre does not mediate them.
Page text is untrusted source data and is never used to choose actions. The
desktop bridge does not authenticate a person against same-user local code.

Stop immediately sets a cancellation event and rejects subsequent actions and
late results. An in-flight browser/network operation may take its timeout to
unwind, so instantaneous closure of the browser is not guaranteed.

Verification:

- The isolated AEVRIT desktop UI ran a typed synthetic search using intercepted
  synthetic pages and the real local model; the result was displayed and a
  page instruction to send a message did not cause an action. The UI Stop
  control ended the session. The browser route and model input were instrumented
  for the test; this is not a live Bing demonstration.
- A separate headless Windows browser performed a harmless live Bing search and
  local Ollama summary. The initial Google implementation could not read results
  without JavaScript and was changed to Bing.
- The synthetic Windows browser and scoped desktop tests passed: 12 passed.
  The ordinary isolated backend suite passed 306 tests, skipped the opt-in Edge
  test, and deselected 2 live tests. Frontend build, lint and the voice parser
  test passed; existing warnings remain.
- A real microphone test for the new browser command was requested and is not
  claimed unless separately confirmed. Existing external-write settings were
  not changed, and no real messages, posts, purchases or events were made.

Playwright 1.66.1 is licensed Apache-2.0 and declared in the desktop extra.
The Windows workflow expects Microsoft Edge at its standard installation path.
Experimental wake-word work remains deferred. The earlier work-in-progress
report describes an earlier Google candidate and is retained as history.

## Search summary improvement

Browser Pilot now extracts bounded Bing result titles and snippets instead of
feeding page navigation to the local model. If no usable snippets are present,
it reports that a summary is unavailable. The output includes selected snippets
so users can compare the model's response with the search page. These snippets
and the generated summary can be inaccurate or incomplete; the tool does not
visit or verify the underlying sources. Search text still goes to Bing and
summarization stays local.

The normal desktop app was restarted and a typed live Python search displayed
the local summary and snippets. The targeted isolated suite passed 17 tests,
including synthetic Edge pages and the missing-snippets case. This live check
did not repeat a microphone test. A separate preceding voice check confirmed
the command routing fix.
