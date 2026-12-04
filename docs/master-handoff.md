# AetherGrid — Master Implementation Handoff v1.0

**Status:** implementation specification, not an implemented or verified release  
**Target:** https://github.com/SaridakisStamatisChristos/AetherGrid  
**Reference date:** 2026-12-03  
**Scope:** A–F initial release; G–L subsequent expansion (60 numbered subcampaigns).  
**Deployment:** a privately owned, authorized LAN of heterogeneous Windows and Ubuntu machines.  
**Principle:** core-code-first, CPU-first, local-first, bounded failure domains, evidence-gated delivery.

## 1. Product and operating model

AetherGrid is a personal distributed computational laboratory: one coordinator, a set of explicitly enrolled workers, a local dashboard, a command-line interface, and a Python SDK. It turns otherwise idle computers into a reliable pool of compute resources for parameter sweeps, Monte Carlo studies, embarrassingly parallel research, batch document processing, and frame/chunk-based rendering. It does not combine RAM into a transparent shared-memory machine, make arbitrary programs distributed, or automatically accelerate sequential algorithms. Parallel work must have an explicit partition and reduction contract.

The first release is intentionally optimized for a small home or office laboratory: approximately 2–16 heterogeneous machines, including old dual-core systems, thin clients, mini PCs and modern laptops. A coordinator can also run a separately enrolled local worker. An isolated laptop without network access can exercise the entire system over loopback. No paid APIs, cloud account, Kubernetes, mandatory GPU, shared filesystem, mandatory Docker, public internet exposure, or external broker. Installation may require downloading packages; normal operations require no internet. CPU-only must be a fully supported execution mode. GPU hardware is inventoried when available, but GPU allocation/execution is not a v1 promise; Campaign H owns it.

### 1.1 User stories

- Start the coordinator on one always-on computer; open its dashboard; explicitly enroll an Ubuntu mini PC and a Windows laptop using short-lived pairing credentials and a verified coordinator certificate fingerprint.
- View usable CPU threads, available memory, free disk, operating system, architecture, approved runtime profiles, last heartbeat, recent load and worker health. Distinguish stale information from fresh telemetry. Automatically exclude workers whose capabilities do not match a task.
- Submit a built-in deterministic parameter sweep; see its shards execute across available workers; download results and manifest; reproduce the result with a single local worker.
- Submit a batch of independent jobs with bounded resources, dependencies, priority and retry limits; cancel, pause dispatch, drain a worker and resume interrupted work without overwriting a valid result.
- Shut down or disconnect a worker mid-task; the coordinator eventually fences the obsolete attempt and safely retries an eligible job. Reconnecting does not resurrect an old attempt.
- Render an educational video using an approved local FFmpeg/profile installation, independent frame ranges, validated outputs and deterministic assembly. Preserve the authoritative application scene and frame indexes.
- Inspect logs and per-attempt provenance; distinguish pending, running, retrying, failed, canceled, blocked and succeeded jobs. No fictional progress bar or false claim that a process is stopped.
- Keep everything on machines the operator owns or is authorized to administer. Workers never scan, exploit, silently install onto, or execute on other machines.

### 1.2 Scope boundaries and priorities

Hard release invariants: durable job state; fenced publication; bounded retry and resource policies; explicit worker enrollment and authenticated transport; no implicit code execution from submitted JSON; replayable evidence; honest state display; cross-platform installation; offline operation; deterministic built-in experiments. Preferences: compact Python code, polished lightweight dashboard, reusable integration protocol, no heavy orchestration framework. Hypotheses requiring measurements: throughput, scheduler latency, rendering speedup and resource overhead. Two days is a target for a focused v1, not a basis for removing verification or shipping partially implemented features as completed. If time is insufficient, record exact remaining acceptance gates; do not silently redefine A–F.

Out of scope for A–F: arbitrary remote shell, untrusted multi-tenant code hosting, general-purpose distributed MPI, transparent remote GPU pooling, hard security sandbox for hostile code, virtual memory across machines, live process migration, automatic exploitation or discovery of other hosts, WAN federation, automatic internet port forwarding, production HA/failover, Byzantine fault tolerance and exactly-once computation. Later campaigns extend only explicitly named contracts. A shared LAN is not an authentication boundary.

## 2. Architecture and implementation decisions

### 2.1 Stack

Proposed defaults (verify against repository and available Python wheels before pinning): Python 3.11/3.12; FastAPI and Uvicorn coordinator; SQLite via stdlib sqlite3 in WAL mode on the coordinator's local disk; Pydantic or equivalent explicit schemas; httpx client; psutil hardware/resource telemetry; cryptography for local PKI and certificates; pytest; lightweight HTML/CSS/ES modules or a small locally bundled frontend; optional FFmpeg/ffprobe profile. Prefer Python standard library when adequate. Use dependency locks or reproducible constraints, report exact versions and OS-specific limitations. No assumed version numbers beyond supported runtime target. Browser never communicates directly with workers. Choose a CPU-safe rendering/export example; no required Node build chain. If dependency compatibility requires deviation, write an ADR, preserve semantics and verify both OSes.

### 2.2 Component ownership

```mermaid
flowchart TD
  U[Operator CLI / SDK / browser] -->|authenticated API| C[Coordinator API]
  C --> S[Transactional scheduler and state machine]
  S --> D[(SQLite state and event journal)]
  C --> A[(Content-addressed artifact store)]
  W1[Ubuntu worker] -->|TLS pull / heartbeat| C
  W2[Windows worker] -->|TLS pull / heartbeat| C
  W3[Local CPU worker] -->|TLS pull / heartbeat| C
  W1 --> E1[Approved local profiles / isolated process groups]
  W2 --> E2[Approved local profiles / Windows Job Objects]
  W3 --> E3[Built-in scientific tasks]
  A --> R[Validated reducer / export]
  R --> C
```

Coordinator is the sole authority for job specs, attempt generations, resource reservations, result publication, workflow dependencies, enrollments, revocations and events. Workers own actual local processes, private work directories, inventory and observed usage. No worker writes coordinator SQLite or directly changes another worker. Dashboard is a client of the same versioned API used by CLI/SDK. Reducers run as jobs with immutable accepted inputs, not arbitrary scripts in the API process. Artifact storage is separate from task state but publication is transactional through durable references. No network request or subprocess invocation while holding a SQLite write transaction. Single scheduler writer logically owns transitions; other API writers use the same transaction primitives. Use compare-and-swap updates and database constraints, not only in-process locks.

Worker pull model: outbound authenticated requests from each worker to known coordinator; no inbound listener on workers required. Worker polls for one lease (or long-polls with bounded duration), starts only after authorization, renews and reports completion. Coordinator publishes assignments transactionally, never sends arbitrary executable instructions. Discovery in v1 means automatic inventory on enrolled machines, not subnet scans. Optional mDNS advertisement is deferred to G5, disabled by default, and conveys only a locator, not trust. Enrollment works manually by endpoint, fingerprint and token.

### 2.3 Repository layout

```text
AetherGrid/
  pyproject.toml                 # package, entry points, dependency groups
  requirements/                  # lock/constraints and license inventory
  src/aethergrid/
    core/                        # schemas, IDs, canonicalization, clock, states
    coordinator/                 # API, scheduler, leases, DB, recovery, workflows
    worker/                      # enrollment, hardware, local journal, runner
    security/                    # PKI, auth, token lifecycle, input validation
    artifacts/                   # CAS, staged uploads, verification, GC
    profiles/                    # built-in tasks, trusted local adapters
    experiments/                 # deterministic partitioning/reduction
    integrations/                # versioned external contracts (no repo imports)
    cli/                         # coordinator, worker, job, artifact, doctor
    sdk/                         # authenticated Python client
    web/                         # bundled dashboard assets, no CDN
  migrations/                    # forward versioned transactional changes
  examples/                      # working JSON, fixture files, tutorial projects
  tests/{unit,property,integration,faults,security,e2e,performance}/
  scripts/{install.sh,install.ps1,smoke.sh,smoke.ps1}
  docs/{architecture,protocol,security,operations,integrations,benchmarks,adr}/
  .github/workflows/              # scoped and complete CI
  AGENTS.md
  CLAUDE.md
  README.md
  LICENSE                         # owner decides project license; retain existing
```

### 2.4 Data contract (version 1)

IDs: random UUIDs for workers/jobs/attempts/workflows, persisted as lower-case strings; stable shard IDs derived from parent experiment and logical range; SHA-256 for binary blobs; monotonic integer event sequence local to coordinator; opaque random authentication secrets from OS CSPRNG. UTC timestamps in ISO format for display, integer coordinator milliseconds for durable time comparisons. Worker clocks cannot confer lease authority. Sizes measured in bytes, memory in MiB (2^20 bytes), durations integer milliseconds, CPU in logical slots, temperatures in Celsius when available. Normalize typed values; reject NaN/Inf, oversized documents, unknown schema versions and invalid enum/field types. Never treat a JSON boolean as an integer resource count. Maximum request/field sizes and total storage quotas configured centrally.

JobSpec, immutable after acceptance (create new job for changes):

```json
{
  "schema_version": 1,
  "name": "integration-pi-shard",
  "profile": {"id": "monte_carlo_pi", "version": "1"},
  "parameters": {"seed": 42, "start": 0, "count": 100000},
  "resources": {"cpu_slots": 1, "memory_mib": 128, "scratch_mib": 64},
  "requirements": {"os": [], "arch": ["x86_64", "aarch64"], "tags": []},
  "inputs": [],
  "outputs": [{"name": "result.json", "max_bytes": 4096}],
  "priority": 0,
  "timeout_ms": 60000,
  "max_attempts": 3,
  "retry_policy": "pure",
  "dependencies": []
}
```

