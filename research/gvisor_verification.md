# Verification: gVisor registered-file I/O project

Checked **October 22, 2026**, before implementation. This report supersedes any earlier suggestion that registered files alone would enable parallel asynchronous execution or guarantee a performance improvement.

## Decision

**Proceed as a bounded Linux compatibility and correctness project, subject to an initial build/reproduction milestone.** The missing feature is directly verified in current source. The expanded implementation, testing machinery, and experiments form a credible six-person project. A new asynchronous execution engine, production application enablement, and upstream acceptance have not been established.

The teammate-facing version is [gvisor_project_proposal.md](../gvisor_project_proposal.md). Supporting audits cover [current source](gvisor_source_audit.md), [public overlap](gvisor_overlap_audit.md), and [Linux semantics](gvisor_semantics_audit.md).

## What is verified

Fresh upstream HEAD is [`734b12546c10a5433385313332c57f659a7c6988`](https://github.com/google/gvisor/commit/734b12546c10a5433385313332c57f659a7c6988), committed October 21, 2026, 17:23:31 UTC. It is unchanged from the previous comparison.

| Question | Finding | Implication |
|---|---|---|
| Is registration missing? | Both ARM64 and AMD64 tables return `ENOSYS` for `io_uring_register`. | Register, unregister, and file-table update operations are unavailable to sandboxed applications. |
| Are fixed-file reads already supported? | READV rejects all nonzero SQE flags and looks up an ordinary process FD. | `IOSQE_FIXED_FILE` needs a new table lookup and ownership path. |
| Are random-read offsets supported? | READV rejects nonzero offsets and invokes `PRead` with offset zero. | Explicit nonnegative offsets are a separate, useful extension. |
| Is concurrent asynchronous execution present? | Submission processing serializes callers and executes each read inline. | Concurrent callers can stress lifecycle correctness; registration alone will not supply parallel execution. |
| Is this a default-enabled production interface? | `--iouring` defaults to false and is described as test-only. | Present this as an experimental compatibility extension. |

Sources: [syscall tables](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/syscalls/linux/linux64.go), [submission and read paths](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs.go), [runtime flag](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/runsc/config/flags.go#L156).

## Existing work and overlap

Fourteen successful public GitHub issue/PR query variants covered all states, including `io_uring_register`, `IORING_REGISTER_FILES`, `FILES_UPDATE`, `IOSQE_FIXED_FILE`, and the spellings `io_uring`, `iouring`, and `io-uring`. Selected commit history, primary PR discussions, official project guidance, and supplementary web searches were also inspected. **No directly matching public guest registered-files implementation was found.** The [overlap audit](gvisor_overlap_audit.md) records query counts and limitations.

Relevant work already exists:

- [PR #13244](https://github.com/google/gvisor/pull/13244), open: ring allocation/error cleanup. The author requested another review on September 23, 2026. Its VFS ownership discussion is useful prior work and its changes may touch our implementation area.
- [PR #13522](https://github.com/google/gvisor/pull/13522), open: return-value correction when submitting zero requests. The October 18 update was a stale bot reminder, not evidence of recent human development. Completion-waiting tests must account for this existing defect.
- [PR #14137](https://github.com/google/gvisor/pull/14137), merged: uses registered files in a **host-side**, disabled ring to defer resource destruction. It does not implement the guest syscall in the Sentry.
- The [official GSoC 2021 proposal](https://gvisor.dev/community/gsoc_2021/#implement-io_uring) explicitly identifies fixed files through registration as later work. The general idea is established; the contribution would be a tested implementation of a still-missing subset.

No inspected maintainer statement rejected guest registered files. However, historical interest does not establish current reviewer availability. gVisor also imports changes through Copybara, so a closed/unmerged PR alone cannot establish that its work was rejected or never landed. Public searches cannot exclude private branches, internal work, or unindexed forks; anonymous API limits eventually prevented additional queries. No maintainer was contacted.

## Scope corrections and implementation risks

1. **Own file references, not numeric descriptors.** Existing FD lookups already acquire references safely. The project adds persistent ring-owned references that survive closing/reusing the original descriptor; it does not fix an established wrong-file bug in current ordinary READV. Synchronize table publication, replacement, lookup, and teardown. [Existing ownership paths](gvisor_source_audit.md#ownership-and-synchronization-verified-in-code)
2. **Registration and updates have different failure rules.** Failed initial registration unwinds its resources. Linux file-table updates can keep earlier changes and can clear a failing replacement slot; an error does not necessarily leave the old table intact. Match the selected Linux reference and test post-failure state. [Linux registered-resource implementation](https://github.com/torvalds/linux/blob/a804c5742bff224d4cb4d25dd383554d598be32b/io_uring/rsrc.c)
3. **Concurrency needs an explicit oracle.** Controlled before/after cases should compare exact results. A read racing a valid slot replacement may use either permitted file, so compare allowed outcomes and ownership invariants rather than requiring identical execution order between Linux and gVisor. Userspace submission queues also need correct synchronization. [Semantics audit](gvisor_semantics_audit.md)
4. **Bound file types and resources.** Start with regular-file workloads, explicitly document unsupported types, reject io_uring descriptors, and enforce table-size/allocation limits. Linux supports more than this subset; a regular-file-only prototype is deliberately incomplete. Unix socket ownership graphs require additional analysis. [Source audit](gvisor_source_audit.md#cycles-and-file-type-boundaries)
5. **Separate unrelated baseline limitations.** Zero-submission waiting, queue overflow, and submission index handling need controls before attributing a failure to registration. Do not silently expand the project into repairing every io_uring behavior. Offset `-1` means current-file-position behavior and is outside the initial explicit-nonnegative-offset contract. [Current setup/enter](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/syscalls/linux/sys_iouring.go)
6. **Make a checkpoint decision.** New persistent references and synchronization state interact with existing save/restore hooks. Support and test them, or explicitly restrict the prototype; ordinary syscall test passes do not prove checkpoint compatibility. [Existing hooks](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs_state.go)

## Practical value and limits

This is worthwhile for learning and demonstrating API emulation, reference lifetimes, synchronization, partial failures, and differential testing. The observable improvement is a supported file-registration/read workload where the original implementation returns an unsupported-operation error.

An unchanged production application requiring only this subset has **not** been verified. The [official compatibility guide](https://gvisor.dev/docs/user_guide/compatibility/) explains that many libraries fall back to other I/O APIs. Therefore missing registration does not establish that a particular real application is broken. Performance savings remain a measurement question.

The [existing syscall harness](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/test/syscalls/README.md) runs cases natively and in gVisor, including ARM64 CI. The [platform guidance](https://gvisor.dev/docs/user_guide/platforms/) supports systrap inside a Linux VM without requiring nested KVM. The [current build instructions](https://gvisor.dev/contributing/) use `//:release`, including the required sidecar binaries.

Read-only local inspection found a running OrbStack Docker engine on Linux/aarch64 with about 8 GiB available to the VM. No runsc runtime is configured there, and host Bazel/Bazelisk were not on PATH. These observations establish an available Linux environment, **not** a successful gVisor build or execution. The machine's build capacity and sandbox configuration remain untested.

## First milestone before major implementation

1. Build the pinned release in Linux and record build memory/time and runtime configuration.
2. Run existing NOP/ordinary READV cases natively and in gVisor with `--iouring` explicitly enabled; record executed and skipped cases separately.
3. Reproduce one minimal regular-file registration case: success on native Linux, `ENOSYS` in unmodified gVisor. Check that an outer container's seccomp policy is not the cause of a native failure.
4. Agree on supported file types, offsets, update semantics, concurrency outcomes, and checkpoint boundaries before dividing the runtime work.

No gVisor implementation, baseline build, syscall experiment, benchmark, form submission, or upstream message was performed during this review. The evidence supports a real, bounded implementation opportunity; execution feasibility still needs that first milestone.
