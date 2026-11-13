# Registered-file design and Linux semantics

**Updated November 13, 2026.** gVisor findings use the [current source pin](gvisor_source_audit.md).
Linux **v6.12** is the source reference; verify expectations on the actual test
kernel before treating them as measured behavior.

## One ownership rule

A ring owns references to open files, not reusable process FD numbers.

| Operation | Required behavior |
|---|---|
| Register | Build a bounded table, acquire references, permit `-1` holes; unwind a failed initial registration |
| Fixed-file READV | Interpret `fd` as a slot; acquire a temporary reference under the table lock, unlock, read, release |
| Update | Replace/remove/skip slots in order and preserve Linux partial progress |
| Unregister/destruction | Detach ownership and release every retained reference exactly once |

Keep the lock out of blocking I/O and final-reference cleanup. Repeated entries
must preserve open-file-description aliasing. `IORING_REGISTER_FILES_UPDATE` is
a registration operation; it is distinct from the `IORING_OP_FILES_UPDATE` SQE.

## Partial updates are not transactions

Linux copies a replacement FD, handles SKIP, removes the old entry, then
validates the replacement. A bad replacement can therefore empty its slot.
[Linux v6.12 implementation](https://github.com/torvalds/linux/blob/v6.12/io_uring/rsrc.c#L331).

| Starting table | Update | Expected return / resulting table |
|---|---|---|
| `[A, B, C]` | `[D, bad_fd, E]` at 0 | `1`; `[D, empty, C]` |
| `[A, B, C]` | `[bad_fd]` at 0 | `EBADF`; `[empty, B, C]` |

SKIP (`-2`) preserves a slot and counts as processed; `-1` removes it. A user-copy
fault occurs before removal for that slot. Check count, range, overflow, reserved
fields, and `RLIMIT_NOFILE`. Reject any io_uring FD, not just the current ring.
The regular-file-only prototype deliberately supports fewer types than Linux.

## Read and concurrency rules

- Begin with nonnegative positional offsets. Offset `-1` means shared current
  position and needs a separate sequential-read design.
- Preserve short reads, EOF zero, and CQE negative errno results. File registration
  is separate from fixed memory buffers and does not introduce parallel I/O.
- For replacement races, allow whole-file A **or** B; keep update-source FDs
  stable. Define permitted errors separately for removal/unregister races.
- Add a controlled VFS test: pause after acquiring the read reference, remove the
  slot, resume, and verify the selected file survives. Stress alone cannot prove it.

## Validation boundaries

Use flags-zero setup, one SQ producer/CQ consumer, live request buffers, and prompt
completion draining. Avoid attributing baseline zero-submission waiting, CQ
overflow, or SQ-index defects to registration.

The [raw-syscall harness](../implementation/README.md) covers deterministic cases.
It avoids liburing version/probe dependencies. A later liburing client should pin
its version; passing adapted cases does not mean the entire liburing suite passes.

For checkpoint/restore, save the ring-owned references, preserve aliases, and
rebuild transient locks/state. Verify a read after restore with the original FD
already closed, then unregister and destroy the ring. General socket-reference
cycles and additional file types need separate analysis.

Acceptance: native/baseline/patched comparisons, failed-registration cleanup,
partial updates, close/reuse, offsets/EOF, controlled lifetime tests, race stress,
and restore coverage. [Executed checks](gvisor_verification.md) are recorded separately.