`resources` is a requested scheduling budget; hard memory and disk containment is not implied by reservation. Display whether OS enforcement is available per worker. `profile` maps to a local, approved manifest with typed parameters, supported platforms, exact protocol version and runtime fingerprint. No executable path, shell script, command string, package installer, arbitrary environment assignment or network URL from the job spec is executable. Inputs reference existing immutable blobs by digest and expected size. Outputs have fixed logical names and quotas; reject paths, absolute paths, `..`, device names, case-fold collisions, control characters, symlinks, ambiguous Unicode names and unexpected files. Versioned dependency references resolve only after upstream success. Enforce unique IDs and no cycles before committing a workflow. Job submission idempotency key scoped to operator and endpoint: same canonical payload returns same job; different payload with same key returns conflict.

Suggested tables: `schema_migrations`, `workers`, `worker_credentials`, `enrollment_tokens`, `worker_profiles`, `jobs`, `job_dependencies`, `attempts`, `reservations`, `blobs`, `staged_uploads`, `artifact_refs`, `idempotency_keys`, `events`, `workflows`, `scheduler_settings`. Index ready jobs by priority/time/state, active leases by deadline, unique active attempt per job, reservations by worker, artifact refs by digest. Foreign keys enabled each connection. Check constraints for nonnegative resources and unique generation per job. Store metadata as validated JSON only where schema-normalization would add no value. Secrets not in job JSON/events. Do not store plaintext long-lived tokens; hash high-entropy tokens with SHA-256 or HMAC, compare constant-time; password auth if implemented must use a password KDF rather than plain hashing.

### 2.5 Lifecycle and linearization

Job states `BLOCKED`, `QUEUED`, `LEASED`, `RUNNING`, `RETRY_WAIT`, `CANCEL_REQUESTED`, `SUCCEEDED`, `FAILED`, `CANCELED`; terminal states immutable. `BLOCKED` means unresolved dependencies; failed/canceled dependency propagates a terminal dependency-failure reason unless an explicit future policy says otherwise. Waiting for compatible hardware is `QUEUED` with a reason, not a fake error. Dispatch pause keeps queued work; it does not freeze running processes. Worker drain refuses new leases and lets already leased/running work finish. Worker removal revokes future claims and fences affected attempts. Retry creates a new generation; never changes the old attempt identity.

Attempt states `OFFERED`, `STARTED`, `SUCCEEDED`, `FAILED`, `EXPIRED`, `CANCEL_REQUESTED`, `CANCELED`, `REJECTED`; preserve immutable history. One active accepted attempt per job. Lease grant atomically validates worker availability, profile, resources, ready state and policy; increments job generation, creates attempt and reservations, records event. Client sends attempt ID + generation + authenticated worker ID on every mutation. Renew/start requires currently active generation and `now < deadline`, never revives expired attempts. On report success, validate all staged blobs, exact output contract and active generation, then atomically create result references, release reservation, change job/attempt state and append event. Duplicate completion of the same already committed attempt with identical digest manifest returns same receipt; different manifest returns conflict. A stale completion is rejected even if it is computationally correct. Upload by stale attempt cannot publish a result; unreferenced blobs are GC candidates.

The system guarantees **at most one accepted terminal result per job** in one coordinator database with durable storage. Execution is at-least-once under retry: an expired worker might still compute while a replacement runs. This is not exactly-once execution. Do not support non-idempotent external side effects under automatic retry. `retry_policy=none` fails/flags ambiguity on lost lease; explicit resubmission is operator decision. Built-ins must be pure with respect to external state, apart from attempt-local files. External profiles must declare retry policy and operator approval. Non-idempotent external actions cannot be made safe by result fencing.

Lease default 30 s, heartbeat 5 s, configurable with validation (heartbeat well below lease). Coordinator decides deadlines using monotonic clock while live; persist wall deadline plus boot/session metadata, and on restart conservatively fence all pre-restart active leases before issuing new ones. This trades unnecessary re-execution for safety, avoids clock rollback reviving expired work, and must be documented. Worker keeps local monotonic watchdog based on acknowledged lease duration, renews early; on connectivity loss stops its process tree before deadline with grace policy, reports only after reconnection if still valid. No reliance on synchronized worker clocks. Do not promise network partitions instantly stop computation.

Cancellation race linearizes via coordinator transaction: if success committed first cancel returns terminal conflict; if cancellation accepted first success cannot publish. Running cancellation is `CANCEL_REQUESTED`, signals worker through heartbeat or next poll, releases reservations only on confirmed local process termination or fenced lease expiry. On expiry job can become logically `CANCELED` with `termination_confirmed=false`; UI says remote process status unconfirmed. Quarantine unreachable worker from new offers until reconciliation. Timeouts use worker monotonic runtime deadline and coordinator attempt deadline; worker process tree termination verified before confirming cancellation or releasing its local slot. `kill` errors recorded; no automatic machine shutdown. A worker boot ID changes each restart; locally journal attempt ownership and reject stale grants, recover or kill its owned children safely using OS handles/process identity, never PID alone if reuse possible.

### 2.6 Artifact durability, integrity and quotas

Content-addressed storage: `blobs/sha256/ab/<64hex>` only server-derived paths; digest and size independently computed by receiver, streamed with hard byte limits. Write temp in same filesystem, flush/fsync where supported, atomic replace or exclusive finalization, verify existing digest if concurrent writer won, then insert DB metadata. Database references are never committed before the final blob exists and its durability step succeeds. SQLite and filesystem cannot be committed atomically together; orphaned blobs are safe, missing referenced blobs are integrity failure and block result reuse. Startup scrub reports discrepancy; no silent reconstruction or fake success. Handle ENOSPC, denied path, interrupted transfers and Windows rename contention explicitly. Avoid lock-order inversions between CAS and database. GC protects references, uploads in progress and newly staged blobs, uses mark plus recheck under a controlled transaction/lock; retention grace and dry run; never delete active input or accepted output. Backups must include matching DB snapshot and all referenced blobs; restore checks digest and schema. Work directories are attempt-scoped, bounded, and cleaned only after required diagnostics safely preserved.

Resumable jobs in A–F mean durable queued state, retries and reuse of completed independent shards, not checkpointing arbitrary live processes or byte-range uploads. Explicit checkpoint/resumable-transfer protocols are G2/J3. Provide atomic result manifest `job_id`, `attempt_id`, `generation`, `profile_version`, input hashes, output names/digests/sizes, parameters hash, worker/runtime fingerprint, start/end timestamps, exit status, retry history, and provenance. Distinguish scientific canonical output from operational timestamped metadata. Never claim cross-platform byte-identical arbitrary FFmpeg encodes; verify frame coverage, dimensions, timing, codec profile and decoded fixtures as specified.

## 3. Security and execution boundary (mandatory A–F)

Core-code-first does not defer minimal execution trust controls. This platform dispatches computations across machines, so pairing, authorization, input schema and process lifetime are part of correctness. Threat model: accidental or hostile LAN clients, forged/stale credentials, replay, malformed jobs, traversal/symlink attacks, resource exhaustion, stolen worker tokens, interrupted storage and untrusted job parameters. Trusted administrator and approved worker installations are in scope; hostile privileged OS users or compromised workers can misreport results or ignore termination. No claim of sandboxing untrusted code or cryptographic proof of computation. Treat a malicious enrolled worker as able to falsify its own computation; optional replicated verification is J5, not a Byzantine guarantee.

- Default coordinator bind `127.0.0.1`; explicit `--listen-lan` to bind selected address with TLS required. Generate local CA/server cert with SAN for configured host/IP, store private key restricted to operator; show SHA-256 certificate fingerprint in local console; worker enrollment pins CA/server identity out-of-band and verifies host; no insecure skip-verify flag for production. Test-only loopback transport explicitly isolated from packaged defaults. Never install root CA system-wide automatically. Rotation in G4 requires explicit approval and fail-closed transition.
- Operator access: high-entropy admin secret initially displayed once locally; loopback dashboard still authenticated (local browser threats); use HttpOnly SameSite=Strict session cookie for browser, CSRF token/Origin validation for mutations, restricted Host headers and no permissive CORS; CLI bearer token read from protected local config/environment with secrets redacted; session expiration/logout. Worker credentials independent of operator, scope to worker identity and worker-only endpoints. One-time pairing token expires (default 10 min), single-use transaction; worker supplies local inventory, receives scoped random credential over verified TLS; revoke/rotate without granting admin. Do not include secrets in URLs, process args, log files, screenshots, telemetry or exported manifests. No implicit default credentials.
- No command-and-control features: workers deliberately installed by their operator; no persistence outside documented service startup, no stealth, credential collection, exploitation, scanning, self-propagation, remote installation or privilege escalation. No arbitrary shell dispatch or uploaded executables; profiles explicitly installed/approved on each worker by the owner. Never install packages at job runtime. Profile registration is local with pinned entry point, argument schema, trusted version/fingerprint, allowed output names and declared side effects. If adding a custom profile, it is equivalent to trusting local code; document. Jobs cannot override executable or environment. Use argv with `shell=False`, explicit executable paths, fixed working directory, sanitized environment, no `eval`, `exec`, dynamic imports from submitted parameters or pickle deserialization. Built-in jobs implemented by known entry points. External FFmpeg profile accepts only staged local file IDs, whitelisted codec/options, no URL or arbitrary filter expression. Deny path traversal and symlink/reparse point escapes; prefer flat attempt-private dirs created by service account, verify handles or fail closed where OS lacks safe primitive. Do not promise safe hostile local filesystem races under trusted-account model.
- Run coordinator and worker as nonadministrator/nonroot. Ubuntu process runner owns process group/session, TERM then bounded KILL; clearly state detached descendants outside the group are not guaranteed confined absent cgroups. Windows Job Object with kill-on-close and assign before child resumes (or supported equivalent) for trusted subprocess trees; verify with a grandchild test; if assignment cannot be enforced, fail closed for profiles requiring it. Linux optional cgroup v2 resource hard limits only if delegated and available; Windows memory limits only if Job Object enforcement verified. Otherwise soft RSS/disk monitoring and termination, with capability shown. User-configurable CPU/memory/scratch reserves; max concurrent jobs; no launching when reported/observed safe capacity insufficient. Resource exhaustion can still occur due to other processes or trusted buggy code; report rather than guarantee perfect isolation. Bound logs, upload, download, queue, decompression (if supported), concurrency, event streaming and API rates. No public WAN mode in v1.
- Backup/recovery data, private key, tokens, local logs and worker paths have permissions appropriate to OS; installer never disables firewall or UAC. Document how owner permits chosen LAN port for private subnet and revokes access. Redact secrets and personal hostnames in public CI examples. Security tests must attack actual HTTP authorization, not only validators.

