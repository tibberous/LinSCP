# Handbook Application Notes for C++ Projects

This repo now carries a C++ interpretation of the uploaded TrioDesktop/FlatLine
codebot handbook. The handbook is mostly written for Python projects, but the
usable ideas translate well to native C++ when they are treated as engineering
controls instead of language syntax rules.

## Project 1: LinSCP

Applied directly in this pass:

- Keep one obvious root command: `./build.sh` and `make` remain at repo root.
- Keep AST-first discipline: `make ast` remains the first validation gate.
- Keep a flight-recorder log: `debug.log` remains the root diagnostic sink.
- Keep SQLite/config profile visibility: `config.ini` and `linscp.sqlite3`
  remain visible in the portable test profile.
- Remove confusing release diary clutter: `PORTING_PASS*_STATUS.txt` files are
  removed from the source handoff.
- Add a C++ command-level handbook audit: `./linscp handbook-audit --strict`.
- Keep honest caveats: live SSH/SFTP and native Windows registry import are not
  claimed unless actually proven.

## Project 2 Pattern: OpenShot / libopenshot-style C++ Builds

No OpenShot/libopenshot source tree is staged in this repo, so no second C++
repo was edited here. The handbook still maps cleanly to that kind of project:

- Use CMake/Ninja or Make with `compile_commands.json` where possible.
- Run Clang AST/compile probes before surgery.
- Keep dependency manifests for ffmpeg/Qt/libopenshot/libzmq/etc.
- Log every configure/build/package phase with exact commands and exit codes.
- Do not hide failed subprocesses or swallowed exceptions.
- Package only clean artifacts; exclude build/cache folders and nested zips.
- Keep installer/runtime dependency separation explicit.

## Usefulness Grade

Grade: **A-** for Trent-style codebot work.

Why it scores high:

- It matches the workflow this project actually needs: AST first, trace all
  runtime failures, one canonical working tree, zip verification, and honest
  caveats.
- It correctly emphasizes logs, reproducible commands, build evidence, database
  mutation verification, and GUI fault surfaces.
- It is practical enough to turn into checks, not just philosophy.

Why it is not a perfect A:

- Several chapters are Python/Qt/PySide-specific and need translation for C++.
- It does not natively cover CMake, compile databases, RAII, sanitizers,
  thread/process ownership, ABI/runtime packaging, or static analysis tools like
  clang-tidy/cppcheck deeply enough.
- It has some project-specific advice that should not be blindly copied into
  every C++ app.

## C++ Translation Rules

Python handbook idea -> C++ equivalent:

- `python -m py_compile` -> `g++`/`clang++` compile and AST parse.
- Python AST scanner -> Clang AST / compile database / grep inventory.
- `try/except` logging -> top-level `try/catch`, child process logging, and
  signal/fault handlers where safe.
- SQLite mutation checks -> checked `sqlite3_exec`/prepared statement results,
  busy timeout, retries, row counts, and schema metadata.
- Qt/PySide fault surfaces -> GUI modal + `debug.log` + child process exit rows.
- Zip handoff rule -> flat root archive with `Makefile`, `build.sh`, no cache,
  no nested old zips, and verified changed files.

## New Audit Command

Run:

```bash
./linscp handbook-audit --strict
```

It checks whether the repo follows the handbook-derived C++ handoff rules:

- root `Makefile` and `build.sh`
- AST path/snapshot
- debug flight recorder
- DB/config profile
- GUI launcher/fault surface
- no `PORTING_PASS*_STATUS.txt` files
- no Python cache files
- C++ source/header inventory
- tests present
- this handbook application document

## Pass 213: Chapter Guidance Applied to the Codebase

This pass moved the handbook from documentation into an executable detector.
The Python handbook chapters about AST-first work, no hidden failure, clean
handoffs, database discipline, tracing, and verification are now enforced by
`tools/handbook_cpp_detector.py` and the `make handbook-detector` target.

Concrete C++ project mappings now checked automatically:

- Root handoff shape: `Makefile` and `build.sh` must remain in the root.
- AST path: `scripts/run-clang-ast.sh` must exist.
- Flight recorder: `DebugLog.h` and root `debug.log` are checked.
- Database boundary: raw `sqlite3_open` / `sqlite3_exec` outside
  `SessionStore.cpp` is flagged.
- SQLite resilience: `sqlite3_busy_timeout` and busy retry trace are checked.
- WinSCP import tracing: core WinSCP trace tokens are checked.
- GUI tracing: session/import/render trace tokens in `linscp-gui` are checked.
- Clean handoff: `PORTING_PASS*_STATUS.txt`, nested zips, pycache, and build
  artifacts are flagged.
- Tests and C++ inventory: source, headers, and `tests/` must remain present.

Run the handbook controls with:

```bash
make handbook-detector
make handbook-audit
```

`make handbook-audit` now depends on `make handbook-detector`, so a future
handoff cannot accidentally skip the executable handbook checks.


## Pass 214: Default Test Session Persistence

The GUI must not boot into a fake Demo session when a real seeded test session is present. LinSCP now defaults the visible session fields and startup chooser to `vps`, keeps `vps` in the portable `config.ini`/SQLite profile, and leaves Demo only in dry-run self-test examples.
