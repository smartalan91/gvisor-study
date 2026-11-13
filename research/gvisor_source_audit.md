# gVisor io_uring source audit

**Checked 2026-10-22.** Fresh GitHub HEAD lookup returned [`734b12546c10a5433385313332c57f659a7c6988`](https://github.com/google/gvisor/commit/734b12546c10a5433385313332c57f659a7c6988), committed **2026-10-21 17:23:31 UTC**. This is unchanged from the previous comparison. Findings below come from that pinned source, not a successful build or runtime experiment. No implementation changes were made.

**Conclusion:** the registered-file feature gap remains real. The proposed course project should be described as **registered-file lifecycle and READV compatibility**, not a parallel asynchronous I/O engine. Its correctness work is substantial, but performance and full application compatibility remain unverified.

## Supported versus missing

| Item | Verified source state |
|---|---|
| `io_uring_setup` / `io_uring_enter` | Implemented behind `Kernel.IOUringEnabled`; setup accepts no setup flags. Enter accepts `IORING_ENTER_GETEVENTS` but has other substantial restrictions. |
| `io_uring_register` | `ENOSYS` in both AMD64 and ARM64 syscall tables. |
| Register / unregister / update registered files | Missing through the syscall interface. The ABI constant `IORING_REGISTER_FILES = 2` already exists; a constant is not an implementation. |
| Fixed-file READV | Missing: READV rejects nonzero SQE flags, including a future fixed-file flag; lookup uses the calling task's ordinary FD table. |
| READV offsets | Only zero accepted; the actual call is `PRead(..., 0, ...)`. |
| SQE operations | Dispatch handles NOP and READV; other opcodes return a CQE error. |
| Registered-file table | No such field in the ring file-description structure. |

Sources: [syscall table](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/syscalls/linux/linux64.go#L378), [setup/enter implementation](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/syscalls/linux/sys_iouring.go#L26), [ABI definitions](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/abi/linux/iouring.go#L73), [ring implementation](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs.go#L449).

`IORING_REGISTER_FILES_UPDATE` is a registration opcode. It must not be confused with the separate SQE operation `IORING_OP_FILES_UPDATE`; neither is supported by the current dispatch paths. Implementing the former would not imply the latter.

## Ownership and synchronization verified in code

`Task.GetFile` delegates to `FDTable.Get`. The latter acquires a file reference with `TryIncRef` and requires the caller to release it. Ordinary FD lookup is therefore already reference-safe; merely closing/reusing an FD during an existing READV does not establish a defect. [Task wrapper](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/kernel/task.go#L882), [FD table contract](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/kernel/fd_table.go#L406)

`IOUringEnter` obtains a reference to the ring FD and defers its release until after processing. READV similarly retains its data-file reference across `PRead`. Ring submission processing is serialized with `running.CompareAndSwap` plus `Task.Block(runC)`; each operation executes inline before its completion is posted. This is serialization among callers of `ProcessSubmissions`, not an existing lock contract for a new registration syscall. [Enter ownership](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/syscalls/linux/sys_iouring.go#L114), [submission protocol](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs.go#L270)

**Design consequences:** each occupied registered slot needs owned references independent of ordinary FD numbers. Registration failure, replacement, unregister, and final ring destruction must release the appropriate ownership exactly once. Lookup must preserve the chosen file through the read even if another task changes that slot. An implementation must define publication/lookup locking; the present `running` field does not supply it automatically. Avoid holding a new table lock across potentially blocking file I/O or complicated final-reference cleanup without reviewing lock ordering.

Final `vfs.FileDescription.DecRef` performs more than memory reclamation: it can generate notifications, remove epoll interests, release locks, and call the implementation's release method. Thus dropping references can enter other subsystems. [Final-reference path](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/vfs/file_description.go#L190)

## Cycles and file-type boundaries

Linux reference checked: [`a804c5742bff224d4cb4d25dd383554d598be32b`](https://github.com/torvalds/linux/commit/a804c5742bff224d4cb4d25dd383554d598be32b), dated 2026-10-21. Its registration and update paths explicitly reject **any io_uring file** with `EBADF`. Rejecting only the ring itself would miss cross-ring references. [Linux registered resources](https://github.com/torvalds/linux/blob/a804c5742bff224d4cb4d25dd383554d598be32b/io_uring/rsrc.c#L616)

gVisor epoll interests explicitly hold **no strong reference** to the monitored file; final file release removes the interest. Therefore “epoll automatically creates a strong-reference cycle” would be an incorrect rationale. Nested epoll has its own cycle checks, which are not a general registered-file cycle collector. [Epoll ownership](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/vfs/epoll.go#L77)

In contrast, Unix-domain `SCM_RIGHTS` messages maintain strong references through `RightsFiles`; cloning adds references and release drops them. A proposed ring-owned socket can participate in a graph involving queued rights and the ring. This audit has **not established that a general collector handles such newly introduced graphs**. Do not assume Go garbage collection performs the explicit VFS cleanup. [Rights ownership](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/socket/control/control.go#L660)

**Recommended prototype contract:** initially support ordinary seekable regular files, with explicit rejection/documentation for unsupported classes; reject ring FDs consistently with Linux. A regular-file-only registration policy is a deliberate compatibility restriction—Linux accepts more file types. Broader socket/epoll registration requires separate lifecycle and behavioral analysis, not simply removing a type check.

## Limits, update behavior, and checkpoints

Linux registration checks both its maximum fixed-file count and `RLIMIT_NOFILE`. It permits `-1` holes and cleans up a failed initial registration. Updates have distinct semantics: the source can return a positive number of completed entries after a later failure. It also removes the old slot before validating/acquiring its replacement, so a failing replacement can leave that slot empty. Do not promise all-or-nothing update transactions or reuse initial-registration rollback indiscriminately. [Linux registration and update implementation](https://github.com/torvalds/linux/blob/a804c5742bff224d4cb4d25dd383554d598be32b/io_uring/rsrc.c#L299)

gVisor `FDTable.NewFDs` enforces its ordinary descriptor limits, but `GetFile` does not allocate a new descriptor. Consequently registered slots cannot inherit limit enforcement merely by calling `GetFile`; explicit count/size/overflow policy is required. This is a table-size bound, not a reason to allocate one visible process FD per slot. [Existing descriptor limit enforcement](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/kernel/fd_table.go#L229)

Current ring buffers are allocated through `MemoryFile` with memory-cgroup attribution. A new Go-heap table would not automatically follow that allocation path; review accounting and bound allocations rather than assuming existing ring-buffer charging covers it. [Ring allocation](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs.go#L127)

The ring already has stateify hooks. `beforeSave` requires no active submission processing, relying on `Kernel.Pause`; `afterLoad` restores the memory-file association, requests remapping, and recreates the wait channel. New table references and synchronization fields need intentional save/restore treatment. Test a checkpoint after the original ordinary FD is closed: the registered reference may be the only owner. No checkpoint compatibility has been demonstrated for the proposed change. [Checkpoint hooks](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs_state.go)

## Revised scope and required controls

Retain registration, unregistration, bounded file updates, and fixed-file READV as the coherent six-person scope, with nonnegative explicit offsets for a random-read workload. **Offset `-1`/all-ones means current-file-position behavior and needs a separate design/test decision**; do not pass it blindly to `PRead`. gVisor has separate `Read` and `PRead` paths, and `PRead` can reject nonseekable descriptions. [VFS read interfaces](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/vfs/file_description.go#L689)

Concurrent submitters are useful for race testing; they do not demonstrate overlapping I/O in the existing engine. Establish baseline controls for completion waiting, CQ overflow, and SQ index selection before attributing failures to registered files. The source does not consume `minComplete` in processing and documents CQ dropping; other suspected edge behaviors require targeted native/baseline experiments before being reported as bugs. Keep these controls separate from promises to repair all io_uring behavior.

First implementation gate remains: build the pinned ARM64 release, explicitly enable io_uring, run its existing native/sandbox tests, and record executed versus skipped tests. The existing syscall harness is available, but this audit did not execute it. [Harness documentation](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/test/syscalls/README.md)

**Confidence:** high that the named feature is absent and the described ownership/serialization paths are present; moderate that the expanded scope is manageable for six people, contingent on build/runtime experiments and carefully bounded file types. No speedup, application enablement, upstream acceptance, or complete Linux equivalence is established.