## 4. Scheduling and scientific contracts

### 4.1 Admission and placement

Let configured capacity C_w=(cpu slots, memory MiB, scratch MiB) equal the operator caps minus system reserve, clipped by detected hardware. Let R_w sum durable active reservations componentwise. Candidate for job j requires fresh authenticated heartbeat, ACTIVE and not draining/quarantined, matching approved profile fingerprint/version, supported OS/architecture/tags, `R_w + r_j <= C_w`, available observed memory/disk above safety floor, and current worker-local admission passing. CPU utilization is telemetry, not a substitute for slot reservation. CPU slots are scheduling weights, not exclusive core pinning. Worker performs final local admission immediately before launch; reject if resources changed; coordinator releases/fences rejected attempt and requeues with bounded backoff. No negative accounting or oversubscription within scheduler-owned reservations even if simultaneous polls. Reconcile reservation totals from active attempts on restart.

Default scheduler: deterministic ready ordering by effective priority, enqueue sequence and job ID; effective priority = bounded base priority + capped aging from enqueue time; choose a feasible job for pulling worker from a bounded candidate window, skip incompatible jobs without dropping them. Protect long-waiting large tasks: after configurable wait, defer younger eligible allocations on a worker capable of satisfying the head job until capacity frees, bounded by configured hold; do not indefinitely reserve for an impossible job. Explicit blocked reason `NO_COMPATIBLE_WORKER`, `CAPACITY`, `DRAIN`, `DEPENDENCY`, `RETRY_BACKOFF`. Do not promise starvation freedom with permanently unavailable workers, continuous high priority arrivals or a bounded scan. Test eventual service under finite compatible workload and aging settings. No global optimum claim. Scheduler complexity state assumptions: naïve feasibility scan O(Q*P) per pull (Q candidate window, P requirement size); indexed lookup reduces scanned candidates empirically; resource sum via maintained reservations O(1) per dimension. Use integer arithmetic and deterministic tie-breaks. Record decision reason for diagnostics without dumping secrets.

Retries: exponential bounded delay `min(max_delay, base*2^(attempt_no-1))`, deterministic jitter derived from hash(job_id, attempt_no) if desired; classify transient worker loss/network/disk-temporary, permanent schema/profile mismatch, task exit, timeout and user cancellation separately. A job never exceeds configured max attempts. Rejection before start counts toward separately bounded admission refusals or attempts; define exact rule in tests (v1 count every granted attempt to bound churn). Terminal failure includes reason and actionable logs. No infinite retry or automatic migration of stateful side effects.

### 4.2 Deterministic work partitioning

Experiment `N` indexed trials splits into half-open ranges `[s_i,e_i)` such that first start=0, last end=N, ranges nonoverlap and adjacent, no empty shard unless N=0 (define empty result). Shard ID derived from canonical experiment spec and range; task RNG depends only on `(seed,index,stream)`, not worker identity, completion order or shard size. Provide documented reference algorithm: for each draw compute SHA-256 of a domain tag plus seed/index/stream encoded fixed-width unsigned big-endian (seed/index 64-bit, stream 32-bit); use first 64 bits as integer. Monte Carlo pi membership with integer arithmetic: `u*u+v*v < 2**128` (u,v uniform in [0,2^64)); sum integer hit counts and N; final estimate `4*hits/N` as rational numerator/denominator plus formatted decimal. Reject overflow of index/range encodings and N=0 for pi estimator or return explicit undefined status. This is a deterministic demonstration, not a claim of cryptographic random independence or superior simulation RNG. Use exact counters as cross-platform oracle. Add a deterministic grid search with stable tie-breaking by index and a parameter sweep using known analytic function; floating reduction order fixed by logical shard index; for floating workloads record tolerance, numeric stack and CPU architecture. Do not promise bitwise parity across arbitrary native libraries.

Reducer verifies successful shard manifests against planned ranges, rejects duplicates, missing/overlap/foreign shards, accepts each logical result once, stable order; integer sums exact; floating values use defined stable order or `math.fsum` with documented tolerance. Job execution counts separate from accepted shard count. Reproducibility report contains canonical spec hash, input digest set, RNG algorithm version, partition plan, runtime/profile version, per-shard result digest, reducer version, result metrics, assumptions. Same experiment different shard size may have different plan/manifests but must have same logical integer result. Seed changes should yield changed streams, not a guaranteed different aggregate. Benchmark compare one worker vs several with equivalent job count and partition size, same output and runtime profile, report network overhead separately.

### 4.3 Rendering and data parallelism

Aether engine integration uses immutable input scene plus adapter manifest, not imports from sibling repositories. v1 includes actual fixture profile for rendering numbered PNG frames or processing local fixture video via approved FFmpeg. For N frames at rational fps p/q, chunk `[start,end)` and time `i*q/p`, no off-by-one, exactly N frames from all accepted chunks. Prefer independent stateless per-frame render or explicitly supplied boundary state for stateful effects. No chunk-local random changes: random variation seeded from scene/frame ID. Frame validation: exact index, dimensions, pixel format and checksum; no duplicate, missing, out-of-range or wrong scene. Assemble in order with fixed encoder parameters, rational fps, verify with ffprobe (codec, count via decoded read where needed, dimensions, duration tolerance <= one frame), preserve logs. Audio from authorized local input can be muxed in future I3; v1 fixture silent MP4 valid. If FFmpeg not installed doctor prints actionable install guidance; core remains usable, required video acceptance test executes on provisioned CI, not silently skipped everywhere. Provide manifest-based external integration examples for AetherLife, AetherMathStudio, AetherAtlas, AetherCircuit, AetherMotionStudio, AetherRendering, AetherCartoonStudio and CIVITAS; v1 fixture integration is real, external profile installation against those actual repos is future I unless inspected and tested. Never mark compatibility based solely on a JSON example.

## 5. Public API, CLI and operations

### 5.1 API v1 (representative paths; lock OpenAPI and contract tests)

All mutation requests validate auth role, schema, size, state and idempotency where appropriate; consistent JSON error envelope `{code,message,request_id,details}` without secrets. HTTP 400 malformed, 401 missing/invalid auth, 403 role/scope, 404 unknown/not visible, 409 state/idempotency conflict, 413 quota/size, 422 invalid contract, 429 bounded load, 503 unavailable. Never return worker credentials except successful enrollment/explicit rotation.

| Method/path | Role and contract |
|---|---|
| GET /healthz | minimal health, no sensitive info; liveness only |
| GET /v1/ready | authenticated storage/schema readiness |
| POST /v1/enrollments | operator creates short-lived one-time token |
| POST /v1/workers/enroll | verified TLS + pairing credential, consumes token |
| POST /v1/workers/me/heartbeat | worker inventory/lease updates, cancellation commands in response |
| POST /v1/workers/me/claim | worker obtains matching attempt grant or empty response |
| POST /v1/attempts/{id}/start | owning worker active generation |
| POST /v1/attempts/{id}/renew | owning worker, deadline check |
| POST /v1/attempts/{id}/complete | owning worker, staged digest manifest, transactional publication |
| POST /v1/attempts/{id}/fail | owning worker, typed failure/retry decision |
| POST /v1/attempts/{id}/canceled | owning worker, termination acknowledgment |
| POST /v1/attempts/{id}/uploads/{name} | bounded upload scoped to declared output |
| GET /v1/attempts/{id}/inputs/{digest} | only authorized attempt input, streamed |
| GET /v1/workers | operator health/capacity inventory |
| POST /v1/workers/{id}/drain | operator, reversible |
| POST /v1/workers/{id}/resume | operator, revalidated readiness |
| POST /v1/workers/{id}/revoke | operator, fence and revoke |
| POST /v1/jobs | operator submit immutable spec + idempotency key |
| GET /v1/jobs | operator pagination/filter |
| GET /v1/jobs/{id} | operator spec, state, attempts and manifests |
| POST /v1/jobs/{id}/cancel | operator linearized cancellation |
| POST /v1/jobs/{id}/clone | operator creates new job; old terminal result unchanged |
| POST /v1/workflows | operator atomic DAG validation and submission |
| POST /v1/artifacts | operator bounded local input upload |
| GET /v1/artifacts/{digest} | operator download, checksum metadata |
| GET /v1/events?after=SEQ | operator paginated durable journal, resume cursor |
| GET /v1/metrics | authenticated aggregate metrics, no credentials |
| POST /v1/scheduler/pause or resume | operator dispatch control, auditable |

Never rely on client UI hiding forbidden actions. Worker endpoints use identity from validated credentials, not caller-supplied worker ID. Replay of mutation rejected or idempotent by exact state/receipt. Rate limits and timeouts defined in config. GET list limits capped, stable sort/order. Initial dashboard polling is sufficient; future SSE stream with durable cursor optional. No need for websocket complexity.

### 5.2 Expected CLI (provide help and nonzero errors)

