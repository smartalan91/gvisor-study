# Project proposal: Registered-file I/O in gVisor

**For:** six-person systems final project

**Status:** approved by the teacher (reported November 13, 2026). The report now covers gVisor's current direction, AI/LLM applications, and competitors; see the [progress briefing](research/gvisor_progress_2026-11-13.md). The [registered-file comparison harness](implementation/README.md) is written and cross-compiles for Linux ARM64/AMD64. Native/runsc validation and the Sentry runtime patch have not started. Source and public-work audits below are dated October 22 and need a fresh pinned checkout before patching.

## The idea, in plain English

gVisor is a container runtime that implements a Linux-like kernel in a separate process to isolate applications.

Linux's `io_uring` lets an application prepare a list of open files and later read them by their position in that list. Think of giving a librarian a numbered reading list, then asking for “book 3, page 20.” The list must keep pointing to the right books even when the application closes its original file handles or changes an entry.

**We would add this missing file-list feature to gVisor, then check its behavior against Linux.** The hard part is ownership, updates, errors, and races between operations.

## Is the problem real? Is someone already doing it?

- **Confirmed missing:** at upstream revision [`734b12546c10`](https://github.com/google/gvisor/commit/734b12546c10a5433385313332c57f659a7c6988), `io_uring_register` returns `ENOSYS` (“not implemented”). Existing reads also reject the fixed-file flag and nonzero offsets. See the [syscall table](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/syscalls/linux/linux64.go) and [read implementation](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs.go#L482).
- **An established unfinished direction:** gVisor's [2021 project ideas](https://gvisor.dev/community/gsoc_2021/#implement-io_uring) explicitly proposed fixed-file support as later work. Our contribution would be implementation and validation of a missing feature.
- **No exact public implementation or open PR found** in the searches reviewed. Nearby open PRs propose fixes for [allocation cleanup (#13244)](https://github.com/google/gvisor/pull/13244) and [a zero-submission return value (#13522)](https://github.com/google/gvisor/pull/13522). Neither has been merged or implements file registration. Private work and unindexed forks remain unknown.

## What we would build

1. **File-list lifecycle:** register, unregister, and update entries; retain the correct file references; handle invalid inputs and cleanup.
2. **Reads through the list:** `IOSQE_FIXED_FILE` with the existing `READV` operation, plus reads at explicit nonnegative offsets.
3. **Compatibility testing:** run the same operation sequences on Linux, original gVisor, and our modified gVisor; generate cases and shrink failures into small reproducers.
4. **A verifiable workload:** read known file contents while other threads update entries and close/reuse ordinary file handles. Measure correctness, resource cleanup, CPU use, throughput, and latency.

The initial supported workload uses regular files. Networking, registered memory buffers, polling threads, and a general asynchronous execution engine are outside the base scope. The proposal does not claim complete `io_uring` compatibility.

## Work split for six people

| Pair | Main responsibility | Concrete output |
|---|---|---|
| 1 | File-table lifecycle, ownership, updates, limits | Runtime code and lifecycle/error tests |
| 2 | Fixed-file read path, offsets, workload | Runtime code and measurable reading workload |
| 3 | Linux comparison, generated cases, concurrency stress | Test tooling, reduced failures, experimental results |

Each pair owns code and experiments. The pairs must agree on interfaces early because the runtime changes share one subsystem.

## Demo

Run one file-reading workload in three environments. Linux succeeds; original gVisor, with experimental I/O enabled, rejects registration; our version should succeed and verify every returned byte. Then repeatedly replace registered entries and reuse ordinary file handles, showing that reads still use the correct registered files.

Use a live progress display with operation counts and correctness checks. The demonstration depends on implementing the feature; no successful patched run exists yet.

## Benefits and tradeoffs

**Why choose it:** a verified gap in real systems software, substantial work on file ownership and concurrency, a clear Linux comparison, and no GPU requirement. gVisor already provides a [native-versus-sandbox testing framework](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/test/syscalls/README.md).

**What to accept:**

- Guest `io_uring` is [experimental and disabled by default](https://gvisor.dev/docs/user_guide/compatibility/). Its current read processing is serialized; file registration alone does not promise parallel I/O or a speedup.
- Compatibility details are subtle. For example, a failed file-table update can leave some changes applied. Racing operations can have multiple valid Linux outcomes.
- We have not demonstrated that this subset enables a particular production application, or that our machines can comfortably build and test gVisor. ARM64 Linux is supported, but the local build still needs validation.
- The presentation centers on correctness and systems internals. Upstream acceptance is uncertain, and checkpoint/restore needs an explicit scope decision.

## Recommendation and first milestone

**Worth choosing if the team wants a substantial systems implementation with careful experiments.** The expanded scope is credible for six people; registration alone may leave too little independent work for the team.

Before major feature work, build unmodified gVisor in Linux, run its existing I/O tests, and reproduce one file-registration case that succeeds on Linux and fails in gVisor. Record actual executed tests rather than counting skipped tests as passes. That milestone will validate the development setup and the before/after comparison.

For the detailed evidence and scope corrections, see [the verification report](research/gvisor_verification.md).
