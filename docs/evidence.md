# A–F evidence ledger — development checkpoint

Status: PARTIAL, no release authorization. No subcampaign is promoted to full PASS merely by implementation presence. All gates in the master handoff remain authoritative.

## Observed executions

| Revision | Scope | Observed outcome |
|---|---|---|
| 1e6103efca3ef291b73f0cc3a0ba6572d87baa6b | [Core](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47289114494) | PASS |
| 3896ce5838833bf3376c5a8b10606fbe8c3e317f | [Initial state store](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47289385855) | FAIL; superseded by repair |
| 70c43daecb566e3b26641050c66b58805660fbc0 | [Repair](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47289460601) | PASS; approved profile validation, timeout and cancellation semantics repaired |
| 200aba511c7cd79753926f926619a6edbe4f83f3 | [DAG](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47289649584) | PASS |
| e40244af9279276a0013bb5f3d5153532c361649 | [TLS](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47289942070) | PASS |
| a1cc99355b5127328d1400224131b43d1e63a508 | [Worker portability](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47290699321) | PASS; Windows and Ubuntu, Python 3.11, two real worker processes |
| 0857f08225d738cd71e014e04178c7c17d7b2794 | [Backup core](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47290965574) | PASS |
| 396f1bfcb5e938bdaa25764af6a78e6d96482609 | [Browser provision](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47291400486) | FAIL before browser test; Ubuntu 26.04 unsupported by pinned Playwright |
| 2aeebd9ae7286883420759a65bea790056f6d0a5 | [Browser](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47291504030) | PASS on Ubuntu 24.04; five screenshots uploaded as artifact 15820091891; manual visual inspection not performed |
| c9bda0fb3cd68fc851d20a9dd1941710718393a9 | [Render first attempt](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47291738403) | FAIL; route and glyph defects identified, repaired in next revision; further failures not ruled out |
| a8c91e9295f09956f3fdb622a69e6179b071e030 | [Core repair](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47291813681) | PASS; 33 tests passed in 3.59s, doctor and compute-local executed |
| a8c91e9295f09956f3fdb622a69e6179b071e030 | [Browser rerun](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47291806780), [render](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47291806409) | In progress at ledger creation; re-query actual conclusions |

Commands: pip install -e '.[test]'; python -m pytest -q; aethergrid doctor; aethergrid compute-local examples/pi-job.json. Worker targeted: python -m pytest -q tests/test_runner.py tests/test_workers_e2e.py tests/test_tls_api.py. Browser targeted: python tests/browser_smoke.py. Render targeted: python tests/render_smoke.py. No fabricated performance measurements.

## Gate-by-gate remaining obligations

