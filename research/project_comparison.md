# Comparison of nine systems project directions

Research checked: 2026-10-22. This is a source and documentation review, not a record of building or benchmarking the upstream projects. The ranking is an engineering judgment for this team, not a measured quality score or a claim that a research direction is globally new.

## Team and selection criteria

The team has consumer computers. The user's verified coursework includes ARM64 Linux VMs on an M3 Mac with 16 GB RAM, QEMU experiments and migration, networking, Docker, Kubernetes, and measurement scripts. The user also reports model-serving experience; teammates do not share that ML background. The project should offer substantial runtime/OS work, an understandable demonstration, and a useful division of implementation and experimental work without requiring a GPU. Calendar time was not treated as a constraint.

I prioritized a concrete missing capability, reusable implementation foundations, Linux behavior as an independent correctness reference where available, manageable hardware requirements, and a contribution that can be explained without overstating novelty.

## Overall comparison

Original idea numbers are retained. A usable implementation may implement a foundation or competing approach rather than the precise proposed extension.

| Rank | Original idea | Existing implementation or approach | Defensible student contribution | Main advantage | Main disadvantage |
|---|---|---|---|---|---|
| 1 | #2: gVisor Linux compatibility | gVisor's userspace kernel, its native/sandbox syscall test suite, and Linux/liburing reference behavior | Registered-file lifecycle and fixed-file reads for the existing io_uring READV operation | A specific missing behavior and a direct correctness reference | Large codebase; registration alone does not enable arbitrary io_uring applications |
| 2 | #3: reducible failure capsule | QEMU replay; rr process replay; Antithesis deterministic testing | Dependency-aware reduction across service requests and infrastructure faults, with fresh recordings | Strong SRE outcome and close fit to the user's QEMU experience | Re-recording candidates can be expensive; reproducibility must be established first |
| 3 | #1: stateful live upgrade | tableflip connection inheritance; nginx draining; historical Kitsune/MCR stateful updating | A bounded modern implementation with versioned protocol state and tested failed-handoff recovery | Accessible, visible deployment demonstration | Generic state transfer and rollback already have prior work; correctness exceeds descriptor passing |
| 4 | #4: snapshot-safe restoration | Firecracker/QEMU generation notifications; CRaC repair callbacks | Repair ordering, external lease fencing, and traffic admission for explicitly supported resources | Clear connection to warm workers and service restoration | Cooperative application hooks and an external authority are necessary |
| 5 | #6: virtual power-loss testing | QEMU blkdebug, Linux dm-log-writes, CrashMonkey, Pathfinder | A precisely specified persistence model or improved failure-sequence minimization | Strong experiments and no specialized device required for a model | Markers and crash replay already exist; needs a sharper extension |
| 6 | #5: eBPF feature backport compiler | libbpf CO-RE and capability probing; bounded loops and existing kernel bpf_loop implementation | Lower one small, well-defined helper subset for older kernels | Compiler/verifier depth and a clean cross-kernel demonstration | Verifier acceptance can change; missing runtime semantics cannot always be synthesized |
| 7 | #7: guest-host latency attribution | QEMU trace events, perf kvm, cross-layer VM metrics exporters | Request identity propagation and evidence-based attribution across one virtio path | Directly useful for investigating VM performance | Cross-layer correlation and clock uncertainty are hard; macOS host visibility is limited |
| 8 | #9: CUDA compiler failure reduction | C-Vise, llvm-reduce, SCALE's documented reduction workflow, chipStar compilation | CUDA-aware frontend and coordinated host/kernel reduction passes | Can contribute without owning a GPU | A generic reducer wrapper adds little; compiler expertise and architecture support must be checked |
| 9 | #8: QEMU user-mode ptrace | QEMU's GDB interface; ptrace compatibility work in other emulators/forks | A deliberately restricted tracing-compatibility implementation or test suite | Very deep architecture/ABI work | Upstream QEMU explicitly rejects this direction; process/signal/debugger semantics are a large scope |

## 1. Established conversations during live upgrade

