pass175: ship-proof-bundle added; source port remains complete; final live SSH/SFTP + GUI proof can now be generated as one folder.
pass174: gui-proof-script and linscp-gui --smoke added; source port remains complete; final ship gate can now consume GUI smoke logs plus live SSH/SFTP proof logs.
pass172: finish-line-audit added; source porting is finished; ship blockers are live SSH/SFTP proof and clean GUI install/connect smoke.
LinSCP
======

Repository: https://github.com/tibberous/LinSCP
Project author: Trenton Tompkins <trenttompkins@gmail.com>
Author URL: https://trentontompkins.com
Project license metadata: MIT
Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking

LinSCP is a Linux-native WinSCP-style two-pane file-transfer client. The porting policy is to preserve user-facing workflow, session, script, and protocol behavior while using Linux-native OpenSSH and curl backends instead of carrying unrelated Windows engine internals.

Metadata/help commands:
  ./linscp about
  ./linscp --about
  ./linscp project-info
  ./linscp --help
  ./linscp -help
  ./linscp /?
  ./linscp --usage
  ./linscp man
  ./linscp --version
  ./linscp -version

GUI:
  ./linscp-gui

Storage:
  /etc/linscp/config.ini stores installed-system configuration.
  /var/lib/linscp/linscp.sqlite3 is the default installed-system SQLite database.

License note:
  LinSCP source files are MIT project-owned work product.

Pass 086: WinSCP-style CLI compatibility added for /script=FILE, /command, /log=FILE, /ini=FILE, and /privatekey=FILE. MIT provenance wording now says LinSCP source files are project-owned work product.

## Connection testing

LinSCP can now test a raw URL or saved session before a transfer:

```bash
./linscp connection-test sftp://user@example.com/var/www --dry-run
./linscp session-test Production --dry-run
./linscp connection-test s3://bucket/path --s3-region us-east-1
```

The test reports the parsed protocol, backend, host, dependency command, dry-run state, and probe output. Live tests use directory listing for SFTP/FTP/WebDAV/S3 and an SSH `pwd` probe for SCP-style sessions. The GUI exposes **Test URL** and **Test Saved** buttons in the session panel.

Pass 088: SSH terminal launching is available through remote-terminal URL and session-terminal NAME. Use --terminal, --terminal-emulator, --terminal-command, LINSCP_TERMINAL, or TERMINAL_EMULATOR to select the Linux terminal emulator.
Pass 089: WinSCP-style script parity polish. The script runner now handles pwd, lpwd, echo, help, stat/properties, synchronize/sync, option confirm, option transfer, and option reconnecttime. Script synchronize maps WinSCP remote/local/both directions and common -delete/-mirror/-preview/-filemask options into the existing LinSCP synchronize backend.
Pass 090: saved-site details and clone. session-info/site-info prints saved-site metadata and password-storage mode; site-clone/site-copy duplicates saved sessions while preserving sanitized URLs and DB Argon2 password hashes.

Pass 091: saved-site search/filter. session-search/site-search scans saved-session name, protocol, host, username, remote directory, URL, and source metadata; GUI Search Sites filters the saved-session combo box.
Pass 092: saved-site notes/tags. session-note/site-note and session-tags/site-tags store annotations in the SQLite settings layer; session-info displays them and session-search includes them. GUI has Note and Tags controls.
Pass 093: saved-site groups/folders. session-group/site-group/session-folder stores a group path in the SQLite settings layer; session-info displays it and session-search includes it. GUI has Group controls.

Pass 094: saved-site pins/favorites. session-pin/site-pin/session-favorite stores favorite/pinned state; session-list/info/search display it; GUI adds Pin/Favorite controls.
Pass 095: saved-site recents/last-used. session-touch and session-recent track/list recently used saved sites; open/test/terminal update last-used automatically; GUI adds Recent Sites.


Pass 096: added saved-site history lookup with `session-history NAME [LIMIT]` / `site-history, site-doctor`, plus GUI History action.

Pass 100: Added portable profile export/import for sessions, settings, bookmarks, and transfer queue entries. Plaintext passwords are intentionally not exported.

Pass 101: profile-doctor validates portable profile INI backups before restore.

Pass 102: profile-diff previews portable profile restore impact before import.

Pass 103: profile-snapshot creates a portable profile safety backup; profile-import can use --backup-before.


Pass 104: profile-import now supports --dry-run / --preview for no-write restore previews.

Pass 106: added queue-doctor / transfer-queue-doctor for validating SQLite transfer queue rows before running them. The GUI has Queue Doctor on the transfer queue controls.

