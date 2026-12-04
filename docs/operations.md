# Development operator runbook

Status: partial implementation. Use a disposable loopback test environment. Physical LAN activation is implemented as an explicit private IPv4 bind option but not accepted for deployment until remaining security/recovery gates close.

## Loopback

Install per README. In terminal 1:

```sh
aethergrid coordinator init --data-dir grid-data
aethergrid coordinator serve --data-dir grid-data
```

Save the displayed operator credential securely, separately from logs; never commit it. The init prints the server fingerprint and CA path. Replace PIN below with that verified fingerprint. Commands ask for the operator credential interactively unless AETHERGRID_TOKEN is set in the process environment. Avoid recording secret output.

In terminal 2:
```sh
aethergrid enroll create --ca grid-data/pki/ca.pem --fingerprint PIN
aethergrid worker pair --url https://127.0.0.1:8745 --ca grid-data/pki/ca.pem --fingerprint PIN --config worker-a/worker.json --cpu-slots 1 --memory-mib 256 --scratch-mib 64
aethergrid worker run --config worker-a/worker.json
```

Repeat in another terminal with a fresh pairing token and separate worker-b directory. Ensure real detected RAM/disk capacity suffices. Use nonadministrator user accounts. For Windows use forward slashes or native path separators.

In another terminal:
```sh
aethergrid workers list --ca grid-data/pki/ca.pem --fingerprint PIN
aethergrid experiment run examples/pi-sweep.json --ca grid-data/pki/ca.pem --fingerprint PIN --key experiment-demo-1
```

The canonical experiment identity reuses its submitted workflow; the reducer executes as an approved worker job and the CLI downloads verified accepted results. If the experiment times out, the workflow persists.

For browser access, independently verify the server fingerprint and configure the private CA in a dedicated local browser profile via the browser/OS's documented trust mechanism. The project never modifies system trust automatically. Navigate to https://127.0.0.1:8745 and authenticate as operator. Never bypass certificate warnings for a real deployment.

## Development video test

Install FFmpeg/ffprobe with H.264 encoder via a trusted local package manager. In the installed checkout run:
```sh
python tests/render_smoke.py
```
This creates an isolated loopback coordinator and two worker processes; outputs are written under evidence/render. It is not a physical LAN benchmark. No arbitrary FFmpeg options are taken from job parameters.

## Offline backup

Stop coordinator and workers first. The backup CLI opens the database under the single-instance lock; startup conservatively fences old leases. Do not use this command on a live coordinator.
```sh
aethergrid backup create --data-dir grid-data --out backup-demo
aethergrid backup verify backup-demo
aethergrid backup restore backup-demo --out restored-grid
```
Restore replaces trust and revokes old workers. Store backup directories privately; they include operational metadata and hashed credentials, not private server keys. Snapshot publication flushes copied files and directory metadata where supported; this is not a power-loss-certified snapshot. Explicit GC is available as described below.

## Recovery limitations

On coordinator restart, prior leases are fenced and workers quarantined. Boot/session fencing and explicit reconciliation are implemented. Inspect the local journal and confirm the owned process tree has terminated before recovering. Windows protected credential ACLs, child/grandchild termination and actual endpoint-disconnect tests have passed in scoped CI; no claim of containment against hostile privileged users.

LAN test plan after acceptance: install identical pinned package on authorized machines, initialize with selected private IPv4 SAN, start with --listen-lan --host ADDRESS, transfer the CA out of band and verify the server fingerprint, permit only the chosen private subnet via operator-managed firewall, pair separately, compare one/two-worker results, interrupt one worker, check fencing and recovery, restore a verified backup. No automatic firewall changes or network scanning.

## Session recovery and quotas (Closure I)

Each worker process now generates a fresh boot identity. The coordinator refuses another process using the same installed credential until clean session close or operator reconciliation. On an uncertain shutdown, stop the old worker and verify its owned children have terminated. Quarantine the identity if not already quarantined, then explicitly attest termination:

