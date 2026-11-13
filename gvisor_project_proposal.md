# Project: registered-file I/O in gVisor

**Updated November 13, 2026 · approved by the teacher · six people.**

## Research question

How is gVisor evolving for secure AI execution, and what tradeoffs does it make
against shared-kernel containers and VM-based sandboxes? The
[current briefing](research/gvisor_progress_2026-11-13.md) supplies the evidence.

## Implementation

Add a numbered table of open-file references to gVisor's experimental guest
`io_uring`. A slot must remain valid when the application closes or reuses the
original descriptor. Today's pinned source still returns `ENOSYS` for
`io_uring_register`; see the [source audit](research/gvisor_source_audit.md).

Build in three steps:

1. Register/unregister regular files, including holes, limits, and failure cleanup.
2. Read registered slots with `IOSQE_FIXED_FILE` and explicit nonnegative offsets.
3. Add file updates, Linux-compatible partial failures, and lifecycle/race tests.

Use existing VFS references and a short table-lock critical section. Handle the
new ownership during ring destruction and checkpoint/restore. Keep the
experimental flag; full asynchronous execution, fixed buffers, networking, and
offset `-1` are outside the initial scope. Detailed rules live in the
[semantics note](research/gvisor_semantics_audit.md).

## Demo and evaluation

**Register A → close its descriptor → reuse that number for B → read slot zero
→ receive A.** Then update the slot and verify its new contents.

Run the same fixture on Linux, original gVisor, and patched gVisor. Compare return
values, bytes, partial-update state, and reference lifetimes. Add controlled
concurrency and checkpoint tests; measure overhead after correctness works.
This feature alone makes no claim about LLM speed or parallel I/O.

| Pair | Responsibility |
|---|---|
| 1 | Registration, updates, limits, ownership |
| 2 | Fixed-file READV, offsets, demonstrator |
| 3 | Native comparison, failure reduction, race/restore tests |

**Current progress:** the comparison harness is written and cross-builds; local
ABI tests pass. Next: reproduce native success and baseline `ENOSYS`, then patch
the pinned source. [Validation status](research/gvisor_verification.md).
