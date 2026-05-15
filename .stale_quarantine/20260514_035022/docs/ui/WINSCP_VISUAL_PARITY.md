# WinSCP visual parity status

Pass 203 is the current visual-parity pass.

Implemented in this pass:

- Fixed the generated icon scaling bug from pass 202. The GUI now scales the actual icon artwork instead of creating a larger blank image with a tiny 16px glyph in the corner.
- Toolbar buttons now use larger WinSCP-style 24px glyphs.
- Remote Large Icons view uses 48px file/folder artwork.
- Remote Small Icons, List, and Details view modes are now implemented.
- A View selector now sits immediately beside the settings/preferences button, matching the WinSCP control placement that was missing from the LinSCP shell.
- The View menu also exposes Large Icons, Small Icons, List, and Details.
- Single-clicking a file now selects/highlights it and does not behave like a directory refresh.
- Double-clicking a directory still enters it; double-clicking a file is kept non-destructive until the WinSCP-style edit/download preference is wired.
- Details view uses a native Treeview so selection highlighting works consistently.
- Startup profile/session/bookmark loading is staggered to avoid first-paint SQLite lock races.

Previously implemented:

- Login goes straight to the WinSCP-style remote Explorer workflow.
- Dry run is no longer the default for GUI Login/Open; real listing is attempted unless the user explicitly enables Dry run.
- Startup no longer lists the demo URL before Login.
- Remote directory rows are normalized with POSIX path rules so clicking `/home` replaces the remote path and refreshes `/home` instead of appending `/home/home`.
- Connection/list failures clear stale rows and show a status row instead of leaving stale fake entries.
- Harmless launcher/assets placeholder errors are logged and suppressed by the GUI callback handler.

Still open:

- Pixel-perfect screenshots against actual WinSCP in the user's VM.
- More exact VCL toolbar spacing and icon artwork.
- Real SSH/SFTP connect/list/upload/download proof against the user's server.