```bash
# After installation; all commands are implementation requirements, not available yet.
aethergrid doctor
aethergrid coordinator init --data-dir ./grid-data
aethergrid coordinator serve --data-dir ./grid-data --listen-lan --host 192.168.1.20 --port 8745
# Run admin CLI locally; use protected config and interactive enrollment secret input.
aethergrid enroll create --ttl 10m
aethergrid worker pair --url https://192.168.1.20:8745 --fingerprint <verified-fingerprint>
aethergrid worker run --cpu-slots 2 --memory-mib 1536 --scratch-mib 4096
aethergrid workers list
aethergrid job submit examples/pi-job.json
aethergrid experiment run examples/pi-sweep.json
aethergrid job status <job-id>
aethergrid job logs <job-id>
aethergrid job cancel <job-id>
aethergrid artifact fetch <digest> --out result.json
aethergrid worker drain <worker-id>
aethergrid scheduler pause
aethergrid scheduler resume
aethergrid backup create --out ./backup-directory
aethergrid backup verify ./backup-directory
```

Example IP is illustrative; document replacement with actual coordinator address. CLI never auto-scans network. Pair command prompts secret or reads protected stdin, not raw token on command line. Worker caps default conservative (e.g. reserve 1 logical CPU if >1, at least 512 MiB/25% available RAM, configured scratch reserve); choose safe low-memory behavior (no jobs if insufficient). Single-core worker can opt in to one slot with explicit policy. Doctor reports Python, platform, CPU, RAM, disk, TLS, FFmpeg and optional GPU detection separately. Provide JSON output for machine integration, human output for operator, distinct exit codes. SDK uses same typed API, timeouts, certificate validation, retry only idempotent requests; no automatic resubmit ambiguous mutations without key. Include working Python script to submit/wait/download/verify.

### 5.3 Installation and operational modes

`install.ps1` and `install.sh` create project-local virtualenv, install pinned dependencies and run doctor; no admin requirement for normal install, no global package modification, no auto-open firewall. If system FFmpeg missing, explicit optional step; scripts idempotent and quote paths with spaces, handle Unicode and Windows drive letters. Document starting coordinator/worker on Windows PowerShell and Ubuntu bash; direct launch and documented optional user-level startup (not stealth or startup without consent). Bind chosen LAN interface only. Provide loopback demo that starts coordinator and two real child workers with ephemeral port, isolated temp directories and credentials; no mock workers masquerading as distributed proof. Clean shutdown and explicit process ownership; integration test asserts children terminated. Backup uses SQLite backup API + referenced CAS blobs under quiesced publication or snapshot/ref pin, hashes manifest; no copying live WAL DB naively. Restore into new empty dir, validate all refs, rotate credentials or require admin choice; no destructive overwrite. Coordinator single instance lock; detect second process and fail; recovery procedure with backup before migrations. Logging structured JSON or readable logs, bounded rotation; audit significant transitions, actor, request ID, old/new state, reason, generation, timestamp; redact secrets. Metrics include queue size, wait, attempts, completions, retry reasons, lease expiry, CPU/memory/reserved slots, artifact transfer counts and latency. Never label sampled utilization as exact historical resource usage.

## 6. Dashboard and usability

Design premium but practical: responsive dark/light themes, high-contrast color and text status, keyboard-accessible controls, no decorative fake metrics, useful empty and error states. All data from actual coordinator API. No internet/CDN fonts/icons. Use local SVG topology diagram with coordinator and enrolled workers (not geographic locations); live stale/delayed badges; simple line charts of recent sampled CPU/RAM and job throughput. Explain missing sensor data with `unavailable`, never 0. No promise of instantaneous updates: show last update time and polling state. Default poll 2–5 s, backoff on errors, incremental events, bounded chart history. Never expose token in DOM beyond explicit enrollment display, no localStorage long-lived admin token. Escape all worker names, job names, log text and imported fields; no raw HTML rendering. Accessible controls, responsive at 1280x720 and phone width. Destructive controls confirm affected job/worker, show server result and refresh; no claim of success based on local button click.

Pages:
- Overview: actual counts by state, worker availability, aggregate capacity/reservations, last events, simple queue/throughput view, new experiment shortcut. Distinguish total physical RAM from schedulable budget and stale workers from online workers.
- Nodes: OS, architecture, core/thread count, capacity, current utilization, tags, installed profiles, storage free, optional GPU inventory with uncertainty, heartbeat age, last error, drain/resume/revoke actions. Enrollment dialog shows endpoint, fingerprint and short-lived token; copy local setup command without token.
- Jobs: search/filter/pagination, priority, job state, attempt history, failure reason, progress with denominators only for known shards, detail view, bounded log tail, artifact links with hash, cancel/clone actions. No false percentage for arbitrary jobs.
- Workflows/experiments: DAG diagram, parameter sweep form, seeds, shard size, compatible worker estimates (not schedule promises), validated preview, submission and deterministic result summary. Inspect dependencies, blocked reasons, retry history.
- Artifacts: manifests, digest, size, download, reference counts (operator only), GC dry run and explicit confirm if UI supports delete; no active data removal. Export experiment CSV/JSON.
- Settings/health: coordinator version, schema, worker protocol versions, TLS status, data directory, quotas, scheduler pause, backup instructions, diagnostics. No secret values shown except initial explicit token.

Design visual acceptance: capture actual screenshot of overview, node list, running experiment, failed/retried job detail and mobile viewport using browser automation. Assert real workflow with actual coordinator + two workers: pair, submit, show job transition, download, cancel, drain, reload. Inspect screenshots for layout overflow, readability, dark/light contrast and stale-state errors; automated checks supplement not replace visual inspection. No fabricated screenshots or frontend-only demo status. Include real screenshots and architecture Mermaid in README after generation.

## 7. Campaigns A–F — mandatory initial release

Every stage below has a deliverable and an acceptance gate. Complete the dependency order, but independent modules may be developed concurrently when their contracts are fixed. Run targeted tests per stage. Keep an append-only campaign ledger with requirement IDs, commit SHA, exact command, runtime, result, evidence artifact and residual limitations. No gate may become PASS merely because a file exists. All implementation is planned, not presently executed.

### Campaign A — Durable coordinator and execution contracts

**A1 — Repository bootstrap and typed domain.** Inspect existing tree, branch and CI; preserve existing code/history. Establish packaging, immutable JobSpec and manifest schemas, error taxonomy, config, clock abstraction, canonical serialization and migrations. Deliver executable schema validation and a minimal CLI doctor. Gate: valid examples round-trip canonically; malformed versions, negative/boolean sizes, unknown profiles, invalid digests, nonfinite JSON and oversized parameters rejected; import and doctor run on Windows/Ubuntu.

**A2 — Transactional job store and lifecycle.** Implement SQLite schema, transaction helper, single-instance lock, event journal, job creation, idempotency, transitions, dependency state and terminal immutability. Gate: concurrent identical submissions produce one job; different payload same key conflicts; illegal transitions rejected; rollback at every mutation boundary leaves no partial reservation/event; restart persists state; independent state-machine oracle covers small transition sequences.

**A3 — Resource-aware deterministic scheduler.** Implement worker registry, approved capability match, capacity accounting, queue ordering/aging, bounded candidate scan, resource reservation, admission refusal and blocked reason. Gate: parallel claim requests never overallocate reserved budgets; incompatible workers cannot receive task; deterministic tie-break on identical snapshot; zero-capacity and large-job behavior tested; finite compatible workload drains; record complexity and measured small workload latency.

**A4 — Leases, retry, fencing and cancellation.** Implement worker-bound generation tokens, renewals, deadline checks, terminal publication gate, cancellation order, retry classifications, conservative restart recovery. Gate: fake clock tests at exact deadline; late generation completion rejected; duplicate same result receipt idempotent; competing cancel/complete yields exactly one terminal decision; restart/clock rollback cannot revive lease; max attempts and backoff hold; no claimed remote termination without acknowledgment.

**A5 — DAG workflows and coordinator service.** Implement atomic acyclic workflow validation, dependency propagation, ready-state transitions, immutable upstream artifact references, bounded API and error mapping. Gate: reject self-loop/cycle/missing dependency, atomic invalid batch rollback, diamond graph executes once per accepted job, dependency failures propagate correctly; local HTTP integration uses real DB, not mocks. Deliver protocol docs and schema/transition diagram. A complete coordinator can run locally before the worker layer is integrated.

### Campaign B — Enrolled workers and reliable local execution

**B1 — Hardware discovery and configuration.** Implement psutil inventory, platform/arch normalization, physical/logical core distinctions, RAM/disk capacity, conservative reserve calculation and approved profile registry. Optional GPU probe must be bounded and nonfatal, no GPU requirement. Gate: CPU-only systems and mockable malformed sensors behave correctly; missing temperature/GPU marked unavailable; real Windows and Ubuntu inventories recorded; caps never exceed detected limits or operator caps; no network scanning.

**B2 — Local PKI and explicit enrollment.** Implement certificate creation/configuration, verified HTTPS, operator login/token/session, one-time pairing, scoped worker tokens and revocation. Gate: real TLS enrollment with correct fingerprint; wrong fingerprint/SAN, expired/reused token, unauthorized worker role, cross-worker mutation, revoked token and CSRF/Origin attack fail; secrets absent from log and status output; default loopback bind; explicit LAN opt-in. Test correct startup failure if TLS materials missing.

**B3 — Worker runtime, profile dispatch and process tree lifecycle.** Implement fixed approved profile manifest, typed argument validation, process launch using sanitized env and explicit argv, local journal, stdout/stderr bounded capture, timeout and process tree cleanup. Gate: actual child+grandchild termination on both OSes within declared grace for supported profiles, no unrelated process killed, shell metacharacter parameters inert/rejected, profile version mismatch rejected, memory/disk/CPU enforcement mode reported truthfully, hard-limit claims tested where enabled. Missing OS containment for required profile means launch rejected, not silently weakened.