```sh
aethergrid worker quarantine WORKER_ID --ca grid-data/pki/ca.pem --fingerprint PIN
aethergrid worker reconcile WORKER_ID --confirm-terminated --ca grid-data/pki/ca.pem --fingerprint PIN
```

A stale local active-attempt journal requires operator inspection and explicit recovery after confirmed termination. This is conservative manual recovery, not autonomous orphan-process recovery. A malicious credential holder is not a trusted worker; revoke compromised credentials rather than reconcile them.

Coordinator serve options: --storage-quota-bytes (default 1073741824) and --max-pending-jobs (default 10000). Storage quota covers CAS file bytes including orphans; SQLite, logs and other directories are not covered. Pending queue capacity excludes terminal records. GET /v1/storage and GET /v1/storage/gc-plan are operator-only; the latter is a read-only preview retaining accepted and active staged artifacts. Explicit selected-digest collection is available; it rechecks references and retention before unlinking.

## Transfer and profile compatibility changes

Workers now stream binary outputs with exact size and SHA-256 and independently verify accepted downloads. A source fingerprint mismatch prevents scheduling; upgrade coordinator and workers together. Prior inventory records without fingerprints cannot receive work until a fresh valid inventory is reported. Source fingerprint is not a security attestation of remote execution.

The 1 MiB per-blob limit remains. Transfers are not resumable. The protected Windows DACL for private credentials and server keys allows the installing account and SYSTEM only. Existing insecure key/config files will fail closed; use a new disposable development configuration or explicitly secure existing files under the original local account before running. Never weaken private permissions to bypass an error. On Linux private files must be mode 0600 or stricter. Local account and privileged administrators remain trusted.

## Data imports and durable experiments

Operator imports immutable bytes with `aethergrid artifact import FILE --ca CA --fingerprint PIN`. Use returned digest and size in a job input named `input.bin` for `file_transform:1` with operation `ascii_upper` or `reverse`. Input authorization is restricted to the active owning worker and attempt generation. Upstream input `{name,job,output}` requires that job as a dependency; workflow input `{name,node,output}` resolves a local node reference. Inputs and accepted outputs are preserved in backups. Per-blob limit remains 1 MiB.

Use `aethergrid experiment run examples/pi-sweep.json --ca CA --fingerprint PIN --csv results.csv` for canonical durable pi experiments with a real worker reducer. Run `aethergrid experiment list` or `aethergrid experiment status ID` with the same network options. Re-submission of identical seed, trial count and shard size returns the existing experiment. Max 64 shards. The old optional --key flag is retained for CLI compatibility but canonical identity controls reuse.

`aethergrid render run examples/render-demo.json --ca CA --fingerprint PIN --key render-demo --out pi.mp4` submits a durable render workflow and verifies/assembles its 120 frames with locally installed FFmpeg. Use the same key and spec to reuse completed jobs; output must be a new path. Currently the fixture is 1280x720, 12 fps, 10 seconds, with shard size 1–12. An eligible worker with local FFmpeg and ffprobe assembles and verifies the MP4 as a final DAG reducer job. The operator downloads the accepted digest and independently verifies decoded order and timing before publishing the local file. See [adapter contract](adapters.md).

## Current maintenance commands

Inspect the journal on the worker host, after stopping the worker service. Verify the entire owned process tree independently; a missing recorded child identity does not prove all descendants stopped. Only then attest termination. Never use a PID alone to identify or kill a process.

```sh
aethergrid worker inspect-journal --config worker-a/worker.json
aethergrid worker recover-local --config worker-a/worker.json --confirm-terminated
```

Then use the coordinator quarantine/reconcile procedure above (or revoke and enroll anew if compromise is suspected). Resume only after verification. Coordinator restart conservatively fences prior leases, and live retry deadlines use monotonic time. Startup scrub blocks dispatch on missing/corrupt referenced blobs until an explicit successful scrub.