| Gate | State | Implemented evidence / exact missing obligations |
|---|---|---|
| A1 | PARTIAL | Strict contracts and doctor; full manifest schema, migration version policy, dependency lock, Python 3.12 installed verification and all malformed-size cases. |
| A2 | PARTIAL | SQLite transactions, idempotency, events and dependency propagation tested; independent transition model and injected rollback at every boundary missing. |
| A3 | PARTIAL | Concurrent claims and priority/compatibility tested; large-job hold, complete blocked reasons, finite drain oracle, profile fingerprint and measured latency missing. |
| A4 | PARTIAL | Exact expiry, stale receipt, timeout, cancellation race tested; live/restart clock fault suite, bounded retry classification, full cancellation and reconciliation evidence missing. |
| A5 | PARTIAL | Atomic DAG and HTTP service tested; immutable upstream artifact inputs, OpenAPI lock, dependency failure and atomic rollback fault matrix missing. |
| B1 | PARTIAL | Real inventory and caps; physical core/RAM telemetry in worker API, profile fingerprints, malformed sensor tests and recorded hardware evidence missing. |
| B2 | PARTIAL | Verified HTTPS, pin, one-time enrollment, roles, revocation, session/CSRF tests; wrong SAN, expired token, cross-worker tests, token rate bounds, Windows ACL and secret-log audit missing. |
| B3 | PARTIAL | Actual owned children and watchdog on Windows/Ubuntu; grandchild tests, restart-safe process identity, bounded logs, profile fingerprints and explicit containment capability evidence missing. |
| B4 | PARTIAL | Two worker process success; real network interruption, worker kill, lost acknowledgments, boot/session reconciliation and duplicate-config protection missing. |
| B5 | PARTIAL | Drain/resume/revoke and scripts; fresh Windows/Ubuntu install, space/Unicode paths, graceful service stop and restart/reconciliation gates missing. |
| C1 | PARTIAL | Bounded small blob CAS, hash and scoped output publication; streaming input/output, expected digest/size protocol, aggregate quota, reparse tests, interrupted writes and ENOSPC injection missing. |
| C2 | PARTIAL | Pi and grid kernels, independent pi oracle and partition tests; file transformation profile, complete versioned manifests and cross-platform known vectors missing. |
| C3 | PARTIAL | Partition/reducer CLI and workflow reuse; durable canonical experiment manifest, reducer-as-job, exact stable shard IDs, CSV, independent one-versus-two replay and crash reuse proof missing. |
| C4 | PARTIAL | Consistent snapshot and restored digest tests, fresh trust; detailed provenance, staged blob cleanup/GC dry run, durable backup finalization and interruption injection missing. |
| C5 | PARTIAL | Real CLI and HTTPS client; full typed SDK parity, clone/log commands, complete black-box installed package tests and retry policy missing. |
| D1 | PARTIAL | Real browser login/logout, session and CSRF tests; complete keyboard/accessibility, manual inspection and broader negative tests missing. |
| D2 | PARTIAL | Actual node list and overview; complete inventory/telemetry, topology SVG, enrollment UI, stale/error/disconnect browser tests and charts missing. |
| D3 | PARTIAL | Real job and artifact detail/download; filtering/pagination, log tail, retry/cancel browser race, clone and XSS tests missing. |
| D4 | PARTIAL | Real pi workflow composer; full DAG/typed preview, compatibility warnings, result summaries and CSV/export, failed dependency UI missing. |
| D5 | PARTIAL | Five actual screenshot artifacts at prior SHA, local assets, responsive mobile test and controls; manual visual review, failed/retried screenshot, full live browser actions, bounded history and dark/light contrast verification missing. |
| E1 | PARTIAL | Deterministic 720p frame range and partition tests; cancellation/partial output tests and same-profile cross-platform frame evidence missing. |
| E2 | PARTIAL | Fixed FFmpeg assembly with decoded index oracle; actual successful 10-second MP4 evidence pending, reducer-as-job and complete cross-platform validation missing. |
| E3 | OPEN | Versioned approved local adapter SDK and executable fixture; eight illustrative external manifests; no sibling integrations claimed. |
| E4 | PARTIAL | Real two-process scientific run; overlapping interval measurements, one/two-worker equivalence benchmarks, failure/retry demonstration and render gate pending. Physical LAN operator run unverified. |
| E5 | PARTIAL | Install scripts, examples and runbook; clean built-package walkthrough, offline evidence, actual sample media artifact and reproducibility manifest missing. |
| F1 | OPEN | Independent lifecycle reference model, bounded enumeration, fault sequences and preserved counterexamples. |
| F2 | OPEN | Full real HTTP adversarial and fault matrix; independent review and security closure. |
| F3 | OPEN | 1/2/4 process, 100/1k/10k queue benchmark distributions and measured RSS/disk/throughput. |
| F4 | OPEN | Complete final Windows/Ubuntu Python 3.11/3.12 matrix, lint/type checks, browser and FFmpeg, package installation, machine-readable evidence. |
| F5 | OPEN | Release candidate, exact SHA, built wheel/sdist smoke, license owner decision, complete docs and evidence, no merge until approved and verified. |

All V01–V17 acceptance obligations are still subject to the master specification; V16 physical LAN and V17 optional hardware have not been verified. GPU execution not implemented and not required for CPU-first A–F. No G–L work.

## Continuation order

First reconcile latest CI and fix actual render/browser failures. Then prioritize A/B safety and lifecycle closure (boot/session ownership, resource quota and monotonic authority, cross-worker authorization, fault tests), C storage/reducer/provenance, D usability, E adapters/operational tutorials, F independent model and final matrix. Do not start G–L. Do not merge this draft until hard gates close.
