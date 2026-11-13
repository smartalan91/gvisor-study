# gVisor fixed-file io_uring semantics audit

Checked 2026-10-22. Research only: no implementation, execution, or upstream submission. gVisor source pin: `734b12546c10a5433385313332c57f659a7c6988` (2026-10-21). Linux implementation reference: immutable release tag `v6.12`; compare against the actual reference VM kernel before finalizing assertions. liburing links below are upstream `master` inspected on this date and must be pinned before experiments.

## Decision

**Revise, then continue.** This is a worthwhile systems course project if its promise is **correct fixed-file registration and READV behavior inside gVisor's experimental io_uring implementation**, demonstrated by differential conformance tests, resource lifetime tests, and a small real liburing client. The evidence does not support claiming that this subset enables a particular production application or introduces asynchronous I/O execution. A bounded implementation still has substantial work: ownership, partial failure, table mutation, offsets, save/restore, and races.

The existing `--iouring` option is disabled by default and explicitly test-only. Preserve that status. [Pinned flag definition](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/runsc/config/flags.go)

## What exists and what the project changes

The pinned Sentry handles NOP and READV. READV rejects every SQE flag, nonzero offsets, and nonzero I/O priority; it obtains the process FD and invokes `PRead` at offset zero. Submission processing executes inline and serializes concurrent processing calls. Thus adding a registered-file lookup supplies a missing ABI feature; it does not create worker offload or parallel disk execution. CQ overflow is also a baseline limitation, so small queues must be drained promptly. [Pinned I/O implementation](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs.go)

Setup accepts no setup flags; enter has a narrow supported flag set and a zero-submission early-return path. Start with flags-zero setup, one SQ producer, one CQ consumer, and regular buffered files. Keep SQPOLL, linked/forced-async requests, fixed buffers, and general waiting semantics outside the initial claim. [Pinned syscall implementation](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/syscalls/linux/sys_iouring.go)

Proposed contract:

| Surface | Required behavior | Scope boundary |
|---|---|---|
| `IORING_REGISTER_FILES` | Own references to supplied open file descriptions; permit `-1` holes; roll back failed initial registration | Explicit maximum table size, with its compatibility limitation documented |
| `IORING_UNREGISTER_FILES` | Detach table and release owned references safely | No registered-ring optimization |
| `IORING_REGISTER_FILES_UPDATE` | Replace/remove/skip slots and return Linux-compatible partial progress | This is the registration syscall operation, not the `IORING_OP_FILES_UPDATE` SQE |
| `IORING_OP_READV` + `IOSQE_FIXED_FILE` | Interpret SQE `fd` as table index and retain the selected object through the read | No `IORING_OP_READ_FIXED`, registered buffers, or WRITEV promise |
| READV offsets | Positional offsets first; offset `-1` only with deliberate current-position semantics | Test ordinary immutable regular files first |