[Cloudflare tableflip](https://github.com/cloudflare/tableflip) is usable open-source code for graceful process upgrades on Linux/macOS. Its [descriptor implementation](https://github.com/cloudflare/tableflip/blob/master/fds.go) includes established-connection registration/inheritance. Descriptor transfer itself is therefore already available. [nginx process control](https://nginx.org/en/docs/control.html) provides the important alternative baseline of letting old workers continue serving existing connections.

Historical dynamic-update research goes further. [Kitsune](https://mhicks.me/papers/kitsune.pdf) addresses C program state transformation, and [Mutable Checkpoint-Restart, Middleware 2014](https://download.vusec.net/papers/middleware-2014.pdf) describes transferring state/open connections and reversible updates. [Kitsune's available code](https://github.com/kitsune-dsu/kitsune-core) has a 2015 default-branch commit and documents old toolchain constraints; it is historical research code rather than a maintained modern starting point. Their existence invalidates a claim that generic stateful upgrading or rollback would be new.

A suitable course project could still build a modern cooperative runtime for one plain-TCP framed protocol, with versioned parser/application state, exclusive socket ownership, and failures injected before and after the handoff decision. Evaluate missing/duplicate messages, disconnects, maximum pause, and failed upgrade recovery. Rollback after externally visible output requires a defined protocol; retaining an old process alone does not undo output already sent to clients.

For a maintained Rust operational baseline, [Pingora's upgrade guide](https://github.com/cloudflare/pingora/blob/623e163dfab9685c4a49bab08ed78838dd366ba6/docs/user_guide/graceful.md) documents listener inheritance and graceful draining. It does not automatically migrate arbitrary protocol state.

## 2. gVisor registered-file compatibility — selected project

The current source check used gVisor commit [734b12546c10a5433385313332c57f659a7c6988](https://github.com/google/gvisor/tree/734b12546c10a5433385313332c57f659a7c6988), dated 2026-10-21. Its [Linux syscall table](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/syscalls/linux/linux64.go) still returns ENOSYS for io_uring_register. The [ring implementation](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/fsimpl/iouringfs/iouringfs.go) supports NOP/READV and rejects nonzero submission flags. This is a specific implementation gap, rather than an inference from an old issue alone.

[liburing's registration specification](https://github.com/axboe/liburing/blob/master/man/io_uring_register.2) defines the reference API. [gVisor's syscall tests](https://github.com/google/gvisor/blob/master/test/syscalls/README.md) already run the same tests natively and inside runsc. Its [platform guide](https://gvisor.dev/docs/user_guide/platforms/) recommends systrap for many VM deployments; KVM is not a prerequisite for the proposed experiment. The [repository build instructions](https://github.com/google/gvisor) cover ARM64 and Bazel-based development. A 16 GB laptop's actual build/test resource usage remains to be verified; limit parallel build jobs and begin with a focused smoke test.

Suggested title: **Resource-Safe io_uring File Registration in gVisor**.

ELI5: an application gives the operating system a reusable list of open files. Linux understands the request; this sandbox currently does not. Implement the missing behavior while ensuring the list never silently points to the wrong file.

### Required contribution

1. Implement IORING_REGISTER_FILES and IORING_UNREGISTER_FILES for a stated, documented subset.
2. Implement IOSQE_FIXED_FILE resolution for the existing READV path.
3. Preserve file-object references across closure/reuse of the application's original descriptor numbers.
4. Handle failed registration, teardown, repeated registration, invalid indexes/pointers, and concurrent access according to observed Linux semantics for the chosen kernel version.
5. Add meaningful differential tests and a file-reading workload that uses exactly the supported operations. A larger unchanged application is a stretch goal after checking all of its required operations and flags.

The implementation belongs inside gVisor's userspace kernel and must retain its resource/sandbox model. Returning success without implementing lifetimes, or directly exposing arbitrary host io_uring behavior, does not satisfy the proposal.

### Evaluation

Compare native Linux, unmodified gVisor, and patched gVisor in the same Linux environment with io_uring explicitly enabled for the sandbox. Check data, return values, error codes, close/reuse cases, invalid inputs, resource cleanup, and concurrency. Then measure throughput/latency and CPU/resource costs for registered and unregistered paths. Compatibility is the required result; a performance gain is an empirical question.

A simple demonstration closes the original descriptor after registration and reuses its numeric value for a different file. The registered operation must still read the originally registered file. This exposes the ownership issue far more clearly than a successful read alone.

Optional extension: registered-file updates and more demanding concurrent lifecycle tests, after establishing Linux's relevant semantics. Checkpoint/restore integration requires its own explicit contract if included.

### Pros and cons

**Pros:** concrete upstream gap; substantial resource-lifetime/concurrency work; no ML knowledge or GPU requirement; existing implementation and test infrastructure; a clear before/after demonstration; potential upstream-quality contribution independent of acceptance.

**Cons:** Go implementation plus C/C++ tests and Bazel onboarding; build cost on a 16 GB machine is unmeasured; io_uring is limited/disabled by default in gVisor; other missing operations can prevent a larger application from running; upstream acceptance and a speedup are not guaranteed. The [compatibility guide](https://gvisor.dev/docs/user_guide/compatibility/) explains that many applications already fall back to other I/O APIs, so this is not evidence that ordinary applications broadly fail in gVisor.

## 3. Reducible replayable failures

[QEMU replay](https://www.qemu.org/docs/master/system/replay.html) supplies whole-machine recording/replay; [rr](https://github.com/rr-debugger/rr) supplies process-level replay. [Antithesis](https://antithesis.com/docs/resources/deterministic_simulation_testing/) documents a commercial deterministic-testing approach; it is not a reusable open-source VM backend.

The contribution should be semantic reduction of a request/fault scenario, beyond activating a recorder. Changing requests requires running and recording a new candidate, not deleting arbitrary records from QEMU's event log. Start with a small single-vCPU TCG guest and a failure predicate such as duplicate acknowledged operations. Measure repeated reproduction, remaining requests/faults, number of candidate trials, time, and artifact size. Production KVM/HVF execution is not automatically convertible into exact TCG replay.

## 4. Safe repair after snapshot restoration

[Firecracker snapshot support](https://github.com/firecracker-microvm/firecracker/blob/main/docs/snapshotting/snapshot-support.md) already documents VMGenID and VMClock generation notifications, while [QEMU VMGenID](https://www.qemu.org/docs/master/specs/vmgenid.html) supplies a related primitive. [CRaC](https://crac.org/) and its [OpenJDK implementation](https://github.com/openjdk/crac) provide before-checkpoint/after-restore coordination APIs. Simply introducing another callback framework is insufficient differentiation.

Firecracker's documented VMClock generation/poll support requires Linux 7.0 or specified Amazon Linux backports; do not assume any older guest kernel supplies it. A QEMU-backed prototype can use its own explicit supported restoration signal instead of promising all Firecracker features on a Mac.

An extension can combine dependency-ordered resource repair with an external broker that rejects stale lease owners, and gate traffic until repair succeeds. Restrict the adapters to cached IDs, one connection pool, and one lease protocol. Compare kernel generation notification alone, ordinary repair hooks, full restart, and the coordinated protocol. It must fail closed when a required repair fails; arbitrary applications cannot have all hidden state repaired transparently.

[CRaC's best practices](https://crac.org/reference/best-practices/) already include resource access coordination, and [SnapStart](https://docs.aws.amazon.com/lambda/latest/dg/snapstart-uniqueness.html) already addresses cached uniqueness. Hooks, traffic gating, and lease fencing are each established techniques; the value must be a demonstrated integration gap and rigorous experiments.

## 5. eBPF feature lowering

[libbpf's overview](https://docs.kernel.org/bpf/libbpf/libbpf_overview.html) explains CO-RE type relocation, which does not implement missing kernel helper behavior. The [upstream bpf_loop introduction](https://github.com/torvalds/linux/commit/e6f2dd0f80674e9d5960337b3e9c2a242441b326) provides concrete helper semantics.

Current Linux [already inlines bpf_loop](https://github.com/torvalds/linux/blob/a804c5742bff224d4cb4d25dd383554d598be32b/kernel/bpf/fixups.c#L2519). The proposed distinction is offline lowering before an older verifier must accept the program. [bpfcompat](https://github.com/Kernel-Guard/bpfcompat) already supplies real-kernel compatibility CI, while [bpftime](https://github.com/eunomia-bpf/bpftime) supplies a userspace runtime. These are public implementation foundations/alternatives; neither should be described as a newly invented project component.

The bounded proposal translates known callbacks and small constant limits into older-kernel-compatible code, then checks verifier acceptance and semantic agreement in two pinned Linux guests. Dynamic bounds, arbitrary callbacks, kfuncs, missing map types, and general new-kernel functionality are outside the initial scope. Compare against manually maintained fallback code and naive unrolling. A full compiler framework is a steeper starting point than a focused runtime patch.

## 6. Disk power-loss correctness

[QEMU blkdebug](https://www.qemu.org/docs/master/devel/testing/blkdebug.html) already supports stateful block faults and suspension. [Linux dm-log-writes](https://docs.kernel.org/admin-guide/device-mapper/log-writes.html) models write/flush ordering and permits userspace marks, with a [replay utility](https://github.com/josefbacik/log-writes). [CrashMonkey](https://github.com/utsaslab/crashmonkey) supplies crash-consistency testing; [Pathfinder](https://github.com/efeslab/Pathfinder) supplies application-level representative crash-state testing.

Therefore application markers plus replay are already implemented approaches. A credible extension needs an explicit new persistence/fault model, improved reduction/exploration, or a carefully evaluated capability absent from the chosen baseline. The physical-device model must be specified to avoid accusing correct applications after deliberately violating storage guarantees. Some artifacts have architecture, kernel, or persistent-memory requirements; availability of code is not proof that every artifact runs natively on an M3 Mac.

Pathfinder's inspected tracer uses Intel Pin and builds intel64 tools, so its 2025 application-testing artifact is not a native ARM drop-in. CrashMonkey's README lists tested kernels up to 5.6, making artifact compatibility a practical consideration. For detailed dates and alternatives, see [the testing comparison](comparison_testing.md).

## 7. Request-scoped guest/host latency

[QEMU tracing](https://www.qemu.org/docs/master/devel/tracing.html) already has device events and correlator guidance. [perf kvm](https://github.com/torvalds/linux/blob/master/tools/perf/Documentation/perf-kvm.txt) supplies guest/virtualization profiling. [kubevirt-metrics-exporter](https://github.com/openshift-virtualization/kubevirt-metrics-exporter) combines VM/QMP and host-side metrics.

A meaningful extension would trace one request's identity across a single virtio-blk queue and reconstruct waiting intervals, including missing-evidence/unknown outcomes and clock uncertainty. Compare with guest-only, host-only, and uncorrelated combined observations. Inject guest CPU contention, host CPU contention, and host I/O delay separately. A Mac can prototype the guest/device bridge, but it lacks Linux host scheduler/eBPF interfaces, weakening full causal validation without a teammate's Linux host.

## 8. Foreign-architecture ptrace compatibility

[QEMU user-mode documentation](https://www.qemu.org/docs/master/user/main.html) still describes ptrace as unimplemented. Its existing debugging interfaces cover a different use case from an emulated in-guest Linux tracer. More significantly, a [QEMU maintainer's July 2025 patch](https://lists.gnu.org/archive/html/qemu-devel/2025-07/msg06524.html) explicitly rejects implementing ptrace for linux-user.

A forked, bounded teaching prototype remains possible, but it should not be pitched as an expected upstream contribution. Tracer/tracee scheduling, signal stops, process trees, guest registers, memory accesses, and architecture-specific ABI behavior create a much larger semantic surface than the gVisor registration task. Public experimental work in other emulator forks must be distinguished from upstream support.

A concrete current alternative is this [independent FEX fork](https://github.com/StonkGuy/FEX/blob/938eedfcd79eb00e86561fbdf4933770766f0ba9/EAC-README.md), pinned to 2026-10-20. Its patch inventory includes ptrace emulation, register/debug-state support, and tests. It is explicitly not an upstream FEX feature or a general guarantee that arbitrary tracers work. Any course work should identify a bounded unimplemented behavior instead of recreating that entire compatibility layer.

## 9. CUDA compiler reduction

[C-Vise](https://github.com/marxin/cvise), [llvm-reduce](https://llvm.org/docs/CommandGuide/llvm-reduce.html), and [chipStar](https://github.com/CHIP-SPV/chipStar) provide usable foundations. [SCALE's own bug-report guide](https://docs.scale-lang.com/1.3/contact/report-a-bug/) already recommends C-Vise, so generic compiler crash minimization is established practice.

A stronger extension would add CUDA-aware frontend configuration and transformations that update kernel declarations and launch arguments together, comparing them against generic text reduction. The inspected [C-Vise transformation manager](https://github.com/marxin/cvise/blob/master/clang_delta/TransformationManager.cpp) has relevant language-specific configuration worth studying. This is a proposed extension seam, not proof that C-Vise cannot reduce any CUDA source. CPU-only experiments can check preserved compilation failures; they cannot establish GPU execution correctness or speed. Check toolchain/SDK architecture support before choosing a Mac-only route.

## Decision

Choose **#2, Resource-Safe io_uring File Registration in gVisor**. It offers the clearest combination of a verified current implementation gap, meaningful systems semantics, existing tests, and ordinary-hardware evaluation. #3 is the strongest alternative if the team prefers incident debugging and experiments over learning a large runtime's internals. #1 remains a valid course project with the revised, explicitly prior-art-aware scope.

Detailed supporting notes: [runtime, snapshots, and tracing compatibility](comparison_runtime.md), [gVisor, eBPF, and virtio](comparison_kernel.md), and [replay, storage, and CUDA reduction](comparison_testing.md). They include further implementation links, pinned source revisions, and maintenance evidence.
