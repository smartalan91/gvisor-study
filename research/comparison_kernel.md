# Implementation comparison: projects 2, 5, and 7

Checked **2026-10-22** against primary project documentation, source, and GitHub APIs. This is source research, not a successful build or measured experiment. Hardware assumption: Apple M3 Mac with 16 GB RAM, a Linux VM, and potentially teammates' ordinary Linux-capable PCs; no GPU required. Proposed gaps are scoped contributions, not claims of worldwide novelty.

## Recommendation

**Pick #2, gVisor registered-file support**, among these three. It has the clearest current missing feature, a substantial implementation challenge, and an existing correctness oracle. **#5** is a good compiler alternative if restricted to two transformations with explicit refusal rules. **#7** fits SRE and virtualization well, but generic cross-layer tracing already exists and precise request correlation introduces a harder experimental setup.

| Idea | Existing implementation overlap | Remaining contribution | M3 / 16 GB practicality | Main risk |
|---|---|---|---|---|
| #2 gVisor fixed-file READV | Ring setup, entry processing, NOP/READV, native/sandbox test harness already exist | Correct file registration lifecycle plus fixed-file dispatch | Good architectural fit in ARM64 Linux using systrap; build resources need an early check | Reference lifetime, concurrency, ABI semantics; large Bazel build |
| #5 eBPF compatibility compiler | CO-RE, helper probing, kernel helper inlining, userspace runtimes, cross-kernel CI already exist | Automatic constrained rewrites that actually load and behave correctly on older kernels | Good; sequential Linux VM boots and a compiler plugin | Old verifier rejection or changed semantics after rewriting |
| #7 virtio causal latency | QEMU trace events, trace-cmd guest/host synchronization, cross-layer exporters already exist | Request-specific matching with measured uncertainty and validated fault attribution | Partial on Mac; bare-metal Linux PC strongly preferred for representative host/KVM measurements | Clock alignment, lost events, reused IDs, merges/splits, nested/TCG distortion |

## #2 — Add registered files to gVisor's existing io_uring READV path

**ELI5:** Give the sandbox a safe list of already-open files, then let reads use short list numbers—even after the application's original file number changes.

### What exists and what is still missing

