# A–F release checklist

- [x] Coordinator, durable state, leases, bounded retry, DAG, approved profiles, immutable accepted inputs, authenticated TLS and worker containment implemented.
- [x] Full four OS/Python clean-installed package matrix passed at 86ad859a before closure IV–V.
- [x] New closure: native bounded logging, lost claim response replay, DB/log/retained-job quotas, worker-side assembly, actual operator CLI parity and response contracts, additional race tests and visual fixes.
- [x] Earlier real browser images manually inspected (eight at 683881ac, artifact 15826975631); improvements implemented. Review updated screenshots and test results for final revision.
- [ ] Exact consolidated revision full qualification green. Use Actions run on the current SHA, not prior evidence.
- [ ] Review final package notices and confirm owner-selected distribution license. No license grant inferred from repository visibility.
- [ ] Separate release authorization; do not merge/tag/publish without it.
- [ ] Optional physical LAN acceptance on authorized hosts; operator runbook provided. No physical LAN or GPU verification claim.
- [ ] Independent external security review if required by owner. In-session adversarial pass and automated evidence are not independent third-party certification.

Explicit limits: no arbitrary remote execution, non-Byzantine trusted profile model, bounded artifacts, conservative manual reconciliation of uncertain process termination, no hard total filesystem quota. No G–L work.

See evidence.md, adversarial-review.md and operations.md for exact observed evidence and scope.
