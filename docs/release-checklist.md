# A–F release checklist

- [x] Coordinator, durable state, leases, bounded retry, DAG, approved profiles, immutable accepted inputs, authenticated TLS and worker containment implemented.
- [x] Full four OS/Python clean-installed package matrix passed at 86ad859a before closure IV–V.
- [x] New closure: native bounded logging, lost claim response replay, DB/log/retained-job quotas, worker-side assembly, actual operator CLI parity and response contracts, additional race tests and visual fixes.
- [x] Earlier real browser images manually inspected (eight at 683881ac, artifact 15826975631); improvements implemented. Final qualification screenshots inspected and preserved in [visual gallery](visual-gallery.md).
- [x] Exact approved implementation revision `7606c418` passed all six [qualification jobs](https://github.com/SaridakisStamatisChristos/AetherGrid/actions/runs/47306803311).
- [x] Owner delegated license selection; Apache-2.0 selected and recorded in the root LICENSE and package metadata.
- [ ] Review final package notices before publishing release artifacts.
- [x] Owner explicitly approved PR #1 merge; merged as `20640ee2`. This is not authorization to tag or publish a release.
- [ ] Optional physical LAN acceptance on authorized hosts; operator runbook provided. No physical LAN or GPU verification claim.
- [ ] Independent external security review if required by owner. In-session adversarial pass and automated evidence are not independent third-party certification.

Explicit limits: no arbitrary remote execution, non-Byzantine trusted profile model, bounded artifacts, conservative manual reconciliation of uncertain process termination, no hard total filesystem quota. No G–L work.

See evidence.md, adversarial-review.md and operations.md for exact observed evidence and scope.