**B4 — Heartbeat, local admission and lease watchdog.** Implement polling, start/renew/fail/cancel/complete API, monotonic lease watchdog, retry with bounded exponential delay, reconnect and worker boot/session reconciliation. Gate: real network interruption and worker kill tests (controlled local test fixtures), stale attempt cannot publish, worker self-stops upon loss of lease according to policy; coordinator never reuses quarantined capacity until reconciliation; duplicate claim response/retry safe; two workers execute actual distinct tasks concurrently.

**B5 — Worker management and operations.** Implement drain/resume/revoke, graceful stop, clean data-dir separation, local credential file permissions, OS-specific install scripts and doctor. Gate: draining worker receives no new leases, current task finishes or cancels according to policy; revoked worker cannot poll or upload; coordinator+worker restart and clean shutdown tested; paths with spaces/Unicode; fresh install smoke on both platforms. Deliver owner-authorized LAN instructions and troubleshooting.

### Campaign C — Artifacts, workflows and scientific reproducibility

**C1 — Content-addressed artifact service.** Implement streaming bounded inputs/outputs, SHA-256 verification, atomic finalization, scoped attempt access, manifests and artifact fetch. Gate: wrong hash/size, quota, truncated upload, stale token, traversal, symlink/reparse and unexpected output rejected; identical blobs dedup without lost references; concurrent upload race safe; injected write/rename/DB failures never expose dangling successful result.

**C2 — Built-in compute profiles.** Implement reference integer Monte Carlo pi, deterministic grid search and local file transformation; approved profile manifests, strict parameters, explicit resource needs, documented failure categories. Gate: independent scalar oracle, known vectors, invalid ranges, overflow, zero samples, tie-breaks, different worker count and order; same seed/index generates same logical results across both OSes; demonstrate profile rejected on incompatible worker.

**C3 — Experiment planner and reducer.** Implement partition generation, DAG creation, canonical experiment manifest, reducer validation and CSV/JSON reporting. Gate: exhaustive small N/shard sizes plus random coverage tests, duplicates/missing/overlap/foreign shards fail, one and two real workers agree exactly on integer logical result, completed shards retained after crash and reused on workflow continuation; stable floating reduction documented/tested tolerance. No fabricated scientific findings.

**C4 — Result evidence, storage maintenance and backup.** Implement attempt-level logs/provenance, durable receipt, manifest verification, retention/GC dry-run, consistent backup and restore, integrity scrub. Gate: active refs cannot be deleted, stale uploads collectible after grace, backup/restore recovers completed experiment with verified digests, corrupt/missing blob reported and blocked from reuse, interruption during backup leaves no apparently valid partial snapshot. Document recovery point assumptions.

**C5 — SDK and CLI parity.** Implement typed SDK, full command surface in section 5, pagination, status/wait, authenticated downloads with local digest verification and idempotent request retry. Gate: black-box CLI from installed package submits actual jobs, waits and downloads verified outputs; cancel/drain and error exit codes correct; credential redaction; SDK and UI consume same API; no stale success after coordinator unavailable. Ship working example scripts and configuration files.

### Campaign D — Interactive grid studio

**D1 — Application shell and authentication.** Implement local assets, login/logout/session lifecycle, responsive navigation and API client; no external CDNs. Gate: real browser login, logout invalidates session, unauthorized page/API mutation blocked, no secret in storage/console, keyboard navigation and readable mobile viewport. Frontend cannot bypass role enforcement.

**D2 — Live overview and nodes.** Implement topology SVG, capacity/reservation cards, load history, real health and stale badges, worker detail and enroll/drain/revoke workflow. Gate: two enrolled real workers displayed with actual hardware data; disconnected node goes stale/offline within configured thresholds; null sensors distinguish from zero; drain and revoke reflect server response; UI survives polling error without fake state.

**D3 — Job monitor and evidence inspector.** Implement paginated filter/search, detail, attempt timelines, logs, artifacts and cancel/clone actions. Gate: actual jobs move queued→leased→running→terminal; retry generations distinguish; cancellation race accurately displayed; stale/failed response visible; XSS payload rendered as text; downloads verified; arbitrary job progress displays indeterminate not invented percent.

**D4 — Workflow and experiment composer.** Implement typed forms, dependency DAG, seed/shard/parameter preview, compatibility warnings, workflow submission and scientific results. Gate: user composes real sweep without editing source, invalid input receives actionable validation, real worker jobs run, logical result matches oracle, chart/table export matches manifest, DAG failed dependency display verified.

**D5 — Operations and visual quality.** Implement settings/health, event feed, pause/resume, storage/backup guidance and diagnostics. Add dark/light palette, local type, accessible contrast, loading/error/empty states and responsive layout. Gate: browser E2E uses actual coordinator with two child workers, capture five real screenshots, manually inspect key states and mobile layout, no overflow/contrast blockers; no unbounded polling history; pause/resume state persists. Deliver README screenshots from actual runs only.

### Campaign E — Distributed rendering and usable laboratory examples

**E1 — Numbered frame task profile.** Implement a deterministic CPU-only fixture rendering a visually coherent educational animation (e.g. pi convergence visualization) by independent frame range. Use pinned local renderer and seeds, exact frame numbering, validated manifest. Gate: output real PNGs, compare fixture frame checksums for same runtime profile across range partitions, no seams or duplicates, dimensions correct, cancellation doesn't publish partial range. Profile may generate a small test video without third-party assets.

**E2 — Validated MP4 assembly.** Implement reducer for ordered frame/chunk artifacts, allowlisted FFmpeg invocation, rational FPS, no arbitrary filter/URL, output manifest and ffprobe verification. Gate: produce actual 10–30 s 720p or 1080p demonstration, verify N decoded frames, correct duration within one frame, frame order and codec; compare known visual frames; missing/duplicate frames fail. FFmpeg unavailable locally is explicit blocker for video gate; provision full CI.

**E3 — Integration contract and adapter SDK.** Define versioned portable workload manifest, runtime fingerprint, task parameter schema, expected output and reducer. Include executable fixture adapters and illustrative AetherLife, MathStudio, Atlas, Circuit, MotionStudio, Rendering, CartoonStudio and CIVITAS manifests. Gate: external adapter fixture registered locally and run without source imports; unsafe manifest/profile override rejected; actual project integration remains explicitly unverified until I; no modification to other repos.

**E4 — Real multi-worker demonstrations.** Deliver one Monte Carlo experiment, one grid sweep, one DAG with failure/retry injection and one distributed render. Gate: actual coordinator+two worker processes with overlapping task intervals and validated results; record one-worker vs two-worker elapsed time, partition overhead and artifact bytes with hardware/runtime; no claimed speedup unless observed. Same-machine tests labeled as process-level distributed simulation, not physical LAN evidence. If two physical hosts accessible, add real LAN run; otherwise operator runbook and unverified physical-LAN claim.

**E5 — Operational tutorial and reproducible delivery.** Ship clean install/run examples, example manifests, reference output hashes where portable, logs, result evidence and backup/restore tutorial. Gate: fresh checkout in clean directory follows docs successfully; no absolute developer paths; examples offline after installation; meaningful failures and missing FFmpeg guidance; reproducible experiment from exported manifest and input artifacts. Deliver actual sample media and screenshots as CI artifacts or size-bounded repo assets.

### Campaign F — Verification, release and consolidation

**F1 — Independent state-model and property verification.** Build small reference model not sharing scheduler transition code; enumerate bounded lifecycle sequences, simultaneous claim/cancel/complete, expiry/restart, workflow dependency states. Gate: exact observable state/receipt/accounting parity under documented assumptions; preserved minimized counterexamples, fix regressions; no claim of formal proof from bounded enumeration. Scientific oracle and range arithmetic independently tested.

**F2 — Adversarial security and failure testing.** Attack real authenticated API, replay/stale generation, cross-worker artifact access, credential leak, malicious parameter names, symlinks, path traversal, upload limits, storage corruption, clock jumps, disconnections, killed coordinator/worker, hanging processes and partial writes. Gate: security/failure acceptance matrix with concrete witnesses, expected disposition and actual logs; no unresolved high-severity issue in supported trust model; explicitly document residual trusted-profile/worker and OS containment limitations. Separate reviewer from implementation pass.

**F3 — Performance and capacity baseline.** Benchmark cold/warm submission/claim, CAS throughput, queue drain, experiment wall time and memory overhead using reproducible fixtures, 1/2/4 worker processes, 100/1,000/10,000 queued jobs where machine permits. Gate: report hardware, OS, Python, profile, seed, workload, repetitions, p50/p95 or distribution, output equality, memory and disk usage; distinguish synthetic localhost from actual LAN. Suggested targets (not measurements): p95 claim <250ms with 1,000 ready jobs on a 4-core SSD machine, dashboard update <5s, idle worker <150MiB RSS, coordinator <300MiB RSS excluding cache, no unbounded logs/queue growth. Missed targets explained and tuned without semantic regression; no fabricated numbers or arbitrary target weakening.

**F4 — Full cross-platform CI.** Provision pinned Python 3.11/3.12 on Ubuntu and Windows; install package in clean env, run lint/type checks for core, unit/property, fault/security, integration with real processes, TLS, browser E2E and FFmpeg smoke. Split platform-specific tests appropriately with explicit reason and positive coverage on each applicable platform. Gate: full required matrix green at exact candidate SHA; no continue-on-error, deleted tests, skipped required jobs, synthetic success, canceled jobs treated as pass or stale runs from other commit. Keep logs and machine-readable test reports; upload sample outputs, screenshot and benchmark evidence. Scoped workflows during development; complete matrix for final integration/repair.

