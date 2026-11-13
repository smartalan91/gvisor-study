# Existing implementations and remaining course contributions: projects 3, 6, 9

Checked 2026-10-22 against primary documentation, upstream code, authors' artifacts, and first-party reports. No implementation or hardware experiment was performed. The target is an M3 Mac with 16 GB RAM and a Linux VM, without a GPU. Feasibility and project rankings below are engineering judgments, not measured results. A source repository is not proof that its original artifact runs unchanged on ARM Linux.

## 3. Replayable failure capsule with request/fault minimization

**ELI5:** Record a failure as a movie, then find the shortest sequence of requests and failures that still causes the same bug.

### Closest existing work

| Approach | Available implementation | What it already does; implication |
|---|---|---|
| Whole-VM deterministic replay | **Open-source QEMU**, integrated upstream. [Replay documentation](https://www.qemu.org/docs/master/system/replay.html), [icount constraints](https://www.qemu.org/docs/master/devel/tcg-icount.html) | Records nondeterministic device inputs and supports replay-associated snapshots. The project should reuse this machinery. `icount` is TCG functionality, incompatible with multithreaded TCG; it is not a real CPU timing model. Recording alone is not a contribution. |
| Whole-system fault exploration and causal debugging | **Commercial hosted Antithesis**, with publicly documented behavior; not a downloadable open-source hypervisor. [How it works](https://antithesis.com/docs/introduction/how_antithesis_works/), [causality analysis](https://antithesis.com/docs/product/debugging/causality_analysis/) | Already runs software under a deterministic hypervisor, explores faults and workloads, and rebranches executions to estimate which moments made a bug likely. This substantially overlaps the broad vision. The causality report described here is not a documented dependency-preserving minimum-request algorithm. |
| Process record/replay and omniscient debugging | **Open-source rr** plus **commercial Pernosco**. [rr](https://github.com/rr-debugger/rr), [Pernosco](https://pernos.co/) | rr records Linux process executions; Pernosco consumes recordings for searchable execution history. rr supports certain Apple Silicon microarchitectures on Linux, but a VM must virtualize the necessary performance counters. Do not assume an arbitrary macOS-hosted Linux VM satisfies that requirement. |
| Generic sequence minimization | **Open-source Picire**. [Repository](https://github.com/renatahodovan/picire) | Parallel delta debugging already exists. A shell wrapper around Picire and QEMU would mainly be integration work. A contribution needs meaningful dependency handling or measured reduction-efficiency improvements. |

**Other relevant approaches:** [TigerBeetle's VOPR](https://github.com/tigerbeetle/tigerbeetle/blob/main/docs/internals/vopr.md) replays simulations from a seed and commit while replacing clocks, networks, and disks. [FoundationDB's paper](https://www.foundationdb.org/files/fdb-paper.pdf) describes extensive simulation and fault injection; its [code is public](https://github.com/apple/foundationdb). These are system-specific simulation infrastructures, not drop-in whole-VM replay. The inspected sources do not establish that either has a general automatic request-and-fault minimizer. [WarpStream's March 12, 2024 report](https://www.warpstream.com/blog/deterministic-simulation-testing-for-our-entire-saas) documents actual use of Antithesis to expose a storage failure plus a rare thread interleaving; it is an adoption example, not another public replay engine.

### What would still be enough for a course project?

Implement a **dependency-preserving reducer over a small request/fault language**, using QEMU for recording and replay. For example, a retry requires the original request; deleting an object creation requires deleting or repairing later references. Reduce both workload actions and fault actions while preserving a particular semantic failure, such as a duplicate committed payment. Compare against plain Picire/ddmin, with the same test oracle and time budget.

Each modified candidate must be run and recorded anew. Removing bytes from a low-level replay log does not constitute a valid replay reduction. Package the final QEMU build/configuration, image identity, overlay, inputs, and replay log. Start with one VM containing the participating processes and a controlled external driver. Do not promise automatic deterministic replay of several independently recorded VMs, or conversion of a production KVM/HVF incident into identical TCG replay.

**Evaluation:** failure preservation across repeated replay, retained requests and faults, reduction trials, total time, invalid candidate rate, artifact size. Use multiple deliberately seeded failures and, if available, a previously reported defect; discovering an unknown bug should not be the only success criterion.

**M3/16 GB:** plausible with one tiny single-vCPU TCG guest and sequential reduction trials. CPU cost is the limitation; large service stacks and parallel VM trials are poor fits. This has strong virtualization/SRE relevance, but QEMU replay compatibility and the experiment harness can consume much of the project.

**Verdict:** a strong course project if the reducer is the main contribution. “Local open Antithesis” is an unrealistic scope and an inaccurate novelty claim.

## 6. Precise virtual-disk power-loss and durability testing

**ELI5:** Cut the virtual disk's power at a carefully chosen moment, then check whether data the application promised to save actually survived.

### Closest existing work

| Approach | Available implementation | What it already does; implication |
|---|---|---|
| Targeted block errors and breakpoints | **Open-source QEMU blkdebug**. [Documentation](https://www.qemu.org/docs/master/devel/testing/blkdebug.html) | Stateful rules can match operation events and sectors and inject errors; request suspension/resumption is supported. Merely adding EIO injection or pausing an I/O request would duplicate existing functionality. An I/O error is not the same failure model as losing volatile writes. |
| Flush-aware block recording and marked replay | **In-tree Linux dm-log-writes**, with a [public replay utility](https://github.com/josefbacik/log-writes). [Kernel documentation](https://docs.kernel.org/admin-guide/device-mapper/log-writes.html) | Models completed writes around preflush/FUA boundaries and accepts arbitrary userspace marks. Therefore, “application markers plus disk replay” alone is already covered. It is an especially useful baseline and possible building block. |
| Bounded filesystem crash testing | **Public research artifacts CrashMonkey and ACE**, OSDI 2018. [Repository](https://github.com/utsaslab/crashmonkey) | CrashMonkey records/replays and checks filesystem persistence; ACE systematically generates bounded filesystem workloads. The README lists tested kernels up to 5.6, so budget for compatibility work rather than assuming current ARM Linux support. |
| Application-level state-space reduction | **Public research artifact Pathfinder**, OOPSLA 2025; also presented at PLDI 2026. [Paper/program](https://pldi26.sigplan.org/details/pldi-2026-papers/118/-SIGPLAN-Scalable-and-Accurate-Application-Level-Crash-Consistency-Testing-via-Repre), [implementation](https://github.com/efeslab/Pathfinder) | Already selects representative crash states and checks POSIX/MMIO applications. Its tracer uses Intel Pin; its setup produces `obj-intel64` tools. The existing implementation is not a native ARM drop-in, despite the README's broad Linux hardware wording. |

**Other relevant implementations:** [ALICE in HashiCorp raft-wal](https://github.com/hashicorp/raft-wal/blob/main/alice/README.md) is a concrete application-level integration with Docker workloads and checkers, including changes to the old research tool. [Chipmunk](https://github.com/utsaslab/chipmunk), EuroSys 2023, tests persistent-memory filesystems and includes Syzkaller and ACE; its README explicitly says real persistent-memory hardware is unnecessary and requests at least 8 GB RAM. The old FlyTrap repository URL redirects to Chipmunk. These are relevant precedents, but PM cache-line persistence is a different model from a virtual block disk.

### What would still be enough for a course project?

Develop and validate a **small executable durability contract across application acknowledgments and the virtual block device**. It should distinguish submission, completion, flush/FUA durability, and crash. For a deliberately narrow device model, maintain a stable image plus modeled volatile writes; a crash discards only state permitted by that model. Join external transaction receipts with the block history and produce a compact witness when an acknowledged operation is lost. Support one queue, one filesystem, and a small WAL service before widening scope.

The defensible contribution is the end-to-end contract, implementation, and evidence that it distinguishes application mistakes from device-model violations. Neither application markers nor enumerating crash points is new. Alternatively, a native ARM tracing backend for an existing artifact is a concrete compatibility contribution, but its scope should be declared as a port/extension rather than a new crash-testing method.

**Evaluation:** compare against wall-clock VM termination, blkdebug error injection, and dm-log-writes replay; measure trigger precision, recovery invariants, failures found per test budget, false accusations against a correct reference, and unexplored crash states. Include correct and intentionally broken flush protocols. A guest reset or killing QEMU alone does not establish which writes disappear from the host's caches; the experiment must explicitly construct the chosen durable image.

**M3/16 GB:** a small QEMU guest and disposable images are sufficient for the proposed virtual-disk model. Linux kernel tools can run inside the guest. Existing x86/Pin artifacts may require emulation or a tracer port. No physical SSD or persistent-memory hardware claim should follow from these tests.

**Verdict:** very good virtualization relevance and an understandable demo, but the existing-tool overlap is exceptionally high. The earlier “application-triggered fault compiler” description was too broad to establish a distinct capability.

## 9. CUDA compiler failure minimizer

**ELI5:** Turn a huge GPU program that breaks a compiler into the few lines that still break it, without needing to run the GPU program.

### Closest existing work

| Approach | Available implementation | What it already does; implication |
|---|---|---|
| Source-language reduction | **Open-source C-Reduce and C-Vise**. [C-Reduce](https://github.com/csmith-project/creduce), [C-Vise](https://github.com/marxin/cvise) | Already shrink C/C++ programs around an interestingness test; C-Vise documents compiler-crash fingerprints, parallel trials, and multi-file reduction. Those features alone are not a new project. Its README currently seeks maintainers. |
| Compiler-IR reduction | **Upstream LLVM llvm-reduce**. [Documentation](https://llvm.org/docs/CommandGuide/llvm-reduce.html), [real CUDA-origin reduction report, June 2025](https://github.com/llvm/llvm-project/issues/145937) | Reduces LLVM IR/MIR around an external test. The issue explicitly used it to reduce an excessive compile-time case from CUDA code targeting AMD. “Use llvm-reduce on CUDA-generated IR” has an exact existing example. |
| CUDA compiler diagnostic workflow | **Existing SCALE product workflow**, using public C-Vise. [Official SCALE 1.3 documentation](https://docs.scale-lang.com/1.3/contact/report-a-bug/) | SCALE emits preprocessed reproducer files and specifically recommends C-Vise for reducing compiler crashes. This directly overlaps a generic CUDA-reducer wrapper. SCALE's compiler product is distinct from the open-source reduction tool it recommends. |
| CUDA-aware frontend extension seam | **Current C-Vise source**, rather than a separate new tool. [TransformationManager.cpp](https://github.com/marxin/cvise/blob/134d6f6a2c0344903b44629b27e211d9b15dee1c/clang_delta/TransformationManager.cpp) | The inspected initialization dispatch supports C, C++, OpenCL, and HIP, then rejects other input kinds; no CUDA branch appears there. This is a specific candidate for improved AST reduction. It does not mean that all C-Vise passes fail on CUDA or that preprocessed inputs cannot already be reduced. |

### What would still be enough for a course project?

Extend an existing reducer with **proper CUDA frontend configuration and two or three coordinated AST transformations**. For example, remove an unused kernel parameter together with its launch arguments; simplify host/device-qualified overload groups while retaining the relevant target; reduce launch configuration or device-template dependencies without making most candidates syntactically invalid. Confirm the selected gaps with a baseline corpus before implementing them.

Use historical public Clang CUDA crashes or compile-time regressions with pinned failing versions. Keep the same phase and diagnostic signature, rather than accepting any compiler error. Report why each transformation is useful beyond the existing generic passes. A wrapper that only packages a container, runs C-Vise, and matches a stack frame is mostly integration; those individual capabilities already exist.

**Evaluation:** reduction size, successful candidate ratio, compiler invocations, elapsed time, failure-signature preservation, and marginal benefit of each CUDA-specific pass. Baselines should include current C-Vise/C-Reduce and llvm-reduce where IR is available. A timeout is a noisy oracle, so use repeat checks and a generous threshold for compiler-hang cases.

**M3/16 GB:** compile-only frontend and backend failures can be investigated on the CPU with an appropriate Linux/LLVM toolchain. NVIDIA documents [driverless/GPU-less CUDA compilation in Warp's AOT workflow](https://nvidia.github.io/warp/latest/user_guide/programming_model/code_generation.html); this establishes that compiling device code need not execute it, not that every NVIDIA toolchain runs natively on macOS. Prefer a pinned Clang CUDA setup in ARM Linux and a bounded corpus; avoid rebuilding all LLVM targets concurrently. This cannot validate GPU runtime crashes, miscompilation output, CUDA-on-AMD execution, or GPU performance.

**Verdict:** the most concrete upstream extension seam among these three, with hardware-independent evaluation. It is principally a compiler-tools project; its fit to a virtualization final is weaker and should be explained through the course's allowed scope, not by adding containers cosmetically.

## Maintenance/date evidence

The following are the latest default-branch commits returned by the GitHub API with an upper bound of 2026-10-22. A recent commit is activity evidence, not a release, support guarantee, or verification that the complete artifact runs.

| Implementation | Observed commit date | Pinned commit |
|---|---|---|
| QEMU | 2026-10-20 | [8967b2fe](https://github.com/qemu/qemu/commit/8967b2fe1b2aaae3c29e207d85fab901d580a2dc) |
| rr | 2026-10-21 | [50d54f2f](https://github.com/rr-debugger/rr/commit/50d54f2f541d79b508044fefdb2574fe2ec746f7) |
| Picire | 2026-08-23 | [1e5b25c5](https://github.com/renatahodovan/picire/commit/1e5b25c5aee2bee62f3e0192d591050219eaec22) |
| CrashMonkey/ACE | 2022-10-01 | [27ca57f8](https://github.com/utsaslab/crashmonkey/commit/27ca57f8cf2760d5d4855e03b8d01f8e5de1628c) |
| Chipmunk | 2024-03-15 | [87619232](https://github.com/utsaslab/chipmunk/commit/87619232e1703f988366400fe8f1151a0421ea54) |
| Pathfinder | 2025-09-02 | [7fe23dc6](https://github.com/efeslab/Pathfinder/commit/7fe23dc69d197c9b48fd990bde1a2d40a8077142) |
| C-Vise | 2026-09-07 | [134d6f6a](https://github.com/marxin/cvise/commit/134d6f6a2c0344903b44629b27e211d9b15dee1c) |
| C-Reduce | 2024-06-01 | [31e855e2](https://github.com/csmith-project/creduce/commit/31e855e290970cba0286e5032971509c0e7c0a80) |

## Candid comparison and conditional pick

| Criterion | #3 Failure capsule reducer | #6 Virtual-disk durability contract | #9 CUDA-specific reducer extension |
|---|---|---|---|
| New capability still defensible | Request/fault dependencies improve reduction | Explicit application-to-device durability witness | CUDA frontend support and coordinated AST passes |
| Existing overlap | High | Very high | Very high for wrapper; narrower source-level gap found |
| Match to VM/container experience | Strong | Strong | Moderate |
| Match to virtualization course | Strong | Strong | Weaker |
| Hardware constraint | TCG speed, supported replay devices | Controlled persistence model, artifact portability | CPU compilation works; no GPU semantic oracle |
| Main failure risk | Harness dominates; failure does not survive edits | Unsound crash model or duplication of existing tools | Generic reducers already win; hard compiler corpus |
| Clear demonstration | Long failure becomes short replay | Bad acknowledgments lose data; good protocol survives | CUDA-specific pass produces smaller valid reproducer |

**Among these three, choose #3 for this team's virtualization/SRE goal**, provided a tiny QEMU recording/replay smoke test succeeds early. Its deliverable is the request-and-fault reducer, not a new hypervisor. It directly extends the team's VM labs, has a reusable artifact, and can be judged without special hardware. Its disadvantages are slow TCG experiments, substantial setup work, and the need for a carefully bounded failure language.

**Choose #9 instead if the team prefers a concrete upstream code contribution and compiler work.** The inspected CUDA frontend seam is more specific than the original broad ideas, but it is less aligned with virtualization. **Place #6 behind these two unless the team is particularly interested in storage correctness**: the underlying learning value is high, while most of the initially proposed feature set already exists in dm-log-writes and research tools.

These are comparisons among the three assigned options only; they do not establish the best choice among all nine projects.
