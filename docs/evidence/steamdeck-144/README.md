# Issue 144 local validation

Captured on a Linux development machine using synthetic journals and isolated
settings, data, credentials, browser profiles and ports. These are not Steam Deck
hardware or physical phone results. Screenshots carry that label visibly.

- Full Python suite: 911 tests run, 2 skipped, no failures. [Output](full-suite.txt).
- Final installer suite with `ELITELAB_TEST_SYSTEMD=1`: 22 tests passed, including
  a temporary real Linux systemd user service. [Output](installer-service.txt).
  This final run also includes the uninstall data-protection test added after the full run.
- Package validation: 3 archive/checksum tests passed. [Output](package-unit.txt).
- The exact bundled-runtime archive passed real install/update, failed-release
  rollback, token and browser-session revocation, removal of the extracted download,
  restart and player-data retention. [Output](package-smoke.txt).
- `node tests/connection.mjs`: idle connection, silent timeout, foreground
  return, disconnect and reconnect checks passed.
- `node tests/steamdeck-browser.mjs`: phone login/rejection, HttpOnly session,
  live synthetic journal updates, actual SSE heartbeat, silent outage, resume,
  process restart and session re-login passed. [Result](browser-result.txt) and
  [underlying server output](browser-server.txt).
  The log includes an expected rejected EDSM coordinate request because this
  fixture deliberately runs with `ELITELAB_OFFLINE=1`.
- `desktop-file-validate` and `systemd-analyze --user verify` passed on generated
  entries with spaces, ampersand, percent and dollar characters in the home path.
  The latter also reported an unrelated host spice-vdagent unit warning.
- Targets browser regression: reproduced the CI null-click failure by delaying
  the HTTP response while SSE delivered state first. Waiting for the rendered
  result passed with the same delay. [Output](targets-browser.txt).
- Shell and JavaScript syntax checks and `git diff --check` passed.

The real service check used a unique `elitelab-deck-fixture-*.service` and removed
it afterward. It exercised startup, Settings restart exit 75, SIGKILL recovery
and stop. Unit-level update/rollback tests use a fake user manager; the archive smoke also
exercises update and failed-release rollback with a real isolated user service. The browser's
silent-outage check pauses only its fixture server with SIGSTOP; it does not
validate SteamOS suspend or power management.

| Evidence | Image |
| --- | --- |
| Phone-size sign-in | [phone-login.png](phone-login.png) |
| Connected, after a synthetic jump | [phone-live.png](phone-live.png) |
| Silent outage, cached values marked stale | [phone-stale.png](phone-stale.png) |
| Desktop after recovery and re-login | [desktop-recovered.png](desktop-recovered.png) |

Recovery checks cover Ctrl+C, SIGKILL during installation, injected ENOSPC writes,
partial-rollback retry, concurrent controls and corrupt settings. These do not
establish resilience to physical power loss or filesystem corruption.

Actual Steam Deck checks remain unrun: stock SteamOS/runtime installation,
SD-card/live game journals, Gaming Mode, mode transitions, boot, suspend/resume,
physical phone access, desktop clipboard integration and updates with real saved
plans. See the [installation guide](../../STEAM-DECK.md#validation-record).
