# LinSCP Porting Reference

The WinSCP source reference is fully retired as of pass 159 and confirmed through pass 163.

Use `/linscp` as the only real codebase. `/porting` now exists only for history, summaries, provenance, and guardrails.

Current next task class: live runtime proof. Start with:

```bash
./linscp live-test-doctor
./linscp live-test-doctor sftp://user@example.com/tmp --strict
```

Then follow the emitted dry-run smoke plan and remove `--dry-run` only when using a real test account.


## Pass 163

Added live-test-script/live-smoke-script. It generates a dry-run shell script for live proof without reintroducing any upstream porting source. /porting/source remains 0 files / 0 lines.


Pass 164: added live-test-report/live-smoke-report to summarize captured live-smoke logs, count missing smoke steps, and separate dry-run from real-run proof.

Pass 165: live-test-bundle creates the self-contained live-smoke directory used to run and report real connection proof.

Pass 167: LinSCP post-port hardening added live-test-checklist; /porting/source remains retired at 0 files / 0 lines.
Pass 168 note: source porting remains complete; new live-test-status command summarizes real live-proof readiness and next commands.
