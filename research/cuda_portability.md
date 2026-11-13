# CUDA portability: systems project openings

Research checked on **2026-10-22**. Scope: consumer laptops/desktops, especially an Apple Silicon Mac with Linux VMs, and experience with QEMU, containers, Kubernetes, and a small MNIST workload. The proposals below are design inferences from the cited limitations; they are not claims of worldwide novelty. No implementation or hardware benchmark was run for this note.

The strongest direction is to improve the reliability of a portability stack: reproduce failures, check ordering assumptions, or admit workloads only when the required capabilities have actually passed tests. Rebuilding CUDA compatibility is much larger, and substantial implementations already exist.

## What already exists

| Project | Existing capability | Consequence for a student project |
|---|---|---|
| [ZLUDA](https://github.com/vosen/ZLUDA) | A replacement CUDA implementation for running existing applications on non-NVIDIA GPUs. Its compiler translates NVIDIA PTX toward AMD RDNA. | “Run CUDA on AMD” alone is already addressed. Its translation pipeline, debugging, and compatibility testing are more focused contribution points. [Compiler/debugging update](https://vosen.github.io/ZLUDA/blog/zluda-update-q3-2025/) |
| [SCALE](https://docs.scale-lang.com/stable/) | Compiles CUDA source for AMD and NVIDIA; supplies CUDA APIs and wrappers around relevant AMD libraries. | Source compatibility alone is not an original project. Source-level analysis or runtime diagnostics should be compared against SCALE's existing tools. |
| [HIPIFY](https://rocm.docs.amd.com/projects/HIPIFY/en/latest/) | Parses or rewrites CUDA source into HIP. AMD explicitly says unsupported libraries and some constructs require manual changes, and target performance requires additional work. | A symbol renamer or unsupported-API list would duplicate existing tooling. There is room for a narrower system that explains and reproduces failures across a complete build/runtime stack. |
| [chipStar](https://github.com/CHIP-SPV/chipStar) | Runs HIP/CUDA through SPIR-V with OpenCL or Level Zero. Its tests distinguish CPU, integrated/discrete GPU, and PoCL configurations. | Provides a real CPU-execution foundation for some kernel tests. It is not a complete CUDA implementation and does not imply Apple GPU support. |
| [CuPBoP](https://github.com/cupbop/CuPBoP) | Translates CUDA for CPU backends including x86, AArch64, and RISC-V. Its documented setup requires Linux, LLVM 14.0.1, and CUDA toolkit components, but no NVIDIA GPU. | CPU execution itself already exists. A scheduler, recovery layer, test oracle, or modernized narrow compiler pass is a more defensible project. The older toolchain is a real integration cost. |
| [PoCL](https://portablecl.org/docs/html/using.html) | Executes OpenCL on CPUs, exposes runtime controls and compiler instrumentation hooks, and already caches compiled kernels. | Useful beneath chipStar for testing and fault injection. Simply adding a compilation cache is not a new contribution. |

Recent evidence matters: SCALE's **1.7.4 release on October 8, 2026** fixes issues in graph execution, synchronization, compilation, and numeric behavior. These are specific, active compatibility problems, not just missing function names. [Release notes](https://docs.scale-lang.com/stable/manual/changelogs/whats-new/)

ZLUDA's **June 29, 2026** update announces version 6, basic texture support sufficient for its Blender workload, early PhysX support, and improved missing-library diagnostics/loading on Windows. Its author describes development as a weekend project again. This is evidence of continuing progress and limited coverage, not general PyTorch or application compatibility. [First-party update](https://vosen.github.io/ZLUDA/blog/zluda-update-q1q2-2026/)

## Five focused project proposals

### 1. Portability failure reducer — strongest compiler/SRE combination

**ELI5:** “When a huge GPU program breaks, shrink it into the smallest example that still breaks.”

**Existing work and gap:** ZLUDA already has tracing/debugging support, and LLVM already provides a general testcase reducer. The proposed contribution is a portability-specific failure predicate that preserves the same failing compilation stage, required device metadata, and failure signature while removing irrelevant code. It should build on those tools, not claim to invent tracing or reduction. [ZLUDA debugging](https://vosen.github.io/ZLUDA/blog/zluda-update-q3-2025/), [llvm-reduce](https://llvm.org/docs/CommandGuide/llvm-reduce.html)

**Prototype:** Take a failing chipStar LLVM-IR-to-SPIR-V compilation, pin the compiler/container, classify the error, run reductions, and emit one archive with reduced input, versions, and a replay command. Begin with compile failures, not wrong numerical output. Add a regression finder across two pinned compiler builds.

**Measure:** Reduction ratio, time to reproduce on a clean runner, preserved-failure rate, and reduction runtime. Compare against an uncustomized reducer and a manually saved build log. Use historical reproducible failures plus separately labeled injected faults.

**Hardware:** CPU only. Apple Silicon can run host-side orchestration natively; the selected Linux compiler image's architecture must be checked. x86 emulation is acceptable for functional experiments, but its timing is not native compiler-performance evidence.

**Serious limit:** Compilation failure reduction does not validate AMD/NVIDIA kernel execution. Wrong-result minimization additionally needs an execution oracle and careful avoidance of undefined behavior.

### 2. Stream-order checker — strongest runtime semantics project

**ELI5:** “Catch a program using an answer before the worker has finished calculating it.”

**Existing work and gap:** CUDA defines stream waits and event dependencies; NVIDIA Compute Sanitizer already checks several GPU memory and synchronization errors. The proposed gap is CPU-executable checking of a deliberately small host API ordering contract across a portability runtime, not a replacement GPU sanitizer. [Stream API semantics](https://docs.nvidia.com/cuda/cuda-runtime-api/cuda_runtime_api/group__CUDART__STREAM.html), [Compute Sanitizer](https://docs.nvidia.com/compute-sanitizer/ComputeSanitizer/index.html)

**Prototype:** Instrument explicit non-default streams, async copy submission, kernel submission, event record/wait, synchronization, and buffer lifetime. Require each sample kernel to declare the buffers it reads/writes. Construct a happens-before graph and flag unordered conflicting operations; emit the smallest offending trace. Execute a selected kernel suite through chipStar's CPU path and compare against a bounded reference model.

**Measure:** Detection and false-positive rates on intentionally faulty and correct programs, smallest counterexample length, and instrumentation overhead. Include tricky event reuse and buffer-free cases as extensions.

**Hardware:** CPU/Linux VM sufficient for the model and selected CPU-runtime tests.

**Serious limit:** The first version excludes default-stream variants, graph capture, dynamic parallelism, and device-internal races. CPU scheduling is not GPU scheduling. The buffer-access declarations restrict the claim to the modeled contract.

### 3. Capability-tested job admission — strongest DevOps/Kubernetes combination

**ELI5:** “Before sending a job to a machine, make the machine prove it can do the job's important tricks.”

**Existing work and gap:** HIPIFY and SCALE already publish coverage information; Kubernetes already supports resource selection and allocation. The proposed contribution is an admission contract backed by small executable compatibility probes and invalidated when the compiler/runtime/image changes. It is stronger than selecting a node using a vendor label, but does not replace Kubernetes scheduling. [HIPIFY coverage entry point](https://rocm.docs.amd.com/projects/HIPIFY/en/latest/), [SCALE API coverage](https://docs.scale-lang.com/stable/), [Kubernetes resource allocation](https://kubernetes.io/docs/concepts/resource-management/dynamic-resource-allocation/)

**Prototype:** Choose ten capabilities, such as integer atomics, one stream/event pattern, and one memory-copy pattern. A worker records probe results with exact software hashes. A submitted job declares requirements. A small controller accepts, rejects with evidence, or selects an explicitly allowed CPU implementation. Demonstrate with two local worker containers; Kubernetes integration can follow.

**Measure:** Avoided failed jobs, false accept/reject rates, revalidation time after upgrades, and submission overhead. Compare declared capability tables against probe-backed decisions.

**Hardware:** CPU workers can genuinely demonstrate the admission protocol and CPU backend capabilities. Simulated AMD/NVIDIA records must be labeled simulated.

**Serious limit:** Passing ten probes does not establish general correctness. Real AMD/NVIDIA support requires running those probes and representative workloads on those devices. Keep decisions three-valued: passed, failed, or untested.

### 4. Recoverable kernel-job runner — strongest link to live-migration experience

**ELI5:** “If a worker disappears, another worker continues from the last completed step without publishing the answer twice.”

**Existing work and gap:** chipStar provides CPU execution, and PoCL provides low-level scheduling and runtime controls. The proposed work sits above that runtime: recovery at explicit job boundaries, durable inputs, and safe result publication. This is a small fault-tolerant executor, not transparent migration of GPU memory or an arbitrary CUDA process. [chipStar CPU example](https://github.com/CHIP-SPV/chipStar/blob/main/docker/docker.md), [PoCL runtime controls](https://portablecl.org/docs/html/using.html)

**Prototype:** Restrict the API to deterministic jobs whose input/output buffers live in a host object store. Use a queue, worker leases, attempt IDs, and atomic commit of a result manifest. A three-stage matrix/image pipeline supplies the workload. Kill workers at copy, compute, and commit points; restart on another local CPU worker. Add an MNIST inference batch only after the small pipeline works.

**Measure:** Lost or duplicate published outputs, recovery time, recomputed work, checkpoint overhead, and completed jobs under repeated failure. Compare restart-the-whole-pipeline with resume-from-completed-stage.

**Hardware:** Two local containers/VMs on one consumer computer suffice. A later GPU worker is optional.

**Serious limit:** It must replay from persisted inputs, not preserve live GPU state. Nondeterministic kernels and external side effects need explicit restrictions. Exactly-once publication requires a transactional/idempotent sink; retries alone cannot guarantee it.

### 5. Warp-assumption counterexample generator — strongest architecture/compiler challenge

**ELI5:** “Find code that only works because it secretly assumes every team has exactly 32 workers.”

**Existing work and gap:** SCALE already offers warp32 emulation, native warp modes, and diagnostics for hardcoded assumptions. Its documentation explicitly says diagnostics cannot catch assumptions hidden in arbitrary arithmetic. The candidate contribution is an executable counterexample for a small pattern family, not another search for the literal `32`. [SCALE warp-size documentation](https://docs.scale-lang.com/stable/manual/library/warpsize/)

**Prototype:** Define a restricted kernel-expression language covering lane ID, integer masks/shifts, array indices, and reductions. Evaluate generated programs/inputs under explicit 32-lane and 64-lane models. When a declared logical result differs, shrink the arithmetic and input into a counterexample. Compare against literal matching and a simple AST checker.

**Measure:** Seeded assumption bugs found, false positives, counterexample size, and exploration cost. Include correct warp-agnostic examples and intentionally warp-specific examples that must be excluded by contract.

**Hardware:** CPU only for bounded model checking. It can be developed directly on an Apple Silicon Mac.

**Serious limit:** The model checks an explicitly defined subset, not arbitrary CUDA, AMD machine semantics, floating-point equivalence, or GPU performance. Native 64-lane behavior still requires suitable hardware to validate. Do not claim the model emulates an entire AMD GPU.

## Practical recommendation

For this team's apparent background, choose **#3** for the closest DevOps/SRE fit, **#1** for a stronger compiler/debugging contribution, or **#4** to reuse VM failure and migration concepts. **#2** and **#5** are more specialized semantics projects.

The CPU path is real: chipStar documents a Docker run without GPU devices and a matrix multiplication example using an OpenCL CPU runtime. However, that example uses an Intel CPU. It does not establish that its prebuilt image runs natively on Apple Silicon; inspecting image architectures or building a compatible stack is a first milestone. [Documented CPU example](https://github.com/CHIP-SPV/chipStar/blob/main/docker/docker.md)

Avoid proposing a universal CUDA-to-Metal/AMD compiler, full PyTorch compatibility, transparent cross-vendor GPU live migration, or a Tensor Core replacement as the base scope. A clear success claim for these proposals is: **a measured improvement in debugging, admission, or recovery for a defined workload/API subset on CPU-backed portability runtimes**. AMD/NVIDIA correctness and performance remain separate device experiments.
