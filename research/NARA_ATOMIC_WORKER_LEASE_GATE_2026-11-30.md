# Atomic worker leases

Baseline: `97470298a1d5e4745f8f64a8672b13adb7b1bb17`.
Two deterministic regressions failed before the change: two independent SQLite
connections synchronized immediately before persistence both claimed the same
task, and a delayed heartbeat restored an already released lease to active.

Lease writes now validate the expected previous lease and exclusivity inside the
same immediate SQLite transaction as the event append and projection update.
Updates pass the snapshot they read; stale expiry is discarded when a heartbeat
or terminal update won first. The fleet loss and Kanban stale hooks use the same
compare-and-swap path. Historical event replay is unchanged. Idempotent writes
still return the current projection, and the service returns that current lease
rather than an obsolete candidate status.

The concurrent tests spawn independent processes against one SQLite database,
for both initial claim and reclaim after expiration. Both contenders reach the
write boundary before either proceeds; exactly one succeeds, one live lease
remains, and reconstructing immutable events matches the persisted projection.
Further regressions cover stale heartbeat versus release, stale expiry versus
new heartbeat, and replay of an earlier heartbeat after terminal release.

This proves ownership and stale-write fencing in the local Mission Store. It
does not by itself prove distributed execution, remote host failover, or the
full three-worker end-to-end contract.
