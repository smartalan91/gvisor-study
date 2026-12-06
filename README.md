# gVisor research and registered-file I/O

**Updated December 6, 2026 · teacher-approved · six-person project.**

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

Runtime checks ran on ARM64 OrbStack Linux (kernel `7.2.12-orbstack`). Patches
live on local branches of our gVisor checkout; no upstream PR is open yet.
Raw evidence is kept locally under `implementation/results/` (not committed).

| Work, as of December 6 | Branch / evidence | Result |
|---|---|---|
| Source audit at `f98c31b5b7d2` | [Design](implementation/DESIGN.md) | Guest registration absent; `io_uring_register` returns `ENOSYS` |
| Registered-file harness | `implementation/` | Native Linux 28 cases pass; stock gVisor passes only its 2 baseline cases and returns `ENOSYS` for registration |
| READV positional offsets (step 2 prerequisite) | `io-uring-readv-offsets` (`280ae18`) | gVisor `io_uring` suite: patched 40/40 on systrap and ptrace; stock 31 pass, 9 expected failures; native 36 pass, 4 skip |
| Registration lifecycle tests | `io-uring-registration-tests` (`af000fb`) | 3 tests pass on native Linux; skip in gVisor until the Sentry registration table exists |
| Restore demand-read wakeup | `perf/restore-demand-reads` (`6a097dc`, `c2ee399`, `2aae162`) | A demand read no longer waits behind an unrelated page load: 102.9 ms → 15.6 µs with a 100 ms unrelated read (n=24, p=0.000). Regression test fails on stock and on a no-wake mutant, passes on the patch |
| End-to-end agent restore | Same branch | No significant change (n=24 per case); the micro-level fix does not show up in whole-agent restore time on this host |
| EROFS Python root | [Benchmark](implementation/README.md#python-agent-sandbox-with-an-erofs-root) | NumPy/pandas import task 5.3% faster than Directfs; full task 2.5% faster (n=24, p=0.000) |
| Port forwarding with `--network=none` | `fix/portforward-network-none` (`31618a3`, pushed to fork) | Prepared; paired baseline/patched runs recorded |
| Sentry registration table, fixed-file READV, updates | — | Not started; the full A/B close-and-reuse demo is not yet possible in gVisor |

Next: implement the Sentry registration table (step 1), then fixed-file READV
and updates, and enable the lifecycle tests in gVisor. Discuss scope on
`#gvisor-dev` before opening upstream PRs. None of this work establishes an LLM
speedup.
