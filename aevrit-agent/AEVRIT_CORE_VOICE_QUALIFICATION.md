# Core integrations and Voice qualification

Checkpoint: `codex/handover-audit`, starting at `7f45c42`. Pre-existing uncommitted work was preserved in a private backup and has not been reset. A rollback copy of the previous desktop bundle was retained separately.

## Current integration state

Live, read-only checks found Gmail and Google Calendar connected; the brief service returned Gmail data and an honest empty Calendar result. LinkedIn OAuth was connected and its supported profile endpoint responded; the granted posting scope does not itself enable publishing. The implementation does not provide LinkedIn inbox, messaging, or jobs access. WhatsApp is absent from the active integration registry, brief and registered HTTP routes; historical data, drafts, credentials and tables remain untouched. Instagram was not reintroduced.

Gmail sending, Calendar writing and LinkedIn publishing are disabled. The existing browser/local-process approval mechanism does not establish independent human presence; external actions remain blocked until an appropriately qualified boundary exists. No real messages, posts or event changes were made. The desktop overview showed live Gmail information and connected Gmail/Calendar indicators. The actual desktop “Give me my brief” interaction and source navigation were not independently qualified in this phase; the brief service itself was exercised against real connected sources. The overview reported approval status unavailable, which remains to be investigated.

## Voice

Agent Workspace provides explicit microphone start, stop and cancel, transcript review before sending, optional local speech playback and stop. Windows System.Speech performs local recognition and synthesis, using installed system components; recording is held in memory, bounded to 30 seconds, and not saved by this feature. A transcript sent to the agent follows the selected existing processing mode and can become chat history. Voice is not authentication or approval. Loopback services do not protect against arbitrary processes running as the same user. System recognition depends on a compatible installed Windows speech recognizer, and speech output is capped at 1,500 characters.

Synthetic local speech was recognized by the real Windows engine; local synthesis generated a WAV. An isolated interactive browser check exercised microphone request/cancellation, real local model response, and local playback state. This did not prove recognition from the user's microphone or audible output from the user's speakers. The actual desktop was checked and shows the new Voice controls. A user-driven microphone-to-transcript-to-agent-to-speaker test remains necessary.

## Qualification and deployment

- Final isolated backend suite: **281 passed, 2 deselected**, 25 warnings.
- Frontend production build and lint: passed; lint reported warnings.
- No production database, credentials, conversation history, schedules, or Knowledge indexes were replaced for tests.
- The verified frontend was installed into the existing desktop bundle after a rollback copy; the local backend and desktop shell were restarted.
- The installed Ollama service was restarted after the desktop reported it offline; `qwen2.5:1.5b` was available. An isolated request had produced a genuine local response, with about 93 seconds observed for that request; performance will vary.
- Some Voice behavior, particularly microphone denial, playback interruption and full desktop audio, needs additional interactive qualification. No claim is made that all app features are fully qualified.

Remaining work: run the real desktop audio loop with the user's microphone and speakers; verify the actual desktop brief and source navigation; investigate the unavailable approval overview and establish a trustworthy approval mechanism before enabling external writes. Existing unrelated changes remain uncommitted and preserved.

### Subsequent desktop check

The actual “Give me my brief” button was clicked after deployment. It navigated to Agent Workspace, but no new brief appeared during the observation. This is a confirmed user-facing failure; the cause has not yet been isolated. Existing historic conversations may still display old WhatsApp sections and outdated connection statuses; those are preserved historical records, not current source results. The desktop reported the local Ollama model available after the service restart.
