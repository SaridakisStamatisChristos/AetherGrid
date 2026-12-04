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

The same idempotency key with the same experiment plan reuses its submitted workflow; the CLI downloads accepted outputs and reduces counts. If the experiment times out, the workflow persists.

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
Restore replaces trust and revokes old workers. Store backup directories privately; they include operational metadata and hashed credentials, not private server keys. Current backup is not a power-loss-certified snapshot. No GC is enabled.

## Recovery limitations

On coordinator restart, prior leases are fenced and workers quarantined. Worker boot/session reconciliation is not yet complete; revoke the old identity and explicitly pair a fresh worker directory after confirming no old process is active. Never delete an active-attempt journal before independently verifying termination. Windows credential ACL hardening, process-grandchild/kill fault tests and network partition verification are outstanding.

LAN test plan after acceptance: install identical pinned package on authorized machines, initialize with selected private IPv4 SAN, start with --listen-lan --host ADDRESS, transfer the CA out of band and verify the server fingerprint, permit only the chosen private subnet via operator-managed firewall, pair separately, compare one/two-worker results, interrupt one worker, check fencing and recovery, restore a verified backup. No automatic firewall changes or network scanning.

## Session recovery and quotas (Closure I)

Each worker process now generates a fresh boot identity. The coordinator refuses another process using the same installed credential until clean session close or operator reconciliation. On an uncertain shutdown, stop the old worker and verify its owned children have terminated. Quarantine the identity if not already quarantined, then explicitly attest termination:

```sh
aethergrid worker quarantine WORKER_ID --ca grid-data/pki/ca.pem --fingerprint PIN
aethergrid worker reconcile WORKER_ID --confirm-terminated --ca grid-data/pki/ca.pem --fingerprint PIN
```

A stale local active-attempt journal still requires operator inspection and manual removal only after confirmed termination. This is conservative manual recovery, not autonomous orphan-process recovery. A malicious credential holder is not a trusted worker; revoke compromised credentials rather than reconcile them.

Coordinator serve options: --storage-quota-bytes (default 1073741824) and --max-pending-jobs (default 10000). Storage quota covers CAS file bytes including orphans; SQLite, logs and other directories are not covered. Pending queue capacity excludes terminal records. GET /v1/storage and GET /v1/storage/gc-plan are operator-only; the latter is a read-only preview retaining accepted and active staged artifacts. No destructive GC operation is enabled.

## Transfer and profile compatibility changes

Workers now stream binary outputs with exact size and SHA-256 and independently verify accepted downloads. A source fingerprint mismatch prevents scheduling; upgrade coordinator and workers together. Prior inventory records without fingerprints cannot receive work until a fresh valid inventory is reported. Source fingerprint is not a security attestation of remote execution.

The 1 MiB per-blob limit remains. Transfers are not resumable. The protected Windows DACL for private credentials and server keys allows the installing account and SYSTEM only. Existing insecure key/config files will fail closed; use a new disposable development configuration or explicitly secure existing files under the original local account before running. Never weaken private permissions to bypass an error. On Linux private files must be mode 0600 or stricter. Local account and privileged administrators remain trusted.

## Data imports and durable experiments

Operator imports immutable bytes with `aethergrid artifact import FILE --ca CA --fingerprint PIN`. Use returned digest and size in a job input named `input.bin` for `file_transform:1` with operation `ascii_upper` or `reverse`. Input authorization is restricted to the active owning worker and attempt generation. Upstream input `{name,job,output}` requires that job as a dependency; workflow input `{name,node,output}` resolves a local node reference. Inputs and accepted outputs are preserved in backups. Per-blob limit remains 1 MiB.

Use `aethergrid experiment run examples/pi-sweep.json --ca CA --fingerprint PIN --csv results.csv` for canonical durable pi experiments with a real worker reducer. Run `aethergrid experiment list` or `aethergrid experiment status ID` with the same network options. Re-submission of identical seed, trial count and shard size returns the existing experiment. Max 64 shards. The old optional --key flag is retained for CLI compatibility but canonical identity controls reuse.

`aethergrid render run examples/render-demo.json --ca CA --fingerprint PIN --key render-demo --out pi.mp4` submits a durable render workflow and verifies/assembles its 120 frames with locally installed FFmpeg. Use the same key and spec to reuse completed jobs; output must be a new path. Currently the fixture is 1280x720, 12 fps, 10 seconds, with shard size 1–12. Encoding runs on the operator machine. See [adapter contract](adapters.md).
