# AEVRIT OBSIDIAN — Definitive redesign qualification

The redesigned frontend is installed in the existing desktop application. The current development branch is `codex/handover-audit`; the pre-change checkpoint is `checkpoint/codex-obsidian-definitive-20261220` at `1dafb6f`. The modified and untracked work was copied privately before editing.

## Design and functionality

- A new asymmetric Command Centre with a multiline composer, real activity core, direct briefing, inbox, schedule and career shortcuts, and refreshable source-driven overview.
- A calmer graphite palette with shared tokens, restrained atmospheric depth on the flagship only, improved workspace headers and flexible navigation. Restored access to the existing Nexus page.
- PRIME uses a wider conversation reading column with a collapsible execution inspector, distinct user messages, actual streaming events and structured briefing data. Confirmation dialogs now focus Cancel, trap keyboard focus, handle Escape and restore focus.
- Mobile tabs wrap, specialist content avoids horizontal overflow, and unverified deadlines, unavailable sources and synthetic fixtures are labeled or excluded from the home view as appropriate. Existing backend contracts and integration settings were retained.

## Qualification evidence

- Isolated backend regression: 261 passed, 2 live Hermes tests deselected, 26 warnings. Additional isolated desktop tests: 6 passed, including a new launch URL regression test.
- Production TypeScript/Vite build and frontend lint passed with existing warnings. The browser exercised the existing deterministic brief end to end using isolated, disconnected data, producing an actual structured result with source states.
- 16 core routes were navigated at 1920×1080, 1440×900, 1280×800, 768×1024 and 390×844. Mobile overflow discovered in Career, Nexus, Skills and Models was corrected and individually retested; the measured main content width then matched its available width. Other specialist routes were inspected at mobile width. This does not constitute exhaustive keyboard, contrast or populated-data qualification for every control.
- The native desktop initially showed a cached old document despite the new bundle being served by the backend. The launcher now derives a versioned URL from the installed index hash. After reopening only Studio, the native WebView displayed the new flagship, Nexus route and genuine authorized Gmail data. Calendar connected status appeared. No external sends or event writes were tested.
- A prior bundle remains in the private definitive-release/previous-desktop-dist directory. A second backup is in definitive-desktop/previous-desktop-dist. The frontend has been built into the actual app. No account settings, databases, credentials or scheduler settings were modified.

## Remaining limitations

The entire feature matrix and all interactions are not yet qualified. Real provider writes, WhatsApp delivery, LinkedIn capabilities, and all populated-data workflows need separate verification. No real event or message was sent in testing. The native app showed recently failed existing internship Calendar automation runs; their cause was not investigated in this frontend phase. Existing user changes overlap heavily with the frontend files and were preserved without staging them indiscriminately. Earlier test totals refer to different snapshots, and the current checkout contains 261 safe regression tests. Representative synthetic screenshots were inspected in the browser; no private desktop screenshot was exported. A separate before/after screenshot artifact was not produced.

## Calendar automation and live brief follow-up

The stored scheduler history reported `No workflow registered for 'prepare_internship_calendar_drafts'`. The current checkout had lost the previously implemented workflow and marker model while retaining the enabled scheduled job. The workflow and durable marker were restored from the private pre-redesign backup, and registration was restored without changing the existing schedule. The workflow produces local editable drafts only and retains deletion/deduplication markers.

An isolated regression run passed 266 tests with two live Hermes tests deselected. A targeted set of 57 tests passed, including scheduler execution of the registered workflow, synthetic opportunity exclusion, deduplication, deletion persistence, brief provider failures and approval controls. A separate live browser test invoked the Command Centre brief and refreshed it, producing two brief cards and showing source sections. These checks did not create real Calendar events or send messages. Live content and each source's individual correctness were not exhaustively verified.

The loopback backend was reloaded and health, Gmail and Calendar connections, and the enabled Calendar-draft job were checked. Live diagnostics showed send, publish and Calendar-write controls disabled before and after the reload, despite the user's earlier preference that these remain enabled. Those controls were not changed in this qualification phase. A requested immediate production job run was rejected by automatic approval review because it could create persistent local drafts in production. No live successful run has been demonstrated, so complete end-to-end qualification remains outstanding.
