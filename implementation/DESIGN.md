# Registered-file design and evidence

**Checked November 13, 2026.** gVisor source pin:
[`f98c31b5b7d2`](https://github.com/google/gvisor/commit/f98c31b5b7d292061d990c97e5ef9d1601d72d8d).
Relevant files were fetched at this revision; a full checkout/build is pending.
Linux **v6.12** supplies the reference semantics, still to be checked on the
actual test kernel. [Project status](../README.md#current-status).

## Existing implementation

| Surface | Verified state |
|---|---|
| `io_uring_register` | `ENOSYS` on AMD64 and ARM64; no registered-file table |
| Setup and operations | Flags-zero setup; NOP and READV only |
| READV | Ordinary FD lookup; rejects nonzero SQE flags and offsets |
| Execution | Submissions serialize; reads execute inline |
| `--iouring` | Off by default; test-only/experimental |

Sources: [syscall tables](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/pkg/sentry/syscalls/linux/linux64.go#L378),
[setup/enter](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/pkg/sentry/syscalls/linux/sys_iouring.go),
[ring and READV](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/pkg/sentry/fsimpl/iouringfs/iouringfs.go#L483),
[flag](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/runsc/config/flags.go#L169).

## Ownership and lifecycle

A ring owns references to open files, not reusable process FD numbers.
[FD lookup](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/pkg/sentry/kernel/fd_table.go#L403)
already acquires a reference; ordinary READV has no demonstrated wrong-file bug.
Registration adds ownership that outlives the original descriptor.

| Operation | Required behavior |
|---|---|
| Register | Build a bounded table, acquire references, allow `-1` holes; unwind failures |
| Fixed READV | Treat `fd` as a slot; acquire a temporary reference under the table lock, unlock, read, release |
| Update | Replace/remove/skip slots in order; preserve Linux partial progress |
| Unregister/destruction | Detach the table and release every owned reference exactly once |

Keep the lock out of blocking I/O and final-reference cleanup. Existing submission
serialization does not synchronize registration syscalls. Preserve repeated-entry
aliasing; Go GC does not replace VFS `DecRef`. Enforce table and `RLIMIT_NOFILE`
limits explicitly: looking up a file does not allocate a new process FD.

Start with regular files and reject every io_uring FD. Broader socket support
needs reference-cycle analysis. For [checkpoint/restore](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/pkg/sentry/fsimpl/iouringfs/iouringfs_state.go),
save owned references and aliases, reconstruct transient synchronization, and
test restore after the original FD has closed.

## Partial updates

`IORING_REGISTER_FILES_UPDATE` is a registration operation, distinct from the
`IORING_OP_FILES_UPDATE` SQE. Updates are not transactions: Linux copies the FD,
handles SKIP, removes the old slot, then validates the replacement.
[Linux v6.12 source](https://github.com/torvalds/linux/blob/v6.12/io_uring/rsrc.c#L331).

| Starting table | Update at slot 0 | Expected return / resulting table |
|---|---|---|
| `[A, B, C]` | `[D, bad_fd, E]` | `1`; `[D, empty, C]` |
| `[A, B, C]` | `[bad_fd]` | `EBADF`; `[empty, B, C]` |

SKIP (`-2`) preserves a slot and counts as processed; `-1` removes it. A user-copy
fault happens before removal for that slot. Check counts, ranges, arithmetic
overflow, and reserved fields. Initial registration instead requires rollback.

## Read and validation rules

- Support nonnegative positional offsets, short reads, EOF zero, and negative
  errno CQEs. Offset `-1` needs a separate shared-position design.
- For replacement races, accept whole-file A or B; keep update-source FDs stable.
  Specify allowed errors separately for removal/unregister races.
- Add a controlled VFS test: pause after the read acquires a reference, remove
  its slot, resume, and verify the selected file survives. Also test cleanup,
  aliasing, race stress, restore, and resource limits.
- Use flags-zero setup, one SQ producer/CQ consumer, live request buffers, and
  prompt completion draining. Control baseline SQ-index/CQ-overflow limitations.
  Zero-submission `enter` still has an invalid success value at this pin.

The [raw-syscall harness](README.md) covers deterministic cases without liburing
dependencies. Its runtime expectations remain unverified. A later liburing
client should pin its version; adapted cases do not imply whole-suite coverage.
Registration is separate from fixed memory buffers and adds no parallel I/O.

## Related upstream work

| PR | Status on November 13 | Relationship |
|---|---|---|
| [#13244](https://github.com/google/gvisor/pull/13244) | Open | Allocation/error cleanup |
| [#13522](https://github.com/google/gvisor/pull/13522) | Closed, not merged | Zero-submission return fix; defect remains at our pin |
| [#14137](https://github.com/google/gvisor/pull/14137), [#15818](https://github.com/google/gvisor/pull/15818) | Merged | Host pinring teardown and measurement |
| [#17029](https://github.com/google/gvisor/pull/17029), [#17559](https://github.com/google/gvisor/pull/17559) | Open | Host FD parking; descriptions do not implement guest registration |

All-state public searches in `google/gvisor` returned 3 matches for
`io_uring_register`, 0 for `IOSQE_FIXED_FILE`, 3 unrelated devtmpfs matches for
`"registered files"`, and 0 for `FILES_UPDATE`; results were complete and fit one
page. [Repeat search](https://github.com/google/gvisor/issues?q=io_uring_register).
No matching public guest implementation was found; source establishes the gap,
while searches cannot exclude private work or unindexed branches.

Fixed files already appeared in the [GSoC 2021 plan](https://gvisor.dev/community/gsoc_2021/#implement-io_uring).
Our contribution is implementation and validation. Our PR has not been opened;
maintainer acceptance has not been established.

## Contributing upstream

Guidelines checked November 13 against current upstream:

- Complete the [Google CLA](https://cla.developers.google.com/) before contributing.
- Follow the [Code of Conduct](https://github.com/google/gvisor/blob/master/CODE_OF_CONDUCT.md):
  respectful discussion, constructive review, and protection of others' privacy.
- The [contribution guide](https://gvisor.dev/contributing/) allows AI assistance;
  contributors must review, validate, own, and explain their changes. Follow the
  style guide; core/runtime code prohibits cgo, and unsafe imports require
  filenames ending in `_unsafe.go`.
- Run `rtk proxy bazel test ...` before review. Amend review fixes into the same
  commit; multiple commits must be separate logical units, since the merge bot
  does not squash them.

**Recommended start:** join `#gvisor-dev` through the
[CNCF Slack invitation](https://slack.cncf.io/), discuss the registered-file scope
and overlapping work, then prepare one small compatibility change. READV
positional offsets are a candidate to discuss before the larger registration
table and lifetime work.

Use a Linux VM for runtime validation on this Mac. Adapt a harness case into
[`test/syscalls/linux/io_uring.cc`](https://github.com/google/gvisor/blob/master/test/syscalls/linux/io_uring.cc)
with existing GoogleTest/RAII utilities. The
[syscall-test guide](https://github.com/google/gvisor/blob/master/test/syscalls/README.md)
recommends passing the test on native Linux first, then testing gVisor. Keep the
standalone Go harness as our comparison tool; submit the fix with its upstream
regression test.
