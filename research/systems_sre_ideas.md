# Systems/SRE project ideas for consumer hardware

Research date: 2026-10-22. These are proposed contributions, not claims of globally novel research or measured results. Sources are official documentation, upstream repositories, and first-party papers. Rolling `main`/`master` documentation describes the inspected interfaces; an implementation must pin versions. The scope assumes ordinary laptops/desktops, with no dedicated GPU, SmartNIC, CXL hardware, or compute cluster. Suggested RAM quantities are planning estimates.

The strongest three are **a snapshot-safe resource broker**, **a reducible VM failure capsule**, and **causal latency attribution across the guest/host boundary**. Each produces a reusable systems component with an observable new capability.

## 1. Snapshot-safe resource broker

**ELI5:** Copying a running server also copies its name tags, spare tickets, and open conversations. Build the part that gives each copy a fresh identity before it can talk to the world.

**Evidence and existing work:** Firecracker explicitly documents that VMGenID reseeds the guest kernel random generator, while cached userspace random values, unique identifiers, and tokens can remain duplicated across clones. It also already exposes userspace restore notifications through VMClock's generation counter on supported kernels. Therefore, inventing a notification mechanism alone is not a contribution. [Firecracker snapshot support](https://github.com/firecracker-microvm/firecracker/blob/main/docs/snapshotting/snapshot-support.md?plain=1). QEMU also implements a VM generation ID device. [QEMU VMGenID](https://www.qemu.org/docs/master/specs/vmgenid.html).

**Build:** A small host controller plus guest runtime library with a restore epoch and a barrier. Before resuming a clone, the controller gates its external network. The library detects the new epoch, runs registered repair hooks, acknowledges completion, and only then admits new requests. Support exactly three resources initially: a cached request-ID generator, a database connection pool, and worker leases protected by a fencing token checked by an external test broker. A stale owner must be rejected by the broker; changing an ID locally is insufficient. If repair fails, leave the service gated. Reestablish the guest/host control connection after restore rather than assuming its old socket survives.

**Specific contribution:** Dependency-aware repair and admission ordering across multiple resources, including failure recovery of the repair process. Existing generation notifications are the input to this protocol. Use a cooperative library/API with explicit supported resource adapters; arbitrary cached secrets and arbitrary applications cannot be transparently repaired.

**Small convincing demo:** Warm a queue worker, snapshot it, start several clones, and show duplicate IDs or stale lease ownership with the baseline. With the broker, admitted requests have fresh identities and stale owners cannot commit work. Deliberately fail one repair hook and demonstrate that the clone remains unavailable rather than half-repaired.

**Measure:** Duplicate IDs, stale commits accepted by the external broker, repair time, time to first successful request, steady-state overhead, and availability when a repair dependency fails. Baselines: VMGenID/kernel reseeding alone; an ad hoc single hook; full application restart.

**Hardware boundary:** One laptop running two or three small QEMU Linux guests, or small guests sequentially. QEMU TCG permits a CPU-only Mac prototype. Firecracker itself requires Linux/KVM, so it is an optional backend, not a prerequisite. An external broker can run on the same physical machine outside the snapshotted guest. No cross-ISA memory-image migration claim.

## 2. Reducible whole-VM failure capsule

**ELI5:** Save a bug as a tiny playable movie, then automatically cut out everything that did not help cause it.

