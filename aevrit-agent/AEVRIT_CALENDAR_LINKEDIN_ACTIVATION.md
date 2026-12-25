# Calendar and LinkedIn activation

At the user's explicit request, Calendar write policy and LinkedIn publishing configuration were enabled. Both connected-account status and flags were verified in the running single-worker backend. The desktop displays Calendar writes enabled and the LinkedIn post composer.

LinkedIn requests prepare an account-bound approval with the exact post and visibility. The execute path checks the approval record, account, payload and duplicate/uncertain state; provider failures are recorded as uncertain. The existing local browser review session is not independent human authentication and same-user processes may create sessions. The user explicitly accepted that limitation. No real post or Calendar event was created during qualification.

Final isolated tests: 312 passed, 2 skipped, 2 live tests deselected; frontend build and lint passed with existing warnings. LinkedIn provider behavior was mocked, so actual publication remains unverified. Existing user modifications remain in the working tree; private settings and frontend rollback copies were saved before activation.