**F5 — Release candidate and handoff.** Consolidate verified implementation on reviewable branch/draft PR, update README (actual features, screenshots, commands, diagrams, scope), docs, changelog, security model, license notices, build wheel/sdist, example artifacts, evidence ledger and release checklist. Gate: install built package in clean environment, rerun smoke, verify candidate commit and status, document outstanding items separately. Do not tag/publish/merge without authorization or before required checks. Claim verified v1 only when all A–F gates pass; otherwise precise PARTIAL/BLOCKED state. No modification to sibling repos. Record completion report with links to PR and actual run evidence.

## 8. Campaigns G–L — complete subsequent implementation contracts

These are designed as genuine implementation phases, not marketing bullets. They depend on verified A–F. Each requires scoped tests, integrated full CI at campaign completion or consolidated milestone, updated docs, migration/backward compatibility review and actual evidence at candidate SHA. G–L may be executed together only if explicitly directed; preserve dependency order. Existing core guarantees are non-negotiable; do not broaden trust model silently.

### Campaign G — Robust scheduling, checkpointing and LAN administration

**G1 — Advanced scheduling policies.** Add configurable FIFO, priority+aging, fair-share by named local project, and locality preference based on cached immutable input digests. Resource eligibility and generation fencing remain authoritative. Fair-share charges accepted reservation-time (not claimed exact CPU seconds) over a sliding window, deterministic tie-break; weighted projects with bounded weights and caps. Locality optimization cannot starve nonlocal tasks or bypass priority policy. Gate: oracle traces for each policy, finite workload fairness and large-job reservation tests, repeatable scheduling given identical state, multi-poll oversubscription tests, benchmark against v1 with identical semantics/workload. No SLA/starvation guarantee under arbitrary arrivals.

**G2 — Explicit application checkpoint protocol.** Profile declares checkpoint schema/version, safe points, input/spec fingerprint and resume method. Checkpoints immutable CAS blobs with logical progress and attempt generation; publish only active authorized attempt; new attempt can consume validated latest compatible checkpoint. Never resume arbitrary process memory; if profile lacks support restart normally. Gate: deterministic checkpointed reference computation interrupted at multiple points yields same final result as uninterrupted; incompatible schema/spec and stale checkpoint rejected; missing/corrupt checkpoint fallback explicit; canceled job checkpoint retention policy documented; duplicate progress cannot skip logical work.

**G3 — Verified worker-local artifact cache.** Cache by digest, verify on admission/read or trusted immutable file contract, bounded disk with LRU/ref pins, interrupted downloads recover safely, never trust filename or remote digest without verification. Add configurable bandwidth concurrency limit. Gate: warm run transfers fewer bytes than cold run on controlled workload; cache poison, partial file, quota, eviction of active input and simultaneous fetch race tested; coordinator CAS remains authoritative; cache loss harmless. Measure actual overhead; no cache use across unapproved data boundaries.

**G4 — Credential lifecycle, role separation and audit.** Add explicit CA/server certificate rotation with old/new trust staged via owner-approved verified channel; worker token rotation, session expiry, operator read-only role, API key scopes and append-only logical audit. No self-issued trust from unverified network. Gate: rotation test with live workers, expired/revoked credentials fail, rollback documented, cross-role permissions negative tests, audit export redacts secrets. Audit is application-level append-only, not tamper-proof against database administrator. Backups exclude plaintext tokens and protect private keys.

**G5 — Opt-in discovery and node policies.** Add mDNS announcement/lookup limited to owner-enabled LAN, no active broad scanning; discovery returns endpoint and coordinator ID only; still require manual fingerprint verification/enrollment. Add schedules for worker availability, idle-only policy, thermal/power/battery telemetry with unknown state explicit, pause when policy thresholds exceeded. Gate: untrusted advertisement cannot enroll or change pinned endpoint; CPU-only/no-battery nodes work; simulate battery/thermal transitions and clock changes; schedule timezone documented, drain semantics preserved; no automatic machine wake/shutdown or network propagation. Provide opt-out and manual mode.

### Campaign H — GPU-aware heterogeneous computing

**H1 — Optional accelerator discovery.** Implement bounded, opt-in vendor probes (e.g. NVML or nvidia-smi if present) behind adapters; GPU UUID, backend, device count, total/free memory, driver/runtime reported with unavailable states; avoid mandatory CUDA package. Gate: physical CPU-only machine works with no vendor library, malformed/timeout probe harmless, fixture multi-GPU and actual GPU run if hardware available; no fabricated hardware evidence; stable device IDs and refresh semantics. Clearly distinguish installed driver from executable CUDA runtime.

**H2 — Per-device scheduling and isolation.** Extend resource vector with GPU count, backend, per-device memory budget and exclusive-device default. Allocate device IDs transactionally with CPU/memory, enforce local admission, set process-visible device mapping via trusted profile; never promise memory enforcement unless verified. Gate: concurrent claims cannot allocate same exclusive device; heterogeneous device requirements reject incompatible hardware; CPU fallback only for profile explicitly declaring equivalent mode; stale lease/quarantine and release semantics preserved. Fixture tests plus hardware-dependent smoke on actual device when available, otherwise GPU operational gate marked unverified.

**H3 — Optional CUDA compute profile.** Implement a genuinely executed accelerator reference workload (e.g. bounded vector transform or matrix multiply) using chosen optional backend; compare independent CPU oracle, define precision/tolerance, deterministic seed and data layout. No default dependency on GPU. Gate: actual GPU kernel run with hardware/runtime evidence, result parity within predeclared error, unsupported backend actionable error, device memory admission failure handled. If no real device available, implement and test CPU/dispatch but do not claim GPU verified; give exact command for user's RTX laptop. No automatic download of model weights or remote kernel source.

**H4 — Heterogeneous partition planner.** Add throughput profiles from measured runs, adaptive chunk sizing and scheduling by expected cost with bounded task sizes and stable logical partition semantics. Calibration scoped to machine/profile/version/workload; cold devices use conservative defaults; no prediction treated as guarantee. Gate: synthetic unequal worker oracle, exact coverage and result equality despite partition changes, compare static vs adaptive on same workload with overhead and variance; no semantic drift in seed/index. Cancellation/checkpoint compatibility revalidated.

**H5 — GPU and heterogeneous dashboard.** Add device inventory, reservations, utilization, VRAM and backend capability badges, CPU fallback status and job device allocation. Provide operator controls for GPU cap and disable. Gate: real API/UI integration, unavailable sensors not zero, stale telemetry and failed GPU job accurately displayed, CPU-only mode passes full matrix; actual hardware screenshot only if obtained. Document tested vs untested device/driver combinations and deployment instructions.

### Campaign I — Aether ecosystem adapters and rendering pipelines

**I1 — AetherLife and CIVITAS scientific adapters.** Inspect actual pinned sibling repo CLI/schema and licenses in read-only mode; build locally installable approved adapter profiles in AetherGrid, no sibling edits without approval. Partition by independent seed/parameter combinations; preserve simulation configs, exact input/runtime hashes and output contracts, aggregate with declared tolerances. Gate: run actual supported pinned versions, compare single-worker and distributed results with deterministic reference; reject unsupported version; record exact commands and outputs. Missing repo access is BLOCKED, never fake compatibility.

**I2 — AetherMathStudio, AetherCircuit and research adapters.** Inspect pinned APIs; implement independent parameter/verification jobs, static figures and circuit testbench batches with explicit logical inputs/outputs and semantics. Preserve source-specific mathematical invariants and test evidence. Gate: actual upstream executable fixtures run against real versions, compare reference outputs, no shared writable global state; unsupported tasks rejected; manifest provenance includes exact upstream commit. Do not split sequential simulation arbitrarily.

**I3 — AetherAtlas and video engine render adapter.** Inspect AetherAtlas, AetherMotionStudio, AetherRendering, AetherCartoonStudio and optional DocuFrame interfaces; implement adapters only for verified independent frame/chunk contracts. Scene/assets immutable, frame time global, fonts/assets local and licensed, optional audio staged by digest and muxed once with explicit offset/duration, subtitle timestamps preserved. Gate: actual render from at least one pinned external engine and real parallel worker runs; for each advertised adapter independently verify range/frame parity, scene continuity, audio duration, ffprobe and representative stills; unsupported stateful animations fail or use explicit boundary state, not silent seams. Others marked blocked until verified.

**I4 — Batch document and media processing.** Add approved deterministic local file transforms, image resize/thumbnail, PDF/text extraction where dependencies/license allow, video transcode presets, metadata provenance and bounded resources; no arbitrary shell/filter or external URL. Gate: real fixture media outputs, verify dimensions/pages/format and hashes, path/size/decompression bombs handled within supported threat model; cross-platform fixtures; canceled output not published. Distinguish extraction limitations, no invented text or media content.

**I5 — Integration registry and project templates.** Version adapter manifests, fingerprint local executable/package version plus config and dependencies as feasible; operator-installed profiles, compatibility matrix, read-only capability probe, example project submission templates and docs. Gate: installed adapter version mismatch prevents assignment, local profile approval required, tests exercise each claimed integration against pinned version, CI isolated from private credentials, no automatic fetching/installation of upstream code. Publish compatibility status and upgrade path, not unconditional cross-repo compatibility.

### Campaign J — Resilience, data transfer and scientific assurance

**J1 — Local coordinator durability hardening.** Add verified schema migrations with preflight backup, crash-recovery journal tests, explicit integrity checks and operator recovery procedures. Support graceful coordinator shutdown and restart without losing terminal state; keep one authoritative writer. Gate: process kill at transaction/CAS boundaries, migration failure rollback, backup restore to new machine with documented credential handling; no stale generation accepted. SQLite corruption is fatal/read-only recovery not pretend successful repair.