```sh
aethergrid storage status --ca grid-data/pki/ca.pem --fingerprint PIN
aethergrid storage gc-plan --ca grid-data/pki/ca.pem --fingerprint PIN
aethergrid storage gc-collect --ca grid-data/pki/ca.pem --fingerprint PIN --confirm DIGEST
```

Replace DIGEST with a reviewed eligible digest; never assume the preview is a reservation. The coordinator rechecks retention and all accepted/imported/resolved/live-stage references. No automatic destructive GC is enabled. Retained jobs and log bytes have explicit aggregate limits, and SQLite has a page cap. WAL and temporary-file overhead are not hard OS filesystem quotas. Python and native stdout/stderr capture are bounded per attempt.

## Authorized physical LAN acceptance (not yet executed)

Use a new private data directory and identical pinned builds. On an authorized coordinator choose its actual private IPv4 address (example 192.168.1.10, replace it):

```sh
aethergrid coordinator init --data-dir lan-data --host 192.168.1.10
aethergrid coordinator serve --data-dir lan-data --host 192.168.1.10 --listen-lan
```

Copy only the CA certificate out of band to each authorized worker, independently check the displayed server fingerprint, and create separate one-time pairing tokens with the operator CLI using `--host 192.168.1.10`. On each worker substitute the verified fingerprint and local CA path:

```sh
aethergrid worker pair --url https://192.168.1.10:8745 --ca /path/to/ca.pem --fingerprint PIN --config worker-data/worker.json --cpu-slots 1 --memory-mib 256 --scratch-mib 64
aethergrid worker run --config worker-data/worker.json
```

On the operator host run the existing experiment and render examples with `--host 192.168.1.10`, compare exact scientific counts and artifact digests against loopback, record overlapping attempt intervals, intentionally disconnect one enrolled worker, verify lease fencing and supervised recovery, then stop the cluster and verify backup/restore. Record OS, Python, build SHA and the measured results without credentials or network secrets. No firewall changes are automatic; restrict access to the authorized private subnet. Do not expose publicly. This is a test procedure, not deployment approval.

## Additional closure controls

Coordinator flags: `--db-quota-bytes` (default 512 MiB), `--log-quota-bytes` (64 MiB), `--max-total-jobs` (100000). These are in addition to the pending queue and CAS byte limits. Admission reserves estimated metadata headroom; SQLite's page cap is enforced on each connection. WAL, temporary files, backups and other files are not included in the hard page limit. Keep adequate free disk and monitor the storage view. Existing data over a configured limit fails closed. If the physical disk is exhausted, no software can guarantee successful new writes or terminal acknowledgments. No automatic history deletion is performed.

Lost claim responses can replay only the same unstarted offer in its authenticated session, without extending its deadline. On normal cleanup, the worker persists proof of process-tree termination before deleting the local journal. A proven-clean journal can be automatically cleared; absence of a PID alone is never treated as proof. Unknown tree termination still requires explicit operator attestation, and quarantined coordinator sessions still require reconciliation. This is intentionally conservative.

Native pipe capture retains the first 4096 bytes and drains the remainder without unbounded growth; Python profile log is also bounded. Combined uploaded text is capped at 8192 UTF-8 bytes and the current bearer token is redacted. Logs may be unavailable following disconnect or quota exhaustion. Do not write secrets in approved profile logs.

New operator commands include `workflow submit FILE --key KEY`, `workflow list`, `workflow status ID`, `artifact list`, `metrics`, `ready`, `events`, `experiment preview FILE` with the usual network flags. SDK exposes the same operator surfaces including verified download, enrollment, worker controls and storage maintenance. An assembly-capable worker needs local FFmpeg/ffprobe with libx264; no runtime installation or executable override via job input is allowed. The coordinator can run without FFmpeg. Operator-side verification needs FFmpeg/ffprobe. The sample MP4 remains bounded to 1 MiB; non-fixture rendering is not promised.
