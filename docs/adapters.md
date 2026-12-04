# Operator adapter contract v1

The runnable fixture is `examples/adapter_file_transform.py`, using `aethergrid.sdk.Grid` to import bytes, submit a fixed locally installed profile, wait for a terminal receipt and download verified bytes. The SDK operates over authenticated pinned TLS. It cannot register or install executable code on remote machines. There are six built-in approved profiles at this checkpoint (including the FFmpeg-capable assembly reducer), including `file_transform:1` and `pi_reduce:1`.

`examples/adapter-manifests.json` describes eight illustrative sibling-engine mappings. They are integration design examples, not executable registrations or claims that the actual sibling repositories are supported. Each actual integration needs a locally installed, explicitly approved implementation with its own validation, version, runtime fingerprint, resource and output contract. No job can specify executable paths, shell commands, package installers or URLs.

Immutable input references are either `{name,digest,size}` for imported/accepted bytes or `{name,job,output}` for a declared dependency. A workflow may refer to a preceding node using `{name,node,output}` and the coordinator resolves it to a durable job UUID. Accepted outputs are pinned in the resolved-input table and recorded in receipts. Each individual input or output remains bounded to 1 MiB. File transform supports only byte reversal and ASCII uppercase. Scientific reducers check logical shard coverage and exact integer/rational results. Trust is limited to enrolled approved workers; this is not Byzantine verification.

## Separately installed fixture

The optional seventh approved profile is the separately packaged `adapters/fixture` example (`xor_a5`). Install only on authorized hosts, using the existing pinned build environment:

```sh
python -m pip install --no-build-isolation --no-deps adapters/fixture
aethergrid profile approve-fixture --data-dir grid-data
aethergrid profile approve-fixture --data-dir worker-a
aethergrid profile list --data-dir worker-a
```

Use the actual existing coordinator and worker data directories; repeat the approval locally for each authorized worker and restart services. Distribution location and source fingerprint are checked, and the fixture is not advertised without explicit approval. Restore requires explicit reapproval. This is a fixed example of a locally installed package, not arbitrary package registration, remote installation or a general plugin sandbox. The installed-package qualification runs the real external fixture. `GET /v1/profiles` exposes manifests and `GET /v1/openapi` exposes the versioned API description to an authenticated operator.
