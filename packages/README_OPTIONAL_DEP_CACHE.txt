CutiePy lean handoff intentionally excludes packaged pip caches and wheelhouse files.

Reason: these are rebuildable dependency artifacts and made the ChatGPT handoff huge.
start.py should install/check dependencies through the normal dependency lifecycle instead of requiring cached wheels inside every zip.
