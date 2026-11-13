# gVisor: the big picture and current progress

Checked November 13, 2026. Primary sources are linked beside the claims. Published
benchmarks below are others' results, not our measurements.

## The central idea

gVisor puts a Linux-compatible **application kernel**, the Sentry, between a
containerized program and the host. It implements application system calls in
userspace and restricts the host interfaces the Sentry can use. This adds a
security boundary while retaining the container process model. It trades some
compatibility and syscall/I/O performance for reduced exposure to host-kernel
bugs. It does not require a separate guest Linux kernel.
[Architecture and security model](https://gvisor.dev/docs/architecture_guide/security/).

```text
Ordinary container: application → host Linux kernel
gVisor:            application → Sentry → restricted host interfaces
VM container:      application → guest Linux → virtual devices / VMM → host
```

**Our interpretation:** gVisor is becoming infrastructure for large numbers of
short-lived, stateful, potentially hostile AI execution environments. The goal
is to make isolation affordable enough to use for every agent session. Its
[current homepage](https://gvisor.dev/) explicitly emphasizes agent workloads.

## What has actually progressed

| Date | Evidence | Why it matters |
|---|---|---|
| **Nov 12, 2026** | Checkpoint/restore update: a 2 GiB Python sandbox resumed in **939 ms from disk**, versus 5,106 ms with the older-style configuration; **71 ms from a warm page cache**. | Reuse prepared environments and reclaim idle agent resources. These are application-resume times on the authors' setup, not complete LLM-request latencies. |
| **Nov 11 publication; Nov 9 release tag** | Latest listed release: **`release-20261109.0`**. Changes include netgofer UDP support, checkpoint error cleanup, nvproxy fixes, and overlayfs tests. | Active work combines networking, accelerators, reliability, and compatibility. |
| **Oct 2, 2026** | CNCF donation announced, following September application acceptance; governance/infrastructure transition described. | Broader maintainership and adoption. Repository migration and Incubation were future steps in that announcement. |
| **Sep 17, 2026** | systemd support announced, including new mount APIs, cgroups v2, pidfds, and openat2. | Richer Linux environments for real development tools. |
| **Apr 23, 2026** | Tencent reported millions of daily Agentic-RL sandboxes and **74,379** native/runsc comparisons. | Concrete production evidence for CPU code-execution workloads, within Tencent's tested environment. |

Sources: [checkpoint/restore](https://gvisor.dev/blog/2026/11/12/checkpoint-restore/),
[latest release](https://github.com/google/gvisor/releases/tag/release-20261109.0),
[CNCF transition](https://gvisor.dev/blog/2026/10/02/gvisor-cncf/),
[systemd](https://gvisor.dev/blog/2026/09/17/systemd-in-gvisor/),
[Tencent](https://gvisor.dev/blog/2026/04/23/scaling-agentic-rl-sandboxes-to-the-millions-with-gvisor-at-tencent/).

## AI/LLM applications: three distinct uses

**1. Run the code an LLM produces.** A coding agent edits repositories, invokes
shell commands, and runs tests inside an isolated environment. The LLM itself
can run elsewhere. Agent Substrate maps many persistent agent sessions onto warm
Kubernetes workers, saving idle sessions and restoring them when needed; it can
use gVisor or microVM backends. It is an orchestration layer, not a competing
kernel. [NVIDIA's November 10 integration report](https://developer.nvidia.com/blog/agent-substrate-advancing-kubernetes-for-agents-at-scale/).

**2. Run GPU model workloads inside the sandbox.** `nvproxy` forwards selected
NVIDIA driver operations with address/FD translation. GPU/driver versions and
supported operations matter. This retains host GPU-driver exposure for allowed
calls; it does not provide extra hardware isolation or protect against all GPU
driver flaws. [GPU support and security](https://gvisor.dev/docs/user_guide/gpu/).

GPU checkpointing now integrates NVIDIA `cuda-checkpoint`. It can preserve
accelerator state as part of a warm environment; the published integration
currently excludes ARM64. This is separate from merely running CUDA.
[Checkpoint/restore update](https://gvisor.dev/blog/2026/11/12/checkpoint-restore/).

**3. Use AI to improve gVisor.** Tencent describes LLM-assisted triage of native
versus sandbox failures, followed by reviewed fixes. This connects directly to
our differential-testing method without making an LLM our correctness oracle.
[Tencent verification pipeline](https://gvisor.dev/blog/2026/04/23/scaling-agentic-rl-sandboxes-to-the-millions-with-gvisor-at-tencent/).

## Competitors: compare the boundary and workload

| Approach | Isolation mechanism | Relevant advantage | Main tradeoff |
|---|---|---|---|
| **runc** | Standard OS containers sharing host Linux | Native Linux API baseline and direct ecosystem compatibility | No additional application-kernel/VM boundary. [Project](https://github.com/opencontainers/runc) |
| **gVisor** | Userspace application kernel | Container integration; state owned by Sentry; high-density agent focus | Reimplemented API can expose compatibility gaps and workload-dependent overhead. [Security model](https://gvisor.dev/docs/architecture_guide/security/) |
| **Kata Containers** | Containers inside lightweight VMs | Guest Linux plus virtualization boundary; Kubernetes integration | Guest kernel, VMM, and VM resource management. [Architecture](https://github.com/kata-containers/kata-containers) |
| **Firecracker** | Minimal microVM VMM | Purpose-built serverless VM isolation | Needs an integration/control layer. Current README marks PCI device hotplug as developer preview; GPU discussions include prototypes, not blanket production support. [Capabilities](https://github.com/firecracker-microvm/firecracker), [GPU work](https://github.com/firecracker-microvm/firecracker/discussions/4845) |
| **Kata + Confidential Containers** | Hardware-backed confidential VM, with supported confidential GPUs | Protect model/data from an untrusted infrastructure operator using attestation | Specialized hardware and a validated deployment stack. [NVIDIA release notes](https://docs.nvidia.com/confidential-computing/containers/release-notes) |

**Selection rule:** distinguish protecting a host from untrusted agent code from
protecting model weights and data from an untrusted host. Those are different
threat models. Do not rank these systems with unrelated vendors' startup numbers.
For a fair experiment, hold hardware, workload, images, cache state, and limits
constant; measure correctness, resume-to-useful-work latency, memory, and I/O.

## Where it is heading

The official roadmap centers on performance, compatibility, testing/tooling, and
integration, with issues as the work-in-flight record.
[Roadmap](https://gvisor.dev/roadmap/).

The November checkpoint post names faster state serialization, better background
prefetch, shorter save pauses, incremental checkpoints, and shared memory across
restored copies as future investigations. These are directions, not delivery
promises. Together with warm workers, they target the cost of keeping many
stateful environments ready.
[Maintainers' next steps](https://gvisor.dev/blog/2026/11/12/checkpoint-restore/).

## Our contribution: make one Linux behavior work correctly

**Problem:** the source previously audited at
`734b12546c10a5433385313332c57f659a7c6988` does not implement guest
`io_uring_register`. Current cached source still shows the limited READV path,
but a fresh immutable checkout and overlap review remain necessary before a
patch. [Saved audit](gvisor_source_audit.md),
[currently accessible source](https://raw.githubusercontent.com/google/gvisor/master/pkg/sentry/fsimpl/iouringfs/iouringfs.go).

**Explainable design:** a ring owns a numbered table of references to open files.
Register acquires ownership; fixed-file READV temporarily acquires the selected
reference; update/unregister/destruction release ownership. Protect table lookup
and mutation with a lock, then release that lock before performing I/O. Preserve
Linux partial-update behavior. [Detailed semantics](gvisor_semantics_audit.md).

**Demo:** register file A → close its original FD → reuse that FD for file B →
read registered slot zero → still get A. This demonstrates file lifetime and
identity in one short sequence.

This is a **Linux compatibility contribution** supporting the broader sandbox
platform. We have not established that it enables a particular LLM server,
accelerates inference, or adds parallel I/O execution.

**Progress today:** the [raw-syscall comparison harness](../implementation/README.md)
is written, its local ABI checks pass, and Linux ARM64/AMD64 builds succeed.
Native/runsc execution and the Sentry patch remain pending source/runtime access.

Suggested presentation: architecture → AI use cases → recent evidence → competitor
tradeoffs → the registered-file example and measured implementation progress.