Latest gVisor commit checked: [`734b12546c10a5433385313332c57f659a7c6988`](https://github.com/google/gvisor/commit/734b12546c10a5433385313332c57f659a7c6988), committed **2026-10-21 17:23 UTC**. Both AMD64 and ARM64 syscall tables still map `io_uring_register` to `ENOSYS`. This supersedes the earlier project-planning pin. [Pinned syscall table](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/syscalls/linux/linux64.go#L378)

The current ring implementation handles `NOP` and `READV`. `handleReadv` rejects nonzero SQE flags and nonzero offsets, then obtains the file from the calling task's ordinary FD table. The ring's release function currently frees its ring buffers; adding owned file references creates additional cleanup obligations. [Pinned implementation](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs.go#L457)

The API is established in Linux/liburing: file registration creates a ring-specific table used by subsequent operations; unregistering releases the table. Linux's registered files can reduce repeated reference-management costs, but any speedup in gVisor must be measured independently. [liburing implementation documentation](https://github.com/axboe/liburing/blob/master/man/io_uring_register_files.3)

Public issue/PR searches for `io_uring_register` and registered files found the historical setup PR but no active exact-feature implementation. This is limited search evidence, not proof that no internal work exists. [Historical setup PR #6199](https://github.com/google/gvisor/pull/6199)

### Concrete implementation

Base deliverable:

1. Implement `io_uring_register` dispatch for `IORING_REGISTER_FILES` and `IORING_UNREGISTER_FILES`.
2. Add a ring-owned file table with reference ownership, validated user-memory copy-in, bounded allocation, rollback on partial failure, and release on ring destruction.
3. Support `IOSQE_FIXED_FILE` on the **existing READV path**, interpreting the SQE FD as a registered-table index. Preserve current zero-offset restriction in the base scope.
4. Define locking between registration, unregistration, reads, and ring teardown. Confirm Linux error behavior with differential tests, including bad pointers, bad indices, duplicate registration, holes where allowed, and closed/reused ordinary FDs.
5. Review checkpoint/restore integration because the ring structure participates in gVisor state serialization. Either support and test the new references or explicitly document the prototype limitation; do not silently claim checkpoint compatibility.

The key demo is semantic: register a file, close its ordinary FD, reuse that FD number for a different file, and prove fixed-file READV still reads the registered original. Then unregister and verify subsequent operations fail consistently with native Linux. Add concurrent readers/unregister and failed-registration cleanup cases. This is more than adding one syscall number: the work concerns resource ownership under changing process state.

`REGISTER_FILES_UPDATE`, nonzero-offset reads, and support for additional operations are independent stretch goals. SQPOLL, registered buffers, networking operations, and full asynchronous execution are outside the base claim.

### Existing test and build path

The project already runs the same C++ syscall tests natively and inside `runsc_systrap`, and documents ARM64 CI. Its `iouring_test` target already enables the feature. Use the existing suite rather than creating a new container test framework. Candidate targets are `//test/syscalls:iouring_test_native` and `//test/syscalls:iouring_test_runsc_systrap`; inspect with Bazel query when setting up the pinned checkout. Existing availability checks can skip tests, so record executed case counts and ensure io_uring was actually enabled. [Test suite guide](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/test/syscalls/README.md), [io_uring target](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/test/syscalls/BUILD#L350)

Current build instructions use a development container and `bazel build //:release`. The release contains `runsc` **and sidecar binaries**, so copying only an old-style standalone executable is not the right assumption. The documented alternative is `make copy TARGETS=//:release DESTINATION=./runsc-dev`. [Current contributor guide](https://gvisor.dev/contributing/)

Use an ARM64 Linux VM on M3. gVisor recommends systrap inside VMs; it uses seccomp interception and does not require nested KVM. ARM64 systrap has an actual implementation. [Platform guide](https://gvisor.dev/docs/architecture_guide/platforms/), [ARM64 systrap source](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/platform/systrap/sysmsg/sighandler_arm64.c)

**Feasibility judgment:** architecturally suitable, but 16 GB shared between macOS and the VM makes a large parallel Bazel build a practical risk. Start with bounded build parallelism and one targeted test; no verified minimum RAM or successful M3 build is claimed here. A teammate's Linux PC could perform builds without changing the project's scope.

**Evaluation:** native/baseline/patched conformance matrix; wrong-file-read and resource-leak checks; repeated create/register/read/unregister/close cycles; concurrent operation stress; throughput and CPU cost for ordinary versus registered-file reads at several file counts. Performance is secondary to newly correct behavior. A completed compatibility feature and rigorous lifecycle tests are a strong course outcome even if it is not faster.

## #5 — A narrowly scoped eBPF helper compatibility compiler

**ELI5:** Replace a few instructions an old Linux kernel does not understand with longer recipes it already knows.

### Existing implementations to build on and compare against

- **libbpf CO-RE and probes** already adapt relevant kernel-layout details and detect helper availability. Rebuilding a compatibility detector would overlap existing work. CO-RE does not supply a missing kernel service automatically. [Official overview](https://docs.kernel.org/bpf/libbpf/libbpf_overview.html), [helper probe implementation](https://github.com/libbpf/libbpf/blob/85c0d575a447651bbeb8e2376eacd64c30dce9a6/src/libbpf_probes.c)
- **Linux already inlines `bpf_loop`** during its verification/optimization pipeline. Therefore “inline a helper” alone is not a new mechanism. An offline lowering pass aimed at an older kernel differs because the older kernel cannot first accept the original helper call. Checked Linux commit `a804c5742bff224d4cb4d25dd383554d598be32b`, **2026-10-21**. [Existing loop transformation](https://github.com/torvalds/linux/blob/a804c5742bff224d4cb4d25dd383554d598be32b/kernel/bpf/fixups.c#L2519)
- **bpftime** implements userspace helpers/maps, binary rewriting, and LLVM-based execution for supported hooks. Moving BPF into userspace is already implemented; it also changes execution location and is not an old-kernel in-kernel compatibility solution. Checked commit `177a1dc465ff6e4122e3bda9b280018c9a324b80`, **2026-10-18**. [Implementation](https://github.com/eunomia-bpf/bpftime/tree/177a1dc465ff6e4122e3bda9b280018c9a324b80)
- **bpfcompat** already boots real kernel VMs, checks loading/attachment, runs supplied loader commands, and reports CI evidence. It is a useful evaluation harness, not the proposed rewriting pass. Checked commit `402d7c90b6c0701f39db1d798b4eb3c8647b1f3c`, **2026-10-18**. Its current installation notes say the static validator binary is only published for AMD64; ARM64 needs a source build or command mode. [Implementation and limitations](https://github.com/Kernel-Guard/bpfcompat/tree/402d7c90b6c0701f39db1d798b4eb3c8647b1f3c)

### Contribution that remains

Implement an LLVM IR pass or Clang transformation for **two constrained cases**: constant-small-size `bpf_strncmp` into explicit byte comparisons, and small constant-bound `bpf_loop` with a statically known callback into verifier-friendly control flow. Begin with one program type and stack-resident buffers. `bpf_strncmp` is backed by ordinary string comparison but has specific verifier argument types; pointer legality is part of the problem. [Kernel helper implementation](https://github.com/torvalds/linux/blob/a804c5742bff224d4cb4d25dd383554d598be32b/kernel/bpf/helpers.c#L576)

The novelty candidate is **automated, constrained lowering plus evidence of preserved behavior and old-verifier acceptance**. Manual fallback functions are already possible. The pass should reject cases it cannot handle, emit a transformation explanation, and preserve the needed BTF/CO-RE metadata by operating before final object emission. Probe features instead of deciding only from kernel version. Compare against unchanged source and hand-written fallbacks.

Demo: the original example fails to load on a chosen older kernel because the helper is missing; transformed output loads and produces the same results as the helper version on a newer kernel. Include zero/maximum supported bounds, early callback exit, string termination and high-byte characters, invalid flags where covered, and intentional unsupported cases.

**Evaluation:** actual load/attach success across two or three pinned kernels; differential result tests; verifier instruction/state costs; code size; runtime cost. Small finite inputs can be exhaustively compared. Do not equate a successful load with semantic equivalence.

**Limits:** cannot generally backport new hooks, map types, security permissions, kernel object access, or concurrency semantics. Replacing a helper can increase verifier complexity and stack usage enough to reject the result. A loop helper's efficient verification is not reproduced automatically by generating an ordinary loop. Refuse broad or dynamic cases rather than overclaiming a universal compiler.

**Hardware:** compiler work on macOS or Linux; kernel acceptance tests in ARM64 Linux VMs, sequentially to fit memory. QEMU TCG can test functional behavior where acceleration is unavailable; do not use its runtime as native performance evidence. No GPU or server hardware needed. This has more compiler/verifier uncertainty than #2.

## #7 — Request-specific virtio latency attribution

**ELI5:** Follow one slow disk request through the virtual machine and host, then explain where it waited.

### Exact overlaps already implemented

- **QEMU's tracing infrastructure** already supports enabling `virtio_*` events and processing traces. Current virtio-blk events expose request pointers, read/write sectors, completion events, and multi-request submission. The inspected QEMU pin is `8967b2fe1b2aaae3c29e207d85fab901d580a2dc`, **2026-10-20**. [Tracing guide](https://www.qemu.org/docs/master/devel/tracing.html), [existing block tracepoints](https://github.com/qemu/qemu/blob/8967b2fe1b2aaae3c29e207d85fab901d580a2dc/hw/block/trace-events#L47)
- **trace-cmd/libtracecmd** already record host/guest timing metadata, associate vCPUs with host threads, and merge traces. Clock alignment by itself is not new. Some attachment workflows explicitly depend on KVM events and an x86 TSC-derived clock; do not assume all such workflows transfer unchanged to M3/ARM. [Guest/host mapping APIs](https://www.trace-cmd.org/Documentation/libtracecmd/libtracecmd.html), [attach prerequisites](https://www.trace-cmd.org/Documentation/trace-cmd/trace-cmd-attach.1.html)
- **KubeVirt Metrics Exporter** already combines QMP disk/virtqueue metrics, host eBPF block/NFS latency, and guest metrics for its supported Windows path. Inspected commit `14605a7f89f7fc2f93c5f11fa807d3323e0c793a`, **2026-10-21**, includes BPF collectors and tested Go QMP collectors. A generic cross-layer dashboard substantially overlaps this implementation; source availability is not proof of broad production maturity. [Implementation](https://github.com/openshift-virtualization/kubevirt-metrics-exporter/tree/14605a7f89f7fc2f93c5f11fa807d3323e0c793a)
- Layer-by-layer virtio-blk timing is older still: KVM's published experiment uses a **2010** stack and single-request workload. It is historical prior art, not a current performance baseline. [Original latency walkthrough](https://www.linux-kvm.org/page/Virtio/Block/Latency)

### Contribution that remains

Scope to **one Linux guest, one virtio-blk device, one queue, and a raw disk image**. Start with direct reads and queue depth one, then increase depth. Build on QEMU events and guest/host tracing; add only the missing correlation fields. A possible identifier is queue plus descriptor-chain index plus reuse generation, rather than a raw pointer that differs across address spaces. Establish that mapping experimentally before claiming end-to-end request identity.

For each request, distinguish guest waiting, QEMU service, backend I/O, and completion delivery. Report intervals that cannot be resolved within clock uncertainty as uncertain. Collect host scheduling events for the QEMU/I/O thread and guest scheduling events where available. If backend merging prevents a one-to-one mapping, represent a many-to-one edge or explicitly omit that breakdown.

The demo injects three controlled causes separately: guest CPU contention, delayed/contended QEMU service, and a delayed block backend. The tool identifies the injected cause and shows supporting request events. This controlled intervention is what supports attribution; simply subtracting independently sampled percentile histograms does not establish causality.

**Evaluation:** request matching coverage, false/missing matches under descriptor reuse and lost events, timing uncertainty, correct cause identification, tracing overhead, and degradation as queue depth rises. Compare with ordinary QEMU traces and a dashboard containing per-layer latency histograms.

**Hardware and maturity risk:** A teammate's normal Linux PC with virtualization enabled is the clearest setup for host eBPF plus QEMU/KVM and guest tracing. macOS is not a Linux eBPF host. On M3, an outer Linux VM can host QEMU under TCG for functional development, but it adds another virtualization layer and changes timing. Nested KVM availability depends on the chosen VM stack and must be demonstrated, not assumed. A QEMU/HVF-on-macOS variant can use QEMU traces and guest Linux probes, but cannot claim the full Linux-host tracing path. No specialized storage or GPU is required; avoid KubeVirt deployment as an initial dependency.

## Decision criteria

Choose **#2** for the most concrete implementation contribution and clearest correctness demonstration. The first milestone is building the pinned ARM64 release and running its existing native/sandbox io_uring tests. If that works within the team's resources, the feature scope is credible.

Choose **#5** if the team specifically wants compiler and verifier work, and accepts that its research result may be a carefully bounded capability with documented refusals.

Choose **#7** if a teammate can supply a Linux host and the team prefers measurement and fault diagnosis. Its strongest version requires request identity and controlled attribution, beyond existing tracing dashboards.