Pass 108: added queue-prune / queue-clean with dry-run preview, finished/failed/cancelled state filters, optional older-than-days cleanup, and GUI Prune Queue support.


Pass 110: added queue-run preflight safety. `queue-run ID --preflight` and `queue-run --all --doctor` now run Queue Doctor first and abort before changing queue rows when validation fails. `--strict` makes warnings fail the preflight. The GUI exposes a Run Checked Queue action.

Pass 112: clean WinSCP-port repo pass. Removed leftover unrelated-engine/reference-scope wording, removed the unnecessary terminal compatibility alias, added PROVENANCE.md, and confirmed no upstream reference trees are shipped in this repo.

Pass 113: added in-place transfer queue editing. queue-edit ID|latest / queue-update can preview or update stored SQLite transfer queue rows without deleting/recreating them, including paths, state, flags, speed limit, checksum verification, and atomic upload settings. GUI has Edit Queue.

Pass 114: added queue requeue/reset support. queue-requeue ID|--all / queue-reset previews or resets failed, cancelled, done, skipped, or paused SQLite transfer rows back to queued, queued-dry-run, or paused. GUI has Requeue Queue.

Pass 115: added queue-import --dry-run / --preview so transfer queue INI imports can be reviewed without writing or clearing SQLite rows. GUI Import Queue can preview first.


Pass 116: added transfer queue repair. `queue-repair [ID|--all] [--dry-run|--strict]` normalizes stored queue rows, fixes common imported/stale metadata such as empty state/conflict policy, cancelled/canceled spelling, negative speed limits, and missing atomic suffixes, while refusing rows with unsafe required-field or protocol/direction problems. GUI Repair Queue was added.
Pass 117: added transfer queue planning. queue-plan ID|latest|--all [--dry-run|--runnable-only] prints the exact LinSCP transfer argv and shell-style command that queue-run would execute, including stored dry-run, recursive, conflict, speed-limit, checksum, atomic, SSH, and S3 handoff options. GUI Plan Queue was added so queued transfers can be reviewed before launch.
Pass 120: added filtered queue execution. `queue-run --matching QUERY` and `queue-run-search QUERY` run only runnable transfer-queue rows that match the same text fields used by `queue-search`, with optional `--limit`, `--dry-run`, and preflight doctor flags. GUI Run Matching Queue was added.
Pass 121: added duplicate queue cleanup. queue-dedupe / queue-deduplicate previews or removes duplicate SQLite transfer rows using the full stored transfer signature, with dry-run, state filters, and prefer priority/oldest/latest. GUI Dedupe Queue was added.

Pass 123: added bulk queue state filtering. queue-pause, queue-resume, queue-retry, and queue-cancel now accept --matching QUERY, --limit N, and --dry-run so operators can preview or apply state changes to only the matching transfer rows.

Pass 122: added selected queue export. queue-export-one ID|latest [PATH] / queue-export-selected writes one SQLite transfer queue row to a portable INI so a single transfer job can be shared, inspected, backed up, or re-imported without exporting the whole queue. GUI Export Selected Queue was added.

Pass 125: added priority-aware transfer queue run-order preview with `queue-order` / `queue-run-order` and fixed `queue-run --all` / `--matching` so it preserves SQLite priority order instead of resorting selected ids numerically. GUI Queue Order preview was added.

Pass 124: added transfer queue failure diagnostics and recovery planning. queue-failures [ID|latest|--all] [--limit N|--logs N] / queue-diagnostics reports failed queue rows, static likely-cause hints, matching recent DB log lines, and safe recovery commands for doctor, repair, plan, requeue, and checked rerun. GUI Queue Failure Diagnostics was added.

Pass 126: added real transfer queue reordering. SQLite transfer queue rows now have sort_order, queue-order and queue-run use priority DESC then sort order, and new commands include queue-move, queue-move-up, queue-move-down, queue-move-top, queue-move-bottom, plus --before / --after / --dry-run. GUI queue parsing now reads sort order, adds Move Up/Down/Top/Bottom buttons and menu entries, and supports internal drag-to-reorder for SQLite-backed queue rows. Queue export/import/profile paths preserve sort order.


Pass 167: added live-test-checklist / live-smoke-checklist to print or write a compact step-by-step Markdown checklist for dry-run and real live proof workflow.

Pass 177: added ship-proof-certificate / Proof Cert final gate for proof bundles. It combines folder audit, live proof, GUI proof, version/schema, and source-port audit into a certificate-state.
