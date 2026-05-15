# WinSCP cleaned porting reference for LinSCP

This is a trimmed behavior/reference tree for LinSCP. It is intentionally not a full WinSCP source checkout.

Read `porting_guide.txt` before using this tree.

Useful areas: script commands, saved sessions, queue behavior, copy/mask/sync behavior, selected GUI flow references, and English help/resource text.

Do not port PuTTY, FileZilla, Windows installers, shell extensions, bundled libraries, or C++Builder scaffolding.


Pass 161 update: native `porting-audit --strict` now verifies the zero-source state, and historical PORTING_PASS*.txt files were consolidated into `porting-notes/HISTORICAL_PASS_STATUS_LOG.txt`.

Pass 165: live-test-bundle creates the self-contained live-smoke directory used to run and report real connection proof.

Pass 167: LinSCP post-port hardening added live-test-checklist; /porting/source remains retired at 0 files / 0 lines.
