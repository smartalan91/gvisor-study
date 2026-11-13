# gVisor research and registered-file I/O

**Updated November 13, 2026 · teacher-approved · six-person project.**

Study gVisor's direction, AI/LLM applications, and competitors, then implement
registered-file support in its experimental guest `io_uring` interface.

| Document | Purpose |
|---|---|
| [Research briefing](research/gvisor.md) | Architecture, recent progress, AI uses, competitors |
| [Implementation guide](implementation/README.md) | Build and run the comparison harness |
| [Design and evidence](implementation/DESIGN.md) | Source pin, ownership rules, Linux semantics, related PRs |

## Implementation plan

The invariant: **a registered slot keeps referring to the same open file even
after its original descriptor is closed or reused.**

1. Register/unregister a bounded table of owned file references; handle holes,
   resource limits, and failed-registration cleanup.
2. Add `IOSQE_FIXED_FILE` READV with explicit nonnegative offsets.
3. Add file updates, Linux-compatible partial failures, and lifecycle tests.

Use existing VFS references and a short table-lock critical section. Release the
lock before I/O or final-reference cleanup; preserve ownership through ring
destruction and checkpoint/restore. Start with regular files and retain the
experimental flag. Fixed buffers, networking, offset `-1`, and a fully
asynchronous engine are outside the initial scope.

**Demo:** register A → close its descriptor → reuse that number for B → read
slot zero → receive A. Update the slot and verify the new contents.

Compare Linux, original gVisor, and patched gVisor on return values, bytes,
partial-update state, and reference lifetimes. Add controlled races and restore
tests before measuring overhead. This feature alone establishes no LLM speedup.

| Pair | Responsibility |
|---|---|
| 1 | Registration, updates, limits, ownership |
| 2 | Fixed-file READV, offsets, demo |
| 3 | Native comparison, failure reduction, race/restore tests |

## Current status

| Check, as of November 13 | Result |
|---|---|
| Source audit at `f98c31b5b7d2` | Guest registration absent; relevant files fetched, full checkout pending |
| Local ABI/bounds tests | Passed on Darwin ARM64, Go 1.27.2 |
| Linux ARM64/AMD64 static builds and `go vet` | Passed |
| Native/baseline runtime comparison | Pending |
| Sentry patch, race/restore/performance tests, upstream PR | Pending |

Next: prepare a Linux runtime, pin the full source tree, record kernel/runtime
versions and limits, then demonstrate native registration success versus
baseline `ENOSYS` with `--iouring`. Count skips separately; cross-compilation
does not establish runtime correctness.
