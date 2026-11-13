# Earlier project exploration

**Historical research from October 20–22, 2026; not refreshed.** The selected,
teacher-approved project is now [gVisor registered-file I/O](../gvisor_project_proposal.md).
These alternatives are background, not current recommendations or novelty claims.

| Direction considered | Potential contribution / main constraint |
|---|---|
| Stateful live upgrade | Transfer established application sessions; needs a cooperative state/rollback contract |
| Reducible failure capsule | Minimize request/fault traces using existing replay tools; deterministic reproduction is the hard gate |
| Snapshot-safe resources | Repair identities, leases, and connections after restore; fencing must prevent duplicated ownership |
| eBPF compatibility compiler | Lower one bounded missing feature; CO-RE and probing already solve adjacent problems |
| Virtual-disk durability | Connect acknowledged writes to crash outcomes; existing tooling creates substantial overlap |
| Guest/host latency attribution | Explain a request across virtio boundaries; generic tracing already exists |
| QEMU user-mode ptrace | Fix a narrowly reproduced ABI gap; upstream fit was uncertain |
| CUDA failure reduction | Add CUDA-aware reductions to existing tools; weaker fit to the virtualization course |
| CUDA portability tooling | Probe-backed admission, stream-order checks, or recoverable jobs; CPU tests cannot establish GPU semantics/performance |

The full original notes are preserved in Git commit `3200011`, including source
links and the longer comparisons:

```sh
rtk git show 3200011:research/project_comparison.md
rtk git ls-tree -r --name-only 3200011 research/
```

Other original files: `systems_sre_ideas.md`, `comparison_kernel.md`,
`comparison_runtime.md`, `comparison_testing.md`, and `cuda_portability.md`,
all under `research/` in that commit. Current project evidence is maintained in
the [briefing](gvisor_progress_2026-11-13.md) and technical audits.
