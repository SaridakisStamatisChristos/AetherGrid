# Adversarial review — closure IV–V

Scope: approved local workloads, trusted operator accounts and worker installations, hostile/accidental LAN clients; no hostile-code sandbox or Byzantine assurance. This is a separate falsification pass by the implementing assistant, not a third-party security certification.

| Invariant | Challenge / evidence |
|---|---|
| A2/A4 terminal result unique | Independent bounded reference model; concurrent identical submit, diamond DAG, concurrent cancel/complete in test_final_faults.py; database refs and reservations asserted. |
| B2/B4 scoped owner and lease | test_worker_sessions.py, test_release_faults.py: clone, revoked/foreign credentials, wrong SAN, expired token, actual dropped claim/start/complete replies. A replay returns same unstarted offer, never extends deadline. |
| B3 bounded owned processes | Native pipe flood fixture sends over 600000 bytes, retained 4096; grandchild tests; Windows accounting-zero race observed in 47304831598 and explicit primary handle wait repaired in 683881ac. No unrelated process targeted. |
| B3/B4 uncertain orphan | Positive cleanup proof only permits automatic local journal clearance; uncertain descendants require supervised confirmation. PID identity absence alone insufficient. |
| C1/C4 storage integrity | Wrong digest/truncation, symlink/junction, ENOSPC injection, startup scrub, GC retention recheck, backup interruption and restored input tests; full quota tests verify active terminal transition can proceed despite logical log/admission exhaustion. |
| C5 operator protocol | Black-box installed CLI submit/wait/download/cancel, actual TLS structural response validation, digest verification, no token in observed CLI output. |
| D1-D5 visual trust | Actual eight screenshot images retrieved and reviewed from run 47305335542 / artifact 15826975631; mobile topology text and verbose manifest found to be usability issues. Revision d8aab6fa collapses raw provenance and provides mobile node summary, contrast tests and keyboard login. Later revision adds keyboard-focusable scrolling tables. Automated tests complement human visual review. |
| E1/E2 render publication | Real worker-side assembly at 917f6fee, run 47305779338 / artifact 15826951464; final decoded order oracle; additional canceled staged frame rejection test. |
| F3 capacity | Actual 1/2/4 process workloads and 100/1k/10k queue samples; report only observed hardware/latency/results, not general speedup or physical LAN. |

## Residual limitations

- SQLite page cap excludes transient WAL/temp/backup files and cannot guarantee completion on a physically full disk. Admission headroom is a conservative estimate, not formal capacity reservation of every future SQL page. Log limit rejects new log capture rather than dropping accepted results. Monitor filesystem and use offline backup/restore.
- Native process containment applies to owned process groups/Windows Job Objects; detached Linux descendants outside a group are not guaranteed confined. A compromised trusted profile can lie. Windows handle wait and Linux parent-death handling are tested in the supported cases, not a proof for arbitrary native code.
- FFmpeg binary versions are installed locally; fixed allowed options and decoded checks do not imply arbitrary bitwise parity. The fixture has 120 frames, 720p, 12fps, output limited to 1 MiB. Physical LAN and optional hardware have not been tested here.
- Structural OpenAPI checks exercise representative real responses, not exhaustive validation of every cross-field semantic or every response. Historical receipts may lack additive timing fields. Bounded lifecycle/race tests are not mathematical proofs.
- Independent human/third-party security audit and physical machine acceptance remain unverified. No license grant or release publication decision made.