**J2 — Replicated backups and disaster recovery.** Optional owner-configured backup target on authorized mounted local/NAS path; encrypted backup option with explicit key management, manifest hashes, retention and restore drill. No live SQLite database on network share, no automatic overwrite or HA promotion. Gate: interrupted backup remains incomplete, tampering detected, key loss documented, restore verifies every referenced digest, old valid backup preserved, retention never deletes only valid snapshot. Report actual RPO/RTO measurements only for tested drill; no guaranteed availability.

**J3 — Resumable artifact transfer.** Implement bounded chunk upload sessions keyed to actor/attempt/generation, ordered offsets or validated nonoverlap chunks, per-chunk hashes and final whole SHA-256; server authoritative progress and expiration; resume only active session. Download range requests with digest verification after assembly. Gate: disconnect/retry duplicate chunks, wrong offset/hash, stale generation, quota, concurrent finalize and restart; final artifact equals original byte-for-byte, no partial accepted result. Benchmark actual bytes/time under controlled interruption.

**J4 — Failure-aware workflow continuation.** Add explicit operator clone/retry-from-failure for workflow, reuse prior successful shards only if immutable spec/profile/input/output contract and digests match; lineage links old/new workflow; never rewrite terminal history. Optional checkpoint and cache integration. Gate: diamond DAG partial failure, new upstream input invalidates all dependent reuse, corrupted artifact rejected, old results unchanged, reused result provenance and execution counts distinct; cancel/retry race safe. No reuse based on filename or display name alone.

**J5 — Redundant scientific verification.** Optional replicate pure tasks on independently enrolled compatible workers, compare exact digest for deterministic profiles or typed numeric tolerance with independent oracle; mismatch marks verification conflict and blocks certified result until operator resolves or new valid computation. Preserve all candidates; no majority correctness guarantee under collusion, shared bugs or compromised coordinator. Gate: injected wrong result, shared identical result, heterogeneous tolerance boundary and unavailable second worker; state clearly distinguishes computed/replicated/oracle-checked/conflict; no fake formal verification. Measure redundancy cost.

### Campaign K — Workflow authoring and observability

**K1 — Visual DAG editor.** Add drag/drop nodes, typed edges, reusable parameter templates, validation and undo/redo for draft only; server compiles canonical DAG and enforces limits. No arbitrary code expressions; bounded allowlisted parameter arithmetic if needed using strict parser. Gate: real browser create/edit/save/load/submit DAG, invalid cycles/types rejected server-side, undo/redo consistency, actual workflow result and lineage; keyboard alternative. Existing JSON/CLI remains authoritative.

**K2 — Scheduled experiments and resource windows.** Add local coordinator scheduling for operator-approved saved workflows, cron-like limited grammar/timezone, explicit missed-run policy (`skip` default or bounded catch-up), run idempotency by schedule+occurrence and quota. No unbounded background execution, external target or implicit new authorization. Gate: fake clock DST gaps/overlap, restart, duplicate tick, pause/delete, missed policy and queue quota; one occurrence creates at most one workflow; actual local timer smoke. UI shows next occurrence and history.

**K3 — Research dashboard and evidence reports.** Add parameter comparison tables, actual experiment plots, worker throughput/latency distributions, provenance drilldown, Markdown/HTML and CSV/JSON export, local assets. Gate: independent aggregation oracle for metrics, missing and stale data clearly indicated, failed attempts not counted as successful work, exported report matches stored manifests and exact inputs; actual screenshots. Statistical uncertainty stated; no inference of scientific significance from arbitrary examples.

**K4 — Structured operational telemetry.** Add bounded event streaming/resume cursor, log filtering, local Prometheus-compatible metrics endpoint (authenticated or explicit separate local bind), histogram units and labels with cardinality caps. Optional local alert rules for stalled queue, disk low, worker disconnected; notification in local dashboard, not external services by default. Gate: reconnect resumes without duplicate presentation, event gap detected and resync, slow client bounded, no credential/high-cardinality leak, alert thresholds and false-positive scenarios tested. Metrics never authorize mutations.

**K5 — Project workspaces and ergonomic tooling.** Add namespaced projects, per-project quota, pinned templates, experiment archive/export/import (safe schema + artifact validation), read-only sharing on authorized local roles. No hostile multitenancy claim; same operator trust model. Gate: cross-project access rules and quota enforced, export/import round-trip with digest validation, malformed archive/traversal rejected, UI works with multiple projects, workspace deletion requires confirmation and protects refs. Document migration from v1 default project.

### Campaign L — Performance, optional execution isolation and expansion SDK

**L1 — Profile and optimize scheduler/storage.** Measure queue scans, transaction contention, CAS transfer, serialization, worker polling, memory and browser overhead; choose justified indexes/batching/cache, no semantic weakening. Gate: compare exact v1/G/J baseline on equivalent pinned workloads and machine, state/receipt/digest parity, concurrency/fault/security regressions pass, record losses as well as wins; no performance claim without evidence. Large queue and long soak tests with bounded disk/logs.

**L2 — Optional native computational kernels.** Add extension boundary for trusted local compiled profiles (e.g. C++/Rust via explicit subprocess/protocol, optional CUDA backend from H); build portable baseline, pin compiler/runtime and license, no uploaded native code execution. Gate: actual compiled fixture with reference parity, ABI/protocol/version mismatch rejected, CPU-only Python fallback for profiles declaring equivalence, benchmark includes transfer/launch costs, cross-platform build matrix; unsupported architecture clearly labeled. No unsafe dynamic plugin loading from job JSON.

**L3 — Optional stronger OS execution containment.** Explore owner-installed local container runtime or delegated cgroup/Windows Job Object policies; explicit profile permission, read-only input mount, private scratch, no host network by default where supported, verified resource/process limits; no privileged container, host socket, broad mounts or automatic package installs. Gate: actual supported runtime smoke, test filesystem/network/resource policies and child escape attempts within model, fail closed if required enforcement missing, document unsupported OS/runtime combinations. Do not claim hostile-code sandbox or isolation stronger than measured.

**L4 — Extension SDK and protocol compatibility.** Define stable versioned profile manifest, parameter/result codecs, lifecycle hooks, checkpoints, reducers and capability reporting. Provide runnable trusted-local extension tutorial, conformance harness and version negotiation. Gate: independent sample plugin passes conformance, incompatible version rejects before execution, resource/authorization rules unchanged, older v1 manifests migrate or receive explicit supported error; no remote code distribution; SDK docs and license clear.

**L5 — Research-scale release and deployment matrix.** Deliver cumulative verified G–L release candidate with Windows/Ubuntu, optional hardware/backends, benchmark corpus, soak/fault/security matrix, disaster recovery drill and real integration evidence. Test 4–16 worker processes and larger queues with available resources, report physical LAN/GPU/heterogeneous tests separately. Gate: exact candidate full CI green; actual optional features verified on relevant runtime or explicitly marked unsupported/unverified (do not mark campaign complete if required hardware gate remains); old projects restore/migrate; review docs and release artifacts. Preserve single-coordinator trust model. Any future WAN/HA/multi-tenant redesign requires a separate proposal and threat model, not a hidden L-stage extension.

## 9. Acceptance matrix and evidence obligations

| ID | Invariant / capability | Minimum independent evidence |
|---|---|---|
| V01 | Terminal state and one accepted result | Concurrent cancel/complete and duplicate/stale receipt tests; reference transition model |
| V02 | Generation fence | Expired worker completes after new lease; reject with no artifact publication |
| V03 | Reservations | Concurrent pulls, randomized state sequences, restart reconciliation, final local admission |
| V04 | Deterministic scientific result | Scalar reference; same seed/index across shards, process counts and supported OS |
| V05 | DAG integrity | Cycle rejection, atomic workflow insertion, dependency propagation and diamond workflow |
| V06 | Storage integrity | Digest/size checks, partial writes, concurrent upload, ENOSPC, DB rollback, restore and corruption injection |
| V07 | Transport and roles | Real verified TLS, wrong pin, unauthorized roles, revoked tokens, replay, CSRF, cross-worker scoping |
| V08 | Execution scope | Fixed profile dispatch, injection and path adversaries, no arbitrary execution, bounded subprocess and log handling |
| V09 | Process containment | Actual supported Windows Job Object and POSIX process group child/grandchild tests; accurately labeled limitations |
| V10 | Failure recovery | Controlled disconnect, kill coordinator/worker, restart, stale generation and lost result acknowledgment |
| V11 | Usability | Real browser flow, actual node/job state and screenshots, accessibility/viewport inspection |
| V12 | Video | Actual MP4, decoded frame count/order and dimensions, frame timing, range coverage, sample stills |
| V13 | Portability | Installed package on Windows/Ubuntu; space/Unicode paths; offline runtime after installation |
| V14 | Capacity | Reproducible baseline; queue/latency/transfer/RSS measurements with actual hardware disclosure |
| V15 | Release | Exact candidate SHA, full required green CI, clean install, versioned docs and artifacts |
| V16 | Physical LAN | Actual two-host enrolled demonstration if accessible; otherwise operator test plan and explicitly unverified physical-LAN operation |
| V17 | Optional hardware | Actual device and runtime evidence for any hardware-specific verified claim; CPU-only default fully functional |

### 9.1 Manual physical LAN smoke (operator can execute after v1)

