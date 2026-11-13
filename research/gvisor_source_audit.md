# Source audit: guest io_uring

**Checked November 13, 2026.** Source pin:
[`f98c31b5b7d2`](https://github.com/google/gvisor/commit/f98c31b5b7d292061d990c97e5ef9d1601d72d8d),
committed 07:27:30 UTC. Relevant files were fetched directly at this revision;
this is source evidence, not a full checkout, build, or runtime result.

| Surface | Verified state |
|---|---|
| `io_uring_register` | `ENOSYS` on AMD64 and ARM64 |
| Setup/enter | Gated by `IOUringEnabled`; setup accepts flags zero only |
| SQE operations | NOP and READV |
| Fixed-file READV | Missing: all nonzero SQE flags rejected; ordinary FD lookup |
| Offsets | Only zero accepted; `PRead(..., 0, ...)` |
| Registration table | Absent |
| Execution | Submission processing serializes callers; reads run inline |
| `--iouring` | Off by default; marked test-only/experimental |

Evidence: [both syscall tables](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/pkg/sentry/syscalls/linux/linux64.go#L378),
[setup/enter](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/pkg/sentry/syscalls/linux/sys_iouring.go),
[ring/read implementation](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/pkg/sentry/fsimpl/iouringfs/iouringfs.go#L483),
[flag](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/runsc/config/flags.go#L169).

## Implementation consequences

- [FD lookup](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/pkg/sentry/kernel/fd_table.go#L403) already acquires a
  reference. Ordinary READV has no demonstrated wrong-file bug; registration
  adds longer-lived ownership independent of process FD numbers.
- Give each occupied slot an owned VFS reference. Under a table lock, acquire
  the read's reference; release that lock before I/O or final-reference cleanup.
  Existing submission serialization does not synchronize registration syscalls.
- Bound table allocation and enforce resource limits explicitly. `GetFile`
  does not allocate an ordinary FD and therefore supplies no new-FD limit check.
- Start with regular files. Reject all ring FDs; broader socket registration
  needs reference-cycle analysis. Go GC is not a substitute for VFS `DecRef`.
- Existing [save/restore hooks](https://github.com/google/gvisor/blob/f98c31b5b7d292061d990c97e5ef9d1601d72d8d/pkg/sentry/fsimpl/iouringfs/iouringfs_state.go)
  require persistent references and transient synchronization state to be handled
  intentionally. Test restore after the original FD is closed.

`io_uring_enter(toSubmit=0)` still returns an invalid success value at this pin.
CQ overflow and incomplete wait semantics are separate baseline constraints.
Keep them controlled in the fixture; see [semantics](gvisor_semantics_audit.md).
