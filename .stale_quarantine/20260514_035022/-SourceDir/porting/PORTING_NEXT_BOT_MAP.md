# Next bot map after pass 161

## Do not do

- Do not port more WinSCP source from `/porting/source`; it is empty by design.
- Do not reintroduce PuTTY, FileZilla, VCL, Windows installer, registry, shell-extension, or resource-table code.

## Do next

- Prove live SSH/SFTP operations against a real server.
- Harden GUI workflows around saved sessions, queue, sync, and import.
- Write native LinSCP help/release docs from the implemented command surface.


Pass 161 update: native `porting-audit --strict` now verifies the zero-source state, and historical PORTING_PASS*.txt files were consolidated into `porting-notes/HISTORICAL_PASS_STATUS_LOG.txt`.


## Pass 163

Added live-test-script/live-smoke-script. It generates a dry-run shell script for live proof without reintroducing any upstream porting source. /porting/source remains 0 files / 0 lines.


Pass 164: added live-test-report/live-smoke-report to summarize captured live-smoke logs, count missing smoke steps, and separate dry-run from real-run proof.

Pass 165: live-test-bundle creates the self-contained live-smoke directory used to run and report real connection proof.

## Pass 166
Use `./linscp live-test-env TARGET --write build/linscp-live.env` before running live smoke bundles. It creates a reviewable shell environment template and warns about missing auth material or unsafe embedded URL passwords.

Pass 167: LinSCP post-port hardening added live-test-checklist; /porting/source remains retired at 0 files / 0 lines.
Pass 168 note: source porting remains complete; new live-test-status command summarizes real live-proof readiness and next commands.