1. Install same pinned release on a coordinator and two explicitly authorized machines; choose LAN interface, firewall private-network rule and known endpoint. Verify certificate fingerprint in person or trusted local channel. Pair each with a separate token. Use nonadministrator user accounts.
2. Confirm nodes have distinct worker IDs, hardware inventory and profile fingerprints. Set safe caps (especially old 2–4 GiB machines), leave OS memory reserve, enable no GPU requirement. Submit pi experiment with at least four shards per worker and inspect actual overlap across host IDs.
3. Run same spec locally and compare logical count/hits, then render the example; compare frame coverage and manifests. Download outputs and verify digests. Record network type, link speed if measured, OS, CPU, RAM, artifact bytes and elapsed time. Do not equate aggregate CPU inventory to measured throughput.
4. Disconnect one worker from LAN mid-pure task (or stop its worker), observe stale state, lease expiry and bounded retry. Reconnect, verify old attempt cannot publish and local process status accurately reported. Drain a node; verify no new work until resume. Revoke test credential and verify cannot claim. Restore normal network; do not interrupt unrelated devices or processes.
5. Create verified backup, restore in new data dir on loopback with isolated credentials, check completed result and artifact hashes. Save screenshots/logs without secrets. Record any unverified capability or failed gate.

### 9.2 Reference failure scenarios

- Worker receives grant but coordinator response is lost: worker may not execute, lease eventually expires; retry bounded; no duplicate result accepted. Worker receives success acknowledgment lost: repeated exact completion returns same receipt.
- Coordinator crashes after final blob but before metadata commit: orphan safe, no success exposed. Crash after successful commit: restart retains result and manifest; no retry of terminal job. Missing referenced blob after disk corruption: readiness/integrity failure, refuse reuse.
- Clock advances/backtracks: live monotonic lease authority; coordinator restart fences old active attempts; worker watchdog uses acknowledged lease, not coordinator wall clock. A dead worker cannot hold new reservations indefinitely; its old physical process may still exist, hence quarantine/reconciliation.
- Worker lies about profile or result: enrollment authenticates identity, not computation truth. Never advertise verified scientific correctness from authentication alone; J5 can add independent replicated checks.
- Two logical jobs have same name: IDs and manifest references disambiguate. Duplicate worker install clones config: reject concurrent conflicting boot identities, require explicit reconciliation; no automatic duplicate registration.
- Valid output with unsafe filename, excessive size or unknown output entry: reject before publication. Log content may be hostile text; sanitize display and cap bytes. No secrets in command lines.
- GPU absent, FFmpeg missing, low RAM: report actual missing capability; CPU work still supported where admitted. Incompatible required profile is blocked with reason; no fallback silently changing result semantics.

## 10. Repository guidance files

### Suggested AGENTS.md (adapt to existing repository; preserve stronger requirements)

```markdown
# AetherGrid engineering rules

Read the master specification and active campaign ledger before implementation. Preserve working code and history. Build real core behavior before UI; minimum trust controls are part of the core, not deferred compliance.

- One authoritative coordinator and transactional state machine. Generation-fenced result publication; do not claim exactly-once computation or instant remote process termination.
- Worker installation/enrollment is explicit, authorized and authenticated. No arbitrary remote shell, uploaded executable execution, hidden persistence, scanning or automatic remote install. Only approved local profiles and strict input/output contracts. CPU-only and offline runtime are required.
- State, reservation, artifact and provenance invariants are not negotiable. Never weaken a test to pass CI; independently verify with actual process and failure scenarios. Mark unverified hardware/physical LAN clearly.
- Every implemented stage includes scoped tests, evidence record and docs. Use a full matrix at final integration and repairs. Never label stale, skipped or canceled checks as passed.
- Keep dependencies minimal and pinned. Do not mutate sibling repositories; verify license and compatibility for copied code. Do not expose keys, tokens or local private paths.
- No fabricated screenshots, benchmarks, results, hardware or CI. Use exact commit and actual outputs. Do not merge without authorized verified gates.
- If blocked, persist implementation and identify precise missing capability and commands to finish. Do not replace required behavior with placeholders or mocks.
```

### Suggested CLAUDE.md

```markdown
Follow AGENTS.md and the master handoff. Recover active campaign, branch HEAD, CI and ledger before changes. Work forward from evidence and existing implementation; do not reread unrelated files. Use scoped tests per stage, independent adversarial review before acceptance, and the complete matrix for final integration. Keep simulation determinism, durable state, bounded resource handling, TLS identity and fencing intact. Never claim unsupported hardware, sandbox or exactly-once guarantees. Produce actual artifacts and test logs. No unapproved sibling repo changes or unverified merges. Record a precise continuation handoff if context or execution access is exhausted.
```

### Suggested campaign ledger format

```yaml
stage: A4
requirement: V02
candidate_sha: actual-commit-sha
status: PLANNED  # PLANNED | IN_PROGRESS | PASS | FAIL | PARTIAL | BLOCKED | UNVERIFIED
verification:
  command: exact-command-when-executed
  environment: recorded-runtime-when-executed
  artifact: actual-evidence-path-when-available
  result: not-executed
limitations: []
next_action: implement-and-test
```

Do not insert illustrative values into a real evidence ledger as observed facts. Use stable IDs and append records; prior PASS invalidated by a semantic change must be reverified at appropriate scope. No sibling branch evidence transfer without revision checks.

## 11. Execution prompts for new ChatGPT/Codex sessions

### 11.1 Initial A–F implementation prompt (copy as-is with this Markdown attached)

> Execute the attached AetherGrid Master Implementation Handoff end to end.
>
> Use UCS-Pro R7, Trillion Developer++, Algorithm Foundry, Cognitive Expansion Operator v2.0, OmO Controller, Aether Synthesis, Adversarial Reviewer, Assurance Kernel and any other relevant available skills. Activate Trillion Protocol.
>
> Target repository: https://github.com/SaridakisStamatisChristos/AetherGrid
>
> Inspect the actual repository, branch, CI and existing instructions. Implement Campaigns A–F, all subcampaigns A1–F5, in full. Follow core-code-first development, including minimal execution trust controls from the start.
>
> Build a genuinely usable local-first, CPU-capable LAN distributed computation platform for Windows and Ubuntu, with explicitly enrolled workers, hardware inventory, resource-aware scheduling, durable SQLite state, leases, fencing, bounded retry, cancellation, verified artifact storage, scientific workflows, a real dashboard, CLI/SDK, and distributed rendering examples.
>
> Preserve every resource, security, persistence, lifecycle, reproducibility and failure-recovery contract. Use approved local workload profiles only; no arbitrary remote shell, silent remote deployment, uploaded executable execution, or untrusted code sandbox claims. Never claim exactly-once execution. CPU-only is mandatory; GPU support is an optional expansion. Use actual child workers, real TLS, real outputs and independent oracles. Make autonomous engineering decisions. Run scoped tests during development; reserve the complete CI matrix for final integration and necessary repairs.
>
> No placeholders, fabricated benchmarks, fake dashboards/screenshots, invented hardware evidence, weakened tests, skipped required verification, or claims of physical LAN/GPU operation without actual evidence. Preserve existing source and history. Do not modify sibling repositories or merge unverified changes.
>
> Deliver the verified v1.0 release candidate with working examples, installation scripts, complete documentation, actual screenshots/videos, test and CI evidence, and exact operator deployment instructions. If execution constraints prevent completion, preserve all work and list the exact outstanding gates.
>
> Campaigns G–L are fully specified in Section 8. Do not begin them before A–F are complete unless explicitly directed. Execute without routine questions.

### 11.2 Subsequent G–L expansion prompt

> Continue the attached AetherGrid Master Implementation Handoff. Use UCS-Pro R7, Trillion Developer++, Algorithm Foundry, Cognitive Expansion Operator v2.0, OmO Controller, Aether Synthesis, Adversarial Reviewer, Assurance Kernel and relevant available skills. Activate Trillion Protocol.
>
> Target repository: https://github.com/SaridakisStamatisChristos/AetherGrid
>
> Recover live branch/HEAD, CI, implemented A–F features and evidence. Close any outstanding A–F gates first; do not assume completion from PR titles or earlier narrative. Implement G1–L5 in full following dependency order. Use actual CPU-first execution, optional hardware detection and verified GPU paths only, explicit checkpoint/resume, safe artifact cache and transfer, real pinned Aether integrations, reliable backups, independent scientific verification, advanced workflow UI, observability and justified performance optimization.
>
> Inspect sibling repositories read-only when needed; obtain separate authorization for changes. Preserve original semantics, migration compatibility, security scope and result fencing. Do not import external code without license verification. No false compatibility or unsupported hardware claims. Use scoped verification until final integrated matrix; do not merge without exact-commit verified checks and authorization. Deliver cumulative release candidate and precise evidence/limitations.

### 11.3 Recovery prompt if the session is exhausted

> Resume AetherGrid from the actual repository and current branch, active ledger and master handoff. Inspect latest CI and unresolved operations before performing any mutation. Reconcile unknown commit/merge outcomes rather than repeating blindly. Continue the first incomplete gate and preserve all previous valid implementation, contracts and evidence. Use the same skills and scoped verification; only full CI at the designated integrated milestone. Do not reimplement working modules or claim completion without evidence. Return a precise next-step handoff if blocked.

## 12. Final design decisions and limitations

This handoff chooses a central SQLite coordinator, outbound worker pull, explicit local enrollment, a Python CPU-first execution path and trusted preinstalled profiles. These are engineering decisions for speed and simplicity, not requirements supplied independently by the owner. They intentionally avoid general remote shells, distributed consensus, live process migration, public network exposure, mandatory cloud and heavy cluster frameworks. Optional native acceleration, adapters, stronger containment and hardware-dependent functionality are deferred to explicit later campaigns. The aim is useful personal infrastructure, not an enterprise cloud replacement.

The two-day development target applies to the bounded initial release, not to all 60 stages; even A–F is ambitious, and actual delivery depends on tool access, environment and test results. No implementation, package compatibility, physical network, benchmark, GPU, external adapter or CI claim has been verified by this specification alone. The target repository was not inspected or modified during handoff preparation. Future integration names are proposed until their actual interfaces and licenses have been inspected. The architecture and failure contracts were developed using the available ArchitectAgent, ACO and AdversarialReviewer guidance; this is a design document, not independently certified software.

**End of specification.**