# AetherGrid

**Local-first CPU computation, scientific workflows and distributed rendering.**

> Development candidate 0.1.0 — A–F partial. Not a verified v1.0 release. Do not deploy on an untrusted network. See [acceptance ledger](docs/evidence.md).

AetherGrid coordinates explicitly enrolled computers, scheduling only approved pure workloads. It uses SQLite for authoritative job state and a content-addressed store for accepted outputs. A worker may compute more than once after lease loss; only a current generation can publish a terminal result.

```mermaid
flowchart LR
  O[Operator CLI / browser] -->|Verified HTTPS| C[Coordinator]
  C --> D[(SQLite WAL)]
  C --> A[(SHA-256 artifacts)]
  W1[Ubuntu worker] -->|TLS pull| C
  W2[Windows worker] -->|TLS pull| C
  W1 --> P1[Owned child process]
  W2 --> P2[Windows Job Object]
```

## Current working surfaces

- Six built-in approved profiles: indexed Monte Carlo, grid search, frame rendering, binary transformation, exact-rational pi reduction and worker-side verified MP4 assembly (requires local FFmpeg).
- Immutable input imports, upstream dependencies, durable canonical scientific experiments and verified result provenance.
- Operator Python SDK, separately installable explicitly approved external fixture, experiment CSV output and rendering CLI.
- Atomic workflows, transactional reservations, generation fencing and bounded retry.
- Private CA, server certificate pinning, one-time pairing and scoped worker credentials.
- Real child processes, CPU/memory/scratch admission and local lease watchdog.
- Operator CLI, browser login, live telemetry, SVG topology/DAG, job filtering, clone/cancel, bounded attempt logs and verified artifact downloads.
- Snapshot/restore with new trust credentials, startup integrity checks and explicit retention-aware CAS collection.
- CPU frame range fixture and validated FFmpeg assembly; actual distributed video evidence passed at 4c1ca01.

## Evidence

- [33-test core run](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47291813681) at a8c91e9295f09956f3fdb622a69e6179b071e030.
- [Windows and Ubuntu worker integration](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47290699321) at a1cc99355b5127328d1400224131b43d1e63a508.
- [Real browser screenshots](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47291504030) at 2aeebd9ae7286883420759a65bea790056f6d0a5 (artifact: real-dashboard-screenshots).
- [Successful distributed MP4 workflow](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47292977848) and [browser rerun](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47292977907).
- [Draft PR #1](https://github.com/SaridakisStamatisChristos/AetherGrid/pull/1).

These are process-level distributed tests on CI hosts, not physical-LAN deployment evidence. Earlier runs do not certify later revisions.

## Development install

Clone the implementation branch. Python 3.11 or 3.12 is the declared support target. All four clean installed-package OS/Python combinations passed at `00830ebf`; subsequent changes require qualification at their own revision.

Ubuntu:
```sh
bash scripts/install.sh
source .venv/bin/activate
aethergrid doctor
aethergrid compute-local examples/pi-job.json
```

Windows PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
.\.venv\Scripts\Activate.ps1
aethergrid doctor
aethergrid compute-local examples/pi-job.json
```

Use [operator runbook](docs/operations.md) for a loopback development run. See the current qualification ledger and remaining acceptance requirements before any deployment or v1.0 release.

## Boundaries

No arbitrary remote shell, uploaded executable execution, automatic discovery or remote installation. No hostile-code sandbox, GPU support, exactly-once computation or verified physical-LAN claim. Do not expose this development candidate to public networks. G–L remain untouched.

Closure I adds per-process worker sessions, clone fencing, operator reconciliation, storage and queue quotas, retention-aware GC and fault tests. See the acceptance ledger for exact evidence and remaining gaps.

Closure II introduces immutable inputs, a real distributed reducer, durable experiment manifests and a Python operator SDK. See [adapter contracts](docs/adapters.md) and [updated runbook](docs/operations.md). Actual sibling integration is future work.

## Integrated qualification checkpoint

- [Six-job release matrix](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47302816410) passed at `00830ebf` (Ubuntu and Windows, Python 3.11/3.12, browser/render and capacity).
- [301-test core](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47303298164), [worker portability](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47303286598) and [browser controls](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47303286467) passed at `aba30bda`.
- [Measured capacity benchmark](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47301479170) at `22cf4d43`: 100/1,000/10,000 queue sizes, first 100 claims per size; six real scientific runs with 1/2/4 workers and matching independent exact oracle. Not a LAN benchmark or universal speedup claim.
- [Original handoff](docs/master-handoff.md), [current acceptance ledger](docs/evidence.md), [OpenAPI document](src/aethergrid/openapi.json).

Full release qualification is rerun for the consolidated revision. No release, license selection or merge is implied by green CI. Manual visual review, independent assurance, deployment evidence and the remaining specification gaps are explicitly tracked.

## Closure implementation update

The worker-side MP4 assembly is a real DAG reducer. [Actual rendered video and manifest](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47305779338) at `917f6fee` demonstrate ten frame ranges followed by an accepted assembly receipt. The updated SDK verifies decoded output before publishing locally. New runtime protection includes bounded native output drain, replay of lost unstarted offers, SQLite page/retained-job/log limits, positive cleanup proof, full operator response schemas and CLI workflow/artifact inspection. See [final acceptance checklist](docs/release-checklist.md) and [adversarial review](docs/adversarial-review.md). Prior evidence is revision-specific; final consolidated qualification is required.