Fixed files and fixed buffers are separate facilities. File registration returns zero, unregister returns zero, and successful updates return the number of processed positions. A fixed-file SQE names a table index, not a process FD. Holes are `-1`; update-only `IORING_REGISTER_FILES_SKIP` preserves a slot. [Upstream registration manual](https://github.com/axboe/liburing/blob/master/man/io_uring_register.2)

## The critical partial-update trap

**An update is not a transaction.** Linux v6.12 processes slots in order. It reads the replacement FD, handles SKIP, removes the existing entry, then validates/acquires the replacement. Invalid replacement FDs can therefore empty the failing slot. Earlier changes survive. The return is a positive processed-prefix count if any positions completed, otherwise the negative error. SKIP contributes to that count. A user-memory copy fault occurs before removal for its slot. Overflow, range, reserved fields, and zero-count validation also matter. Ring descriptors cannot themselves be registered. [Exact Linux implementation](https://github.com/torvalds/linux/blob/v6.12/io_uring/rsrc.c)

Concrete proposed oracle: begin with `[A, B, C]`, update from slot zero with `[D, invalid_fd, E]`, and then read every slot. On the reference implementation above, expect return `1`, slot zero reading D, slot one empty, and slot two still C. Replacing slot zero alone with an invalid FD can return `-EBADF` while still emptying slot zero. Test these states, rather than assuming failure preserves the old table. Separately verify that failed *initial registration* leaves no installed table. These examples are derived test cases; confirm them on the chosen Linux VM before encoding expectations.

Do not prevalidate the entire update array and then atomically swap it: that would change observable failure behavior. A resource lock may protect the implementation, but it must preserve externally visible partial progress.

## Offsets, ownership, and return values

- Keep original process FDs stable during update stress. Registration holds open-file-description references, so closing/reusing an original FD after successful registration must not retarget an already registered slot. Updating from an FD concurrently being closed/reused is a separate source-FD lookup race and does not have a deterministic old/new answer. Duplicated registrations must preserve aliasing, including shared current position. [Registration lifetime rules](https://github.com/axboe/liburing/blob/master/man/io_uring_register.2)
- Positive offsets are positional reads. Offset `-1` is encoded as an all-ones unsigned 64-bit value and requests current-position behavior. Concurrent `-1` requests cannot be checked against a predetermined chunk order. Keep the iovec array and data buffers alive through CQ completion in the harness. Short reads and EOF zero are valid, and CQE errors are negative errno values. [READV preparation manual](https://github.com/axboe/liburing/blob/master/man/io_uring_prep_readv.3)
- For `-1`, Linux reads the shared file position and updates it after successful I/O; passing signed `-1` directly to a positional-read method is incorrect. Use the Sentry's appropriate sequential-read path, or explicitly leave this mode unsupported in the first milestone. Preserve positive byte counts where a partial transfer accompanies an error. [Linux position and completion handling](https://github.com/torvalds/linux/blob/v6.12/io_uring/rw.c)
- liburing wrappers generally return negative errno; raw libc `syscall()` returns `-1` and sets `errno`. Normalize these before comparing. Current `io_uring_register_files()` can retry after attempting to raise `RLIMIT_NOFILE` on `EMFILE`; use raw registration syscalls when testing exact resource-limit behavior. [liburing wrappers](https://github.com/axboe/liburing/blob/master/src/register.c)

Implementation implication: acquire a strong reference to the selected Sentry `vfs.FileDescription` while the table is protected, then release the table lock before executing a possibly blocking read. Every failed registration, replacement, removal, unregister, and ring destruction needs a balanced release. Do not store only process-FD integers or host FDs. These are proposed design requirements, not a claim that the patch already satisfies them.

## A valid concurrent test oracle

The following is a proposed experiment design, not a prediction that native Linux and gVisor choose identical schedules:

1. **Deterministic phases:** register A, close its original FD, complete a fixed read, update to B, complete another read, remove, and verify the next fixed read fails. Compare data, return values, and file positions with native Linux.
2. **Replacement race:** one thread submits reads while another repeatedly replaces a slot with immutable, equal-sized A or B. Source FDs stay open. Each completed full read should contain all A or all B. Either result is allowed; the cross-runtime sequence need not match. Use unique buffers and explicit offsets.
3. **Removal/unregister race:** add removals separately. `EBADF` can be legitimate when lookup meets an empty or missing slot; update against no installed table can legitimately return `ENXIO`. Define allowed outcomes from synchronization boundaries rather than accepting every error everywhere.
4. **Harness safety:** serialize SQ preparation/submission, use one CQ drainer, retain request buffers, and avoid concurrent unsynchronized liburing cursor manipulation. Otherwise a failed stress test can be a harness race.
5. **Lifetime proof:** fast regular-file stress alone does not prove an outstanding read survives removal. Add a controlled internal VFS test that pauses after acquiring the request reference, removes the table entry, and resumes the read. This avoids relying on an unimplemented async/blocking workload. Do not wait for a read completion before releasing the event that permits that read to finish.

The public acceptance claim should be “no invalid outcomes in the tested schedules,” not proof of race freedom. State stress seeds, iterations, runtime versions, and whether a race detector was used.

## Can maintained liburing tests demonstrate the subset without probe support?

**Yes, selected cases and a small client can; the entire upstream suite cannot be promised.** `file-register.c` includes basic registration/unregistration, sparse tables, replacements, additions, removals, and partial-failure coverage. Its complete program also exercises WRITEV, later registration operations, and other features outside this proposal. Its fixed-file read helper first performs a fixed-file WRITEV. Use selected, clearly labeled adapted fixtures and initialize test-file contents with ordinary writes. Never report the whole unchanged binary as passing based on those adaptations. [Upstream file-register tests](https://github.com/axboe/liburing/blob/master/test/file-register.c)

Current `io_uring_queue_init(..., 0)` does not call `IORING_REGISTER_PROBE`. It first attempts `IORING_SETUP_NO_SQARRAY`, then falls back to the original flags on `EINVAL`. The separate `io_uring_get_probe*` functions do register a probe. Therefore a direct client using queue init, register/update, prepare READV, submit, and inspect CQEs need not require new probe support. Pin liburing and verify that fallback on the actual baseline. [Queue initialization and probe implementation](https://github.com/axboe/liburing/blob/master/src/setup.c)

No maintained production application was verified to run unchanged using exactly this small subset. The justified utility claim is enabling genuine liburing API workloads and adding a foundation for subsequent compatibility work. Throughput measurements may quantify overhead, but cannot establish asynchronous I/O speedups from this change alone.

## Security, checkpoint, and ARM64 feasibility

gVisor requires independent Sentry implementations rather than direct host syscall passthrough, minimizes its host API surface, and disallows CGo in the Sentry. Implement this using existing VFS and user-memory-copy facilities; forwarding application-controlled io_uring requests to the host would violate the architecture. A course fork does not imply upstream acceptance. [Official security principles](https://gvisor.dev/docs/architecture_guide/security/)

The existing ring participates in checkpoint/restore: its save hook requires submission processing to be paused, and load reconstructs transient mapping/channel state. New registered references must participate in the saved object graph, preserve aliases, and survive after original process FDs close. Proposed acceptance case: an idle ring retaining a file, original FD closed, checkpoint/restore, then a successful fixed read. Also test unregister and ring destruction after restore for leaked references. Adding background workers would introduce additional checkpoint obligations and should remain out of scope. [Pinned ring save/restore hooks](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs_state.go)

Official installation supports ARM64 Linux with kernel 5.6 or later. The default systrap platform is suitable to try inside an ARM Linux VM; KVM is optional and would require nested virtualization inside a VM. This project needs CPU, RAM, and ordinary storage, not a GPU. Native Linux differential tests should run directly inside the VM first so a container seccomp policy does not masquerade as missing kernel support. Record the actual architecture, kernel, distribution, filesystem, runsc build, liburing revision, and flags. Current releases use a multi-file distribution, so follow current packaging instructions instead of assuming a standalone `runsc` binary. [Installation](https://gvisor.dev/docs/user_guide/install/), [platform selection](https://gvisor.dev/docs/user_guide/platforms/)

## Revised acceptance gate

Proceed to implementation only after a flags-zero liburing READV baseline runs on native ARM Linux and the pinned experimental gVisor build. Then require: registration/update state checks; close/reuse lifetime checks; explicit-offset data and EOF checks; serial `-1` checks if included; bounded race tests with allowed-result sets; checkpoint ownership coverage; and documented negative cases for unsupported features. Compare baseline and patched gVisor on the same VM. Count newly passing cases, failures, leaks, and overhead; keep application enablement and performance conclusions proportional to the evidence.
