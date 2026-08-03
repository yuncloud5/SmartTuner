# Stage 5 final fixes report

## Scope

Implemented only the final-branch review fixes: resettable corrupt/unknown local history, cancellation of pending microphone/WebSocket startup, persistence and audio release at final settlement, and accessibility live-region scoping. Documentation was synchronized without changing Stage 4 algorithms, metrics, or manual-verification status.

## TDD record

- **RED, 2026-08-03:** `npm test -- src/practice/history.test.ts src/stores/practice.test.ts src/views/Practice.test.ts` produced `12 failed, 31 passed` across 43 tests. Eleven failures were intentional contract gaps: repository `hasStoredValue` (2), store reset/final settlement (2), view cancellation (2), final persistence/unmount (2), corrupt/unknown localStorage reset (2), and high-frequency live-region removal (1). One failure was immediately identified as a test typo (`storage.set` instead of `setItem`), corrected before judging implementation.
- **GREEN:** the same focused command passed `3` files and `43/43` tests after implementation. It includes a real repository, real Pinia/default-localStorage view path, and fake timers; it does not merely assert mocked method calls.

## Behavior delivered

- `PracticeHistoryReadResult` and append results expose `hasStoredValue`: a successful raw `null` is false, every successful raw string is true, and a `getItem()` exception is false rather than a fabricated known value. Store reset availability survives load/append failures and only resets after a successful clear; failed remove retains the existing records and marker.
- `finishedAtMs !== null` is the persistence boundary. The store builds history metrics with `calculatePracticeMetricsFromAttempts()`, appends once per run before the 700 ms feedback completes, and `stop()` preserves that idempotent persistence before dropping a settled session. Public results remain gated to `exercise_completed`.
- The view has separate audio-only and full release paths. Settlement immediately detaches/closes microphone and WebSocket while the 100 ms tick runs through 700 ms; duration is frozen, controls show disabled `正在结算...`, and explicit-close error/close callbacks are ignored by object identity.
- Connecting exposes `取消连接`. Cancellation invalidates the lifecycle and detaches resources without calling `store.stop()`, so an earlier completed result survives a cancelled retry. Late permission grants stop their acquired stream and old microphone/socket callbacks cannot affect a new run.
- The 100 ms status container is no longer live. Only the phase heading and low-frequency feedback use polite live regions.

## Verification

| Command | Fresh result |
| --- | --- |
| `npm test -- src/practice/history.test.ts src/stores/practice.test.ts src/views/Practice.test.ts` | 3 files, 43/43 passed |
| `npm test` | 14 files, 130/130 passed |
| `npm run test:coverage` | 14 files, 130/130 passed; Statements/Lines 92.69%, Branches 88.14%, Functions 91.22%; Practice.vue Statements/Lines 99.70%, Branches 91.36%, Functions 93.75% |
| `npm run build` | passed; `Practice-e5b76496.js` 24.47 kB (gzip 8.70 kB); `index-9e2c8bb3.js` 1066.15 kB (gzip 353.01 kB) retains the Vite >500 kB warning |
| `$env:PYTHONPATH='.'; python -m pytest -q` in Backend | 580 passed, 6 warnings in 45.35 s |
| `git diff --check` | passed after documentation synchronization |

The frontend commands also report the pre-existing npm new-major notice. Backend warnings are the known Starlette/httpx, Paramiko TripleDES/Blowfish, and librosa short-fixture warnings.

## Files changed

- `Frontend/src/practice/history.ts`, `history.test.ts`
- `Frontend/src/stores/practice.ts`, `practice.test.ts`
- `Frontend/src/views/Practice.vue`, `Practice.test.ts`
- `README.md`, `PROJECT_PLAN.md`, `docs/IMPLEMENTATION_GUIDE.md`
- `docs/acceptance/STAGE5_CHORD_PRACTICE_ACCEPTANCE.md`
- This report

## Self-review

- Final settlement keeps the timer alive through 699 ms, changes phase at 700 ms, prevents start/stop during the feedback, freezes displayed duration, persists one record, and immediately releases audio.
- Explicit final-release `onError` and `onClose` callbacks are source-isolated; active normal stop/fail still drops uncompleted sessions.
- Pending microphone cancel stops a late resolved stream; pending socket cancel settles close; cancellation followed by restart isolates old callbacks.
- Final-feedback unmount clears session/tick while a remount reloads its already-persisted history. Corrupt and unknown localStorage payloads can be cleared, after which a new completed run persists normally.

## Remaining concerns

- Real Chrome/Edge, actual microphone permission/cancellation timing, real WebSocket close behavior, and real C→G→Am→F audio remain **PENDING** manual verification. jsdom/fake timers do not prove device or browser behavior.
- The existing large main bundle warning remains. Stage 4 failed evidence remains unchanged: Iowa accuracy `0.4848` and MAE `11.30 cents`, GuitarSet cross-player Macro-F1 `0.6102`, and first stable P95 `656.0 ms` versus the 500 ms target.

## Final review addendum: click-driven final skip

- **RED:** `npm test -- src/views/Practice.test.ts` was run after adding a final-target skip test that does not advance fake time before its assertions. It failed `1/27`: the click had already persisted the record but `socket.close()` had been called `0` times, proving that `skip()` had not entered the post-settlement audio-release path.
- **GREEN:** `skip()` now invokes the same `handlePracticeUpdate()` used by tick and recognition. The focused view suite passed `27/27`; the new test proves, in the click event turn, one history record, one socket close, microphone stop invocation, final `current_chord_completed`, the terminal feedback copy, old error/close isolation, an active tick through 699 ms, and `exercise_completed`/result at 700 ms.
- **Fresh final evidence:** frontend full `14` files and `131/131` passed; coverage Statements/Lines `92.71%`, Branches `88.26%`, Functions `91.27%`, Practice.vue `99.70%`/`92.02%`/`94.11%`; build passed with `Practice-44756575.js` `24.43 kB` (gzip `8.70 kB`) and `index-dcec88f8.js` `1066.15 kB` (gzip `353.01 kB`), retaining the >500 kB warning; Backend `580 passed, 6 warnings` in `40.29 s`.
- **Documentation/self-review:** README, PROJECT_PLAN, IMPLEMENTATION_GUIDE and the ten-heading Stage 5 acceptance report now use `131` and the final coverage/chunk values; the acceptance browser/audio rows remain **PENDING**. `currentFeedback` now says `练习已完成，正在生成结果。` whenever `finishedAtMs !== null`, preventing a final target from promising a nonexistent next target.
- **Final documentation consistency:** corrected the acceptance narrative's stale main bundle hash from `index-87a477cf.js` to the verified final `index-dcec88f8.js`; the target documentation no longer contains the stale hash.
