# AEVRIT Voice assistant qualification

Verdict: **B — Voice operational with documented limitations.**

## What is installed

Voice Studio uses explicit push-to-talk, bounded 30-second in-memory WAV recording, local recognition, an editable transcript, existing agent submission and optional local spoken replies. The user can cancel recording and stop playback; speech output reads at most 1,500 characters. The new spoken-reply option is off until selected and does not automatically read old messages when simply enabled. Recognition engine status is labeled configured, not a guarantee that recognition will succeed. Near-silent PCM is returned as no speech without invoking the model. A narrowly matched request for the calendar or schedule uses the existing deterministic read-only brief; requests to create events are excluded.

The normal backend was restarted and reports Faster Whisper small.en configured for CPU int8; an existing Windows System.Speech recognizer is the local fallback when the model is not installed. Local Windows System.Speech supplies the system voice. Audio is held in memory in the browser and subprocess and is not intentionally saved; transcripts submitted to the agent follow the selected existing model/privacy policy and are saved in chat history. Voice is not identity or approval. No wake-word engine or trained Hey AEVRIT model is installed; wake word is unavailable rather than simulated. No background listening was added.

## Evidence and limits

The user spoke “What is two plus two?” in a separate Windows WebView desktop against isolated data, verified the recognized text, sent it, confirmed hearing the response, and confirmed stopping playback. A separate isolated UI test checked automatic playback and a disconnected-provider brief. The normal desktop was relaunched after the user cleared its unsent draft and visibly shows the new Voice controls and local engine; the full microphone-to-speaker exchange was performed in the isolated desktop, not repeated against production data.

Gmail, Calendar and LinkedIn connection status returned connected. Gmail sending, Calendar writes and LinkedIn publishing remained disabled. A previously observed live brief rendered genuine Gmail metadata, an empty Calendar and the supported LinkedIn profile status. No real email, post or event was sent or modified. Brief and narrow calendar/schedule requests use the existing deterministic brief; other requested voice actions (career discovery, Knowledge search and drafts) are not all qualified as deterministic voice routes and should use their existing workspaces. LinkedIn inbox, job and activity-feed access is not implemented. Approval session is required to view pending actions.

Two synthetic local Whisper subprocess runs took 8.56 and 8.33 seconds on this machine (new process/model load for each); sampled peak individual-process memory was 586 and 627 MiB. These are not microphone end-to-end timings. CPU sampling was not reliable and GPU use was not measured during those runs; the configured recognizer uses CPU. A prior isolated local-agent response to the short test prompt took about 5.5 seconds. No general latency guarantee is claimed.

## Verification and preservation

Final isolated backend suite: **289 passed, 2 deselected**, 25 warnings. Targeted Voice/brief/WhatsApp retirement tests: **49 passed**. Frontend TypeScript/build and lint passed with existing warnings. A rollback copy of the previous desktop frontend and a private copy of all pre-existing modified/untracked files were preserved. Production database, tokens, historical conversations and schedules were not replaced; normal startup recovery and scheduler operation still apply. External write settings were not enabled.

Remaining work: qualify additional voice intents and sources, longer/noisy and multilingual microphone samples, denied-permission and disconnect recovery in the actual desktop, automatic speech across session transitions, and a supported local custom wake-word model if requested. Voice selection and replies beyond 1,500 characters are not implemented. No general desktop-control capability is claimed.