**Evidence and existing work:** QEMU already records nondeterministic device inputs, supports replay-associated snapshots, and enables reverse debugging. Its instruction-counting mechanism belongs to TCG and is incompatible with multithreaded TCG; instruction counts are not a hardware performance model. [QEMU replay](https://www.qemu.org/docs/master/system/replay.html), [TCG instruction counting](https://www.qemu.org/docs/master/devel/tcg-icount.html). `rr` already records process trees, and Antithesis already combines deterministic execution with testing; deterministic debugging itself is established. [rr upstream](https://github.com/rr-debugger/rr), [Antithesis testing model](https://antithesis.com/docs/resources/deterministic_simulation_testing/).

**Build:** A workload/fault language, an experiment runner, a failure predicate, and a dependency-aware reducer. Package a fixed QEMU build/configuration, base-image digest, disk overlay, test seed, relevant inputs, and replay data. First make a bounded service failure reproducible under single-vCPU TCG. Then reduce client requests and fault actions, retaining dependencies such as “this read needs that earlier write.” Every changed candidate is a **new recording**, since editing an existing low-level replay log would invalidate its schedule. Retain a fully replayable artifact for the smallest failure found.

**Specific contribution:** A causal reduction algorithm spanning requests and infrastructure faults, plus a reproducible artifact. The contribution is more than wrapping `rr=record`: it must preserve a semantic failure while deleting actions and explain the remaining necessary sequence.

**Small convincing demo:** A deliberately flawed retrying service duplicates an acknowledged operation only when a response is delayed and a client retries. Reduce a long run to the few requests and one fault needed to demonstrate the duplicate, then replay that capsule repeatedly.

**Measure:** Reproduction success over repeated runs; requests/faults remaining; reducer trials; time to a useful reproducer; artifact size; recording overhead. Baselines: repeated random fault testing and ordinary delta debugging without dependency information.

**Hardware boundary:** One laptop; tiny Linux guest and small service. Prefer a single VM containing service processes, with external inputs controlled by the harness. Several independently recorded VMs do not automatically become a deterministic distributed experiment. An existing production KVM/HVF execution cannot simply be converted into exact TCG replay. An accelerated run may supply a candidate workload, whose failure must be independently reproduced under TCG.

## 3. Causal latency attribution through the virtual device boundary

**ELI5:** When an app waits, show whether the delay happened inside its VM, while the real CPU was busy elsewhere, or while a virtual disk request waited on the host.

**Evidence and existing work:** QEMU already offers trace events, including KVM and virtio families, and explicitly recommends correlator fields. Linux `perf kvm` already profiles guests and summarizes VM exits, MMIO, and I/O events. Those are necessary baselines, not a proposed invention. [QEMU tracing](https://www.qemu.org/docs/master/devel/tracing.html), [Linux perf-kvm documentation](https://github.com/torvalds/linux/blob/master/tools/perf/Documentation/perf-kvm.txt).

**Build:** Start with a direct-I/O workload and one virtio-blk queue. Add a small tracing extension that carries a correlation key across guest submission, virtqueue publication, QEMU consumption, host I/O completion, and guest completion. A queue index/descriptor alone can be reused, so pair it with a queue generation and submission sequence. Collect guest scheduling/block events with eBPF and QEMU events on the host. Build a wait graph and an attribution algorithm with an “unknown” outcome when evidence is missing. Use clock calibration and report uncertainty instead of assuming identical guest and host timestamps. A separate test can add buffered writes after the simpler path works.

**Specific contribution:** The request identity bridge and attribution algorithm. A chart that juxtaposes host and guest metrics would be insufficient. The first version should distinguish three injected conditions: guest CPU contention, host/QEMU CPU contention, and host-side I/O delay.

**Small convincing demo:** Three runs show the same slow guest `read()` but three different causes. The tool identifies the responsible interval from correlated events, rather than guessing from high aggregate CPU use.

**Measure:** Classification accuracy against controlled fault labels; unexplained time; clock-error sensitivity; lost-event rate; guest p99 and throughput overhead. Compare guest-only tracing, host-only tracing, and combined-but-uncorrelated traces.

**Hardware boundary:** A Linux laptop with KVM supports the richest measurements. On an ARM Mac, Linux guest eBPF plus QEMU host trace events can validate a narrower TCG/device-path prototype. macOS does not supply Linux-host eBPF/KVM tracepoints; do not claim host scheduler attribution at the same resolution there. No GPU needed.

## 4. Cross-architecture ABI mismatch reducer

**ELI5:** When an x86 app breaks on an ARM laptop, automatically produce the smallest example showing which translation or operating-system rule disagreed.

**Evidence and existing work:** Docker already supports multi-platform images, QEMU emulation, cross-compilation, and native builders. QEMU user-mode already translates syscalls, but documents namespace-related `clone` restrictions and possible guest/host memory-model issues. Running a build on both architectures is not itself new. [Docker multi-platform builds](https://docs.docker.com/build/building/multi-platform/), [QEMU user-mode limitations](https://www.qemu.org/docs/master/user/main.html). `muvm` already runs applications in a microVM, so “put the app in a VM” also has existing implementations. [muvm upstream](https://github.com/AsahiLinux/muvm).

**Build:** A semantic operation language for a bounded Linux API family, such as files plus signals or mmap plus shared-memory IPC. Generate one operation sequence and execute it in QEMU user-mode and a full-system guest, optionally adding a native build on the host's own ISA. Normalize irrelevant values such as addresses and PIDs while preserving meaningful results, error codes, and file contents. Reduce disagreements to a standalone C reproducer. Add a classifier for known user-mode restrictions versus unexplained mismatches. Specify allowable outcomes for concurrency rather than treating every scheduling difference as a bug.

**Specific contribution:** Architecture-aware trace normalization and dependency-preserving reduction for a useful API subset. This is an automated diagnostic component, with a generated executable reproducer as its output.

**Small convincing demo:** Feed a real cross-platform application symptom into a focused syscall test family; automatically isolate a namespace operation or memory-layout assumption that behaves differently across the two execution modes. Use deliberately seeded mistakes to measure detection before searching for unknown defects.

**Measure:** Seeded mismatch recall, false positives, reproducer size, reduction time, coverage of the selected API family, and runtime cost. Baselines: build-and-smoke-test on both targets; raw syscall trace diff; generic test reduction.

**Hardware boundary:** One ARM Mac with a Linux VM can run native ARM tests and emulated x86 tests. Two QEMU modes are not independent x86 hardware truth, and neither validates real weak-memory behavior. Only claim native x86 equivalence if a teammate's ordinary x86 machine supplies that reference. No GPU benchmarking.

## 5. Application-triggered virtual-device fault compiler

**ELI5:** Instead of unplugging a server at a random time, make its virtual disk fail at the exact moment an app says “your data is saved.”

**Evidence and existing work:** QEMU `blkdebug` already provides stateful, sector-aware error rules and request suspend/resume; QTest already tests emulated devices. CrashMonkey already performs filesystem crash-consistency testing. A project that merely injects EIO or reimplements generic crash testing adds little. [QEMU blkdebug](https://www.qemu.org/docs/master/devel/testing/blkdebug.html), [QTest](https://www.qemu.org/docs/master/devel/testing/qtest.html), [CrashMonkey](https://www.usenix.org/conference/hotstorage17/program/presentation/martinez).

**Build:** A small fault specification compiler that joins a cooperative application marker with a concrete virtio/block request. For example: after a specified transaction marker, suspend the next matching flush; reset the VM; recover; and check the application's declared durability rule. Add a thin QEMU trace/control hook only where the existing interfaces cannot express the association. Define a device failure model explicitly, so a deliberately dishonest disk is not mislabeled as an application bug. Begin with one queue, one storage backend, and a tiny write-ahead-log service.

**Specific contribution:** Compiling application-level fault conditions into virtual-device-level triggers, with an end-to-end correctness witness. It bridges semantic operations and device actions rather than providing another random chaos dashboard.

**Small convincing demo:** Distinguish a service that acknowledges before durable flush from one that waits for flush, then explain the surviving/lost acknowledged operations after reset. Compare fault injection above and below the guest OS to show why the layer matters.

**Measure:** Trigger precision; semantic failures discovered per test budget; false accusations against a correct reference; recovery latency; trace/control overhead. Baselines: wall-clock-triggered VM resets and block-event-only injection.

**Hardware boundary:** One laptop running QEMU with disposable overlay disks. TCG works for correctness testing on a Mac; results do not predict physical SSD firmware behavior or real hardware throughput.

## Additional candidates considered

- **Checkpoint contract auditor:** Inspect external files, sockets, and locks; generate and validate a quiescence plan. CRIU explicitly documents that continuing after checkpoint can invalidate external files and TCP state. A useful extension would connect an external dependency graph to an enforceable checkpoint barrier; a static checklist alone is too shallow. [CRIU advanced usage](https://www.criu.org/Advanced_usage), [CRIU TCP restoration](https://www.criu.org/TCP_connection).
- **CPU-only opaque-runtime fault harness:** A mock asynchronous compute API could exercise lost completion, cancellation, delayed errors, and process death without a GPU. This validates the application's handling of a specified simulated API, not CUDA/ROCm compatibility, device safety, or performance. It is a weaker hardware-facing choice under the current equipment constraint.
- **Adaptive probe fallback:** A small compiler could preserve a defined measurement across missing kernel hooks by selecting different verified probes. This needs a precise semantics and overhead study; generic eBPF deployment automation would be insufficient. Prefer the concrete virtio attribution project above unless the team wants compiler/toolchain work.

## Two especially concrete compatibility projects

### 6. Teach gVisor one missing Linux behavior

**ELI5:** A real application asks its sandbox for an operating-system feature, and the sandbox says “I do not know that command.” Implement that feature so the application works inside the sandbox.

The inspected official ARM64 compatibility table marks `io_uring_register` unimplemented and marks `preadv2`/`pwritev2` as lacking RWF flags. It also cautions that applications sometimes have working fallbacks, so an unsupported entry alone does not prove an application is broken. [gVisor ARM64 compatibility](https://gvisor.dev/docs/user_guide/compatibility/linux/arm64/).

**Build:** First pin a gVisor revision and demonstrate an actual application failure. Select one narrow behavior: one registration operation plus its required submission/completion behavior, or one meaningful RWF flag for a defined filesystem. Implement it inside gVisor's userspace kernel while preserving the sandbox boundary. Add differential conformance tests against Linux covering invalid pointers, bad descriptors, partial I/O, cancellation/lifetime rules where relevant, and error codes. Avoid promising all of io_uring. A return-success stub is not compatibility.

**Contribution and demo:** Before/after execution of the unchanged real application, plus a small upstream-quality semantic implementation. Measure supported cases, differential failures, runtime overhead, and application correctness/throughput. **Hardware:** an ordinary Linux machine or ARM Linux VM on a Mac. Recheck the selected source revision before implementation; the table is a candidate-finding source, not a guarantee that the gap remains open. This is closer to “adding CUDA support on another platform” than a monitoring project, without needing a GPU.

### 7. Compile a bounded new eBPF feature for older kernels

**ELI5:** Translate a new instruction into older instructions so an older Linux kernel can run the program.

`bpf_loop` invokes a callback repeatedly with early exit and a defined return count; the upstream implementation is concrete enough to serve as the semantic reference. [Linux helper introduction](https://github.com/torvalds/linux/commit/e6f2dd0f80674e9d5960337b3e9c2a242441b326). The helper reference identifies Linux 5.17 as its introduction. [bpf_loop reference](https://docs.ebpf.io/linux/helper-function/bpf_loop/). CO-RE already handles BTF-driven type/field relocations; that mechanism does not itself implement a missing runtime helper. [Kernel libbpf overview](https://docs.kernel.org/bpf/libbpf/libbpf_overview.html).

**Build:** A small LLVM/source transformation for statically known callbacks and provably small iteration bounds. Inline the callback and lower it to a verifier-acceptable bounded loop, or selectively unroll tiny bounds. Preserve early-exit count, context updates, and supported error behavior; reject cases outside the defined subset. Let a loader select the original object on capable kernels and the transformed object on older ones. The compiler must model code-size/verifier costs, since replacing a helper with a large loop can make a program unloadable.

**Contribution and demo:** A modern sample that fails to load on the older kernel now loads and produces matching results after translation. Compare against manual fallback code and indiscriminate unrolling. Measure verifier acceptance, verifier time/state exploration, instruction count, semantic agreement, and runtime overhead. **Hardware:** two small Linux guests with pinned kernels on one laptop; no special device. Keep the initial target to one helper and one program type. This is feature translation, not a claim to run every modern eBPF program on every old kernel.

## Suggested choice

For the clearest new runtime capability and a strong laptop demo, choose **snapshot-safe resource repair**. For a reusable debugging tool with deep algorithmic work, choose **failure-capsule reduction**. For the closest fit to kernel/virtualization internals, choose **the virtio identity bridge and causal attribution**. All three can be evaluated through controlled defects and workloads; finding a new upstream bug is a stretch outcome rather than the project's sole success condition.

## Team-fit refinement after the user's clarification

The user has model-serving experience, but their teammates do not. They prefer a DevOps/SRE or low-level systems entry point that the whole team can learn. A useful workload is therefore a small CPU-only streaming server: it preserves familiar deployment and long-lived-request concerns without requiring ML knowledge.

**Additional recommended direction: transfer established conversations during a server upgrade.** Build a cooperative C/Rust runtime library and supervisor. At an explicit message boundary, pause reads, transfer established socket descriptors and versioned parser/application state to a new process, and commit ownership only after the replacement is ready. Add recovery when the replacement crashes during handoff. Start with one plain-TCP framing protocol; TLS and arbitrary applications are outside the initial contract. Demonstrate one client connection surviving v1-to-v2 upgrades, including fragmented messages, without missing or duplicated sequence numbers. Measure the maximum pause, failed upgrades, and missing/duplicate messages. nginx already retains old workers to serve existing clients during graceful reloads; moving those established conversations into new code is the proposed scope. This is a bounded project contribution, not a claim that live-update systems are new. [nginx process control](https://nginx.org/en/docs/control.html).

**Pinned gVisor check:** At commit `0cda8a6e6ba21d93092c1dbfd7e4999f1ee54616`, both syscall tables return `ENOSYS` for `io_uring_register`. The ring implementation supports NOP and READV, and its READV handler rejects nonzero SQE flags. A coherent initial extension is therefore `IORING_REGISTER_FILES`/unregister plus `IOSQE_FIXED_FILE` for the existing READV operation, rather than promising read/write or all of io_uring. Include file-reference lifetimes, original descriptor close/reuse, teardown, and invalid-index semantics in Linux differential tests. First reproduce the gap with a small liburing program; an unchanged larger application is a stretch target after verifying its other requirements. [Pinned syscall table](https://github.com/google/gvisor/blob/0cda8a6e6ba21d93092c1dbfd7e4999f1ee54616/pkg/sentry/syscalls/linux/linux64.go), [pinned ring implementation](https://github.com/google/gvisor/blob/0cda8a6e6ba21d93092c1dbfd7e4999f1ee54616/pkg/sentry/fsimpl/iouringfs/iouringfs.go), [liburing registration specification](https://github.com/axboe/liburing/blob/master/man/io_uring_register.2).
