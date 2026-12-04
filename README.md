<div align="center">

<img src="docs/readme-assets/banner.svg" alt="AetherGrid — local-first distributed computation" width="100%">

[![Qualification](https://img.shields.io/badge/A%E2%80%93F-6%2F6%20qualification%20jobs-13877d)](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47306803311)
![Python 3.11–3.12](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776ab)
![Windows / Ubuntu](https://img.shields.io/badge/OS-Windows%20%7C%20Ubuntu-4472a1)
![Local first](https://img.shields.io/badge/Execution-local%20first-147a72)
![Version](https://img.shields.io/badge/Version-0.1.0-64748b)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

**Turn authorized computers into a private computational laboratory.**

[Quick start](#quick-start) · [Architecture](#architecture) · [Dashboard](#dashboard) · [Workloads](#approved-workloads) · [Benchmarks](#measured-performance) · [Documentation](#documentation)

</div>

## What is AetherGrid?

AetherGrid is a local-first, CPU-capable distributed computing platform for explicitly enrolled Windows and Ubuntu machines. A central coordinator assigns approved workloads according to observed hardware capacity, persists their state in SQLite, and accepts only correctly fenced, verified artifact publications.

Use it to explore scientific experiments, deterministic parameter searches, immutable file processing and distributed rendering without depending on paid cloud compute or an external scheduler. Start with two worker processes on one computer, then evaluate an authorized private LAN using the supplied runbook.

**Status:** owner-approved A–F implementation merged into main. All six integrated qualification jobs passed at `7606c418`. Package version remains 0.1.0; this is not a certified v1.0 release or an independently audited security product.

## Architecture

<img src="docs/readme-assets/architecture.svg" alt="Operator, SQLite and CAS coordinator, and enrolled Ubuntu, Windows and FFmpeg workers" width="100%">

| Component | Responsibility |
|---|---|
| Coordinator | Durable job/DAG state, resource eligibility, priority aging, bounded holds, leases and generation fences |
| Worker | Explicit pairing, hardware reporting, pulling approved jobs, bounded owned process execution |
| Artifact store | Immutable content-addressed bytes, SHA-256 verification, dependency bindings and reference retention |
| Operator interfaces | Local web dashboard, CLI, Python SDK and versioned OpenAPI description |
| Recovery | Monotonic retry deadlines, expired lease quarantine, local journal, verified backup and restore |

Workers initiate authenticated HTTPS requests. The coordinator is the sole authority on accepted results. A job may compute more than once after lease loss; a stale generation cannot publish an accepted result. This is **not exactly-once computation**.

## Dashboard

The actual dashboard exposes queue state, enrolled workers, CPU/RAM samples, dependency DAGs, scientific results, cancellation, clone, scheduler controls, bounded logs, storage limits and artifact verification. It includes a responsive layout and light/dark themes.

<img src="docs/readme-assets/01-overview.png" alt="Real AetherGrid dashboard showing two enrolled workers and coordinator topology" width="100%">

| Worker inventory | Job diagnostics |
|---|---|
| ![Worker inventory](docs/readme-assets/02-nodes.png) | ![Job diagnostics](docs/readme-assets/04-job-detail.png) |

<details>
<summary>Scientific experiments, results, light theme and mobile views</summary>

![Experiment submission](docs/readme-assets/03-experiment-form.png)

![Verified scientific result and completed DAG](docs/readme-assets/06-experiment-result.png)

| Light theme | Responsive mobile view |
|---|---|
| <img src="docs/readme-assets/07-light.png" alt="Light theme" width="600"> | <img src="docs/readme-assets/05-mobile.png" alt="Mobile dashboard" width="220"> |

![Failed dependency inspection](docs/readme-assets/08-failed-dependency.png)

</details>

The screenshots in the [qualification media artifact](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47306803311#artifacts) were produced by the real browser integration test on the qualified build, not mocked UI designs. See [visual gallery](docs/visual-gallery.md) for all eight views.

## Approved workloads

<img src="docs/readme-assets/workflows.svg" alt="Parallel shards feeding a worker-executed reducer and a verified receipt" width="100%">

| Built-in profile | Workload |
|---|---|
| `monte_carlo_pi:1` | Indexed SHA-256 random draws and integer hit counts |
| `grid_search:1` | Deterministic integer-space search with stable tie-breaking |
| `file_transform:1` | Immutable byte input, ASCII uppercase or reversal |
| `pi_reduce:1` | Exact-rational reduction of accepted scientific shards |
| `render_frames:1` | Deterministic indexed PNG frame ranges |
| `render_assemble:1` | Worker-side verified MP4 assembly using local FFmpeg and ffprobe |

An additional separately installed, locally approved fixture adapter demonstrates the extension contract. It is not a generic remote plugin installer or a claim that other Aether applications are already integrated.

## Quick start

### 1. Install

Clone the main branch and use Python 3.11 or 3.12.

```bash
git clone https://github.com/SaridakisStamatisChristos/AetherGrid.git
cd AetherGrid
bash scripts/install.sh
source .venv/bin/activate
aethergrid doctor
aethergrid compute-local examples/pi-job.json
```

Windows PowerShell (from the cloned checkout):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
.\.venv\Scripts\Activate.ps1
aethergrid doctor
aethergrid compute-local examples/pi-job.json
```

The installers use pinned dependencies. For rendering, install trusted FFmpeg/ffprobe with libx264 locally on assembly-capable workers and the verifying operator machine. Core computation does not require FFmpeg.

### 2. Initialize the coordinator

In terminal 1, create a new empty data directory and start the loopback coordinator.

```sh
aethergrid coordinator init --data-dir grid-data
aethergrid coordinator serve --data-dir grid-data
```

Securely save the operator credential, CA path and server certificate fingerprint shown by initialization. Replace `PIN` in the examples with the independently verified fingerprint. Credentials are requested interactively unless `AETHERGRID_TOKEN` is set in the process environment. Never commit credentials or private keys.

### 3. Enroll a worker

In terminal 2:

```sh
aethergrid enroll create --ca grid-data/pki/ca.pem --fingerprint PIN
aethergrid worker pair --url https://127.0.0.1:8745 --ca grid-data/pki/ca.pem --fingerprint PIN --config worker-a/worker.json --cpu-slots 1 --memory-mib 256 --scratch-mib 64
aethergrid worker run --config worker-a/worker.json
```

Repeat with a new one-time token and separate `worker-b/worker.json` for another process. Use nonadministrator accounts and actual available resource capacity.

### 4. Submit a scientific experiment

In another terminal:

```sh
aethergrid workers list --ca grid-data/pki/ca.pem --fingerprint PIN
aethergrid experiment preview examples/pi-sweep.json --ca grid-data/pki/ca.pem --fingerprint PIN
aethergrid experiment run examples/pi-sweep.json --ca grid-data/pki/ca.pem --fingerprint PIN --csv results.csv
```

The coordinator creates a durable DAG with stable shard identities. Repeating the same canonical experiment reuses accepted results. The reducer executes on an enrolled worker and emits an exact rational result.

### 5. Open the dashboard

Browse to `https://127.0.0.1:8745` after configuring the verified private CA in a dedicated local browser profile. Sign in with the operator credential. Never bypass certificate warnings for real deployment.

For authorized LAN testing, use the explicit private IPv4 bind option and the [operator runbook](docs/operations.md). No public bind, automatic network scanning or automatic firewall changes are needed.

## Operator CLI

All network examples require `--ca grid-data/pki/ca.pem --fingerprint PIN`. The default endpoint is loopback port 8745; choose `--host` and `--port` explicitly when appropriate.

| Command family | Examples (append network options) |
|---|---|
| Job lifecycle | `job submit examples/pi-job.json --key pi-01`, `job status ID`, `job wait ID`, `job cancel ID` |
| Inspection | `job list --state QUEUED`, `job diagnostics ID`, `job logs ID`, `job clone ID --key clone-01` |
| Workflows | `workflow submit FILE --key KEY`, `workflow list`, `workflow status ID` |
| Artifacts | `artifact import FILE`, `artifact list`, `artifact fetch DIGEST --out result.bin` |
| Workers | `workers list`, `worker drain ID`, `worker resume ID`, `worker revoke ID` |
| Experiments | `experiment preview FILE`, `experiment run FILE`, `experiment status ID` |
| Operations | `metrics`, `ready`, `events`, `scheduler pause`, `scheduler resume`, `storage status` |
| Maintenance | `storage gc-plan`, `storage gc-collect --confirm DIGEST` after review |

Use `aethergrid --help` and subcommand help for exact arguments. Offline backup, local profile approval and local journal recovery are separate commands with their own flags.

## Python SDK

The SDK uses verified HTTPS and returns accepted artifacts only after digest verification.

```python
import os
from aethergrid.domain import job
from aethergrid.sdk import Grid

grid = Grid(
    host="127.0.0.1",
    port=8745,
    ca="grid-data/pki/ca.pem",
    pin=os.environ["AETHERGRID_PIN"],
    credential=os.environ["AETHERGRID_TOKEN"],
)

job_id = grid.submit(
    job("monte_carlo_pi", {"seed": 42, "start": 0, "count": 100_000}),
    key="pi-sdk-demo",
)

row = grid.wait(job_id)
if row["state"] == "SUCCEEDED":
    print(grid.result(job_id).decode("utf-8"))
else:
    raise RuntimeError(row["state"])
```

The SDK also provides immutable imports, DAG submission, experiment preview/status, verified downloads, worker controls, storage maintenance and rendering. See [adapter contract](docs/adapters.md) and [runnable adapter example](examples/adapter_file_transform.py).

## Distributed video rendering

The demonstration computes 120 indexed frames in ten range jobs, then assigns an eleventh assembly job to an eligible worker. The operator independently verifies frame order and timing of the downloaded MP4.

```sh
aethergrid render run examples/render-demo.json --ca grid-data/pki/ca.pem --fingerprint PIN --key render-demo --out pi.mp4
```

<img src="docs/readme-assets/sample-frame.png" alt="Actual frame from the distributed pi convergence MP4" width="100%">

**Qualified sample:** 1280 × 720, 12 fps, 10 seconds, H.264. The final qualification produced a 153,351-byte MP4 with SHA-256 `acfa94d57ee561bd254acd6bbbd208ed271c68dd9c1d4023bc91d3b4c62c8d77`. See [actual media artifact](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47306803311#artifacts). The sample is a fixed scientific scene, not an arbitrary scene or remote executable renderer.

## Measured performance

<img src="docs/readme-assets/benchmarks.svg" alt="Latest measured worker execution time and queue claim p95 latency" width="100%">

| Worker processes | Mean elapsed | Peak observed running |
|---:|---:|---:|
| 1 | 3.59 s | 1 |
| 2 | 2.51 s | 2 |
| 4 | 2.36 s | 4 |

Final qualification at `7606c418`: two runs per configuration, 800,000 indexed Monte Carlo trials per run, four logical CPUs / two physical cores, approximately 15.6 GiB RAM. Every run returned 628,447 hits and the same exact rational result, 628447/200000 = 3.142235.

| Queued jobs | Claim p95 |
|---:|---:|
| 100 | 49.86 ms |
| 1,000 | 35.95 ms |
| 10,000 | 173.39 ms |

The benchmark samples the first 100 claims/completions per queue size. These are measurements of worker processes on the same CI host, not a physical LAN benchmark, complete 10,000-job drain or general speedup guarantee. Results vary with the hardware and workload. [Raw qualification evidence](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47306803311#artifacts).

## Trust, durability and resource controls

```mermaid
flowchart LR
    Q[QUEUED] --> L[LEASED]
    L --> R[RUNNING]
    R --> S[SUCCEEDED]
    L --> T[RETRY_WAIT]
    R --> T
    T --> L
    L --> C[CANCEL_REQUESTED]
    R --> C
    C --> X[CANCELED]
    R --> F[FAILED]
    L --> F
```

Simplified lifecycle: DAG dependencies may block jobs; retry policy and generation limits determine whether failures or expiry are retried. Cancellation and publication are serialized by the coordinator. A lost unstarted offer can be replayed without extending the original deadline.

- **Transport:** private CA, TLS hostname verification, fingerprint pinning for native clients, separate operator and worker bearer credentials, expiring one-time pairing, browser session/CSRF controls. Not mutual TLS.
- **Execution:** local approved profiles only; Windows Job Objects and Linux owned process groups; bounded native and Python log capture. No hostile-code sandbox.
- **Durability:** SQLite WAL, verified SHA-256 artifacts, startup integrity checks, snapshot/restore, explicit retention-aware garbage collection.
- **Resource bounds:** default 1 GiB CAS quota, 1 MiB per blob, 512 MiB SQLite page cap, 64 MiB retained logs, 10,000 pending jobs and 100,000 retained jobs. WAL, temporary files and backup overhead are outside the hard page limit.
- **Recovery:** durable positive cleanup proof can clear a proven-safe local journal. Uncertain descendant termination requires supervised reconciliation, never PID-only assumptions.

## Qualification

[All six jobs passed on the approved implementation revision](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47306803311).

| Gate | Evidence |
|---|---|
| Ubuntu / Python 3.11 and 3.12 | Clean wheel install, tests and installed external fixture |
| Windows / Python 3.11 and 3.12 | Clean wheel install, tests and installed external fixture |
| Browser + FFmpeg | Actual dashboard interactions, screenshots and verified worker-rendered MP4 |
| Capacity | 100 / 1,000 / 10,000 queue sizes, real 1 / 2 / 4-worker processes |
| Assurance | Independent bounded reference model, transaction fault injection, real lost responses, process kill, coordinator restart, cross-worker authorization, cancellation races |

The Ubuntu Python 3.11 clean-installed package suite reported **311 passing tests**. Artifacts contain wheel/sdist, dependency notices and test reports. The owner approved the merge of the qualified implementation and subsequently delegated selection of the project license. A release tag has not been published.

## Repository layout

```text
AetherGrid/
├── src/aethergrid/       Coordinator, worker, domain, TLS, CAS, SDK, CLI
│   ├── web/              Local operator dashboard
│   └── openapi.json      Versioned request/response description
├── adapters/fixture/    Separately installed local adapter fixture
├── examples/            Scientific, rendering and adapter examples
├── scripts/             Windows/Ubuntu installers and qualification tools
├── tests/               Unit, integration, lifecycle and browser tests
├── docs/                Handoff, operations, evidence and visual assets
└── .github/workflows/   Scoped checks and integrated qualification
```

## Documentation

| Document | Purpose |
|---|---|
| [Operator runbook](docs/operations.md) | Installation, pairing, maintenance, recovery and authorized LAN procedure |
| [Visual gallery](docs/visual-gallery.md) | Actual qualified dashboard and rendering evidence |
| [Master implementation handoff](docs/master-handoff.md) | Original A–F specification and later expansion boundaries |
| [Adapter contract](docs/adapters.md) | Local installation, approval, profile and immutable input contracts |
| [OpenAPI](src/aethergrid/openapi.json) | Versioned HTTP API |
| [Acceptance ledger](docs/evidence.md) | Revision-specific evidence and retained failures/repairs |
| [Adversarial review](docs/adversarial-review.md) | Threat model, falsification and residual limitations |
| [Release checklist](docs/release-checklist.md) | Qualification and owner release decisions |
| [Third-party notices](THIRD_PARTY_NOTICES.md) | Dependency and distribution scope |

## Scope and roadmap

A–F is the owner-approved baseline. GPU execution, broader rendering workloads, actual sibling-engine integrations, advanced checkpointing and other G–L expansions have not been undertaken. Physical multi-machine LAN acceptance and independent external security audit remain unverified. The approved local workloads assume trusted operator accounts and worker installations.

## License

AetherGrid is licensed under the [Apache License, Version 2.0](LICENSE) (SPDX: `Apache-2.0`). Commercial and noncommercial use, modification and redistribution are permitted subject to the license terms, including preservation of applicable notices and the explicit patent grant and termination provisions. Third-party dependencies retain their respective licenses; see [third-party notices](THIRD_PARTY_NOTICES.md).

<div align="center">

**AetherGrid · Aether ecosystem**

Local computation. Explicit trust. Verifiable results.

</div>
