# gVisor: direction, AI applications, and competitors

**Checked November 13, 2026.** Reported benchmarks are published results, not ours.

## Big picture

gVisor's **Sentry** implements Linux system calls in userspace and restricts the
host interfaces it can access. It adds a boundary between an application and
host Linux while retaining the container process model. Compatibility and
syscall/I/O overhead are the main tradeoffs.
[Security model](https://gvisor.dev/docs/architecture_guide/security/).

```text
runc:   application → host Linux
gVisor: application → Sentry → restricted host interfaces
VM:     application → guest Linux → virtual devices / VMM → host
```

**Our interpretation:** its direction is affordable isolation for large numbers
of stateful AI-agent environments. The [homepage](https://gvisor.dev/) now
explicitly targets agents.

## Recent progress

| Date in 2026 | Verified development | Significance |
|---|---|---|
| Nov 12 | A 2 GiB Python sandbox resumed in **939 ms from disk** versus 5,106 ms with the older-style configuration; **71 ms with warm page cache**. [Study](https://gvisor.dev/blog/2026/11/12/checkpoint-restore/) | Faster reuse of prepared environments; these are resume times on that setup, not full LLM-request latencies. |
| Nov 11 publication | Latest release: **`release-20261109.0`**, with netgofer UDP, nvproxy, checkpoint cleanup, and overlayfs testing changes. [Release](https://github.com/google/gvisor/releases/tag/release-20261109.0) | Ongoing performance, accelerator, and reliability work. |
| Oct 2 | CNCF donation announced following September acceptance. [Announcement](https://gvisor.dev/blog/2026/10/02/gvisor-cncf/) | Broader governance; repository migration and Incubation were future steps. |
| Sep 17 | systemd support, with mount APIs, cgroups v2, pidfds, and openat2. [Update](https://gvisor.dev/blog/2026/09/17/systemd-in-gvisor/) | Richer environments for development tools. |
| Apr 23 | Tencent reported millions of daily Agentic-RL sandboxes and **74,379** native/runsc comparisons. [Report](https://gvisor.dev/blog/2026/04/23/scaling-agentic-rl-sandboxes-to-the-millions-with-gvisor-at-tencent/) | Production evidence for its CPU code-execution workload. |

## AI/LLM applications

- **Execute generated code:** isolate agent shell commands, builds, tests, and RL
  environments. The model can run elsewhere. Agent Substrate multiplexes sessions
  over warm Kubernetes workers using gVisor or microVMs; it is an orchestration
  layer. [November 10 integration](https://developer.nvidia.com/blog/agent-substrate-advancing-kubernetes-for-agents-at-scale/).
- **Run model workloads:** `nvproxy` translates and forwards selected NVIDIA
  driver operations. It requires compatible drivers and retains exposure to
  allowed GPU-driver calls; it adds no hardware GPU isolation.
  [GPU support](https://gvisor.dev/docs/user_guide/gpu/).
- **Reuse warm GPU state:** checkpointing integrates NVIDIA `cuda-checkpoint`;
  the published GPU integration excludes ARM64.
  [Checkpoint update](https://gvisor.dev/blog/2026/11/12/checkpoint-restore/).
- **Improve compatibility with AI:** Tencent uses LLM-assisted failure triage,
  followed by reviewed fixes. Our correctness oracle remains Linux behavior.
  [Verification workflow](https://gvisor.dev/blog/2026/04/23/scaling-agentic-rl-sandboxes-to-the-millions-with-gvisor-at-tencent/).

## Competitor comparison

| System | Boundary / advantage | Tradeoff |
|---|---|---|
| [runc](https://github.com/opencontainers/runc) | Standard containers; native Linux baseline | Shares host kernel |
| [gVisor](https://gvisor.dev/docs/architecture_guide/security/) | Userspace kernel; container integration and agent-density focus | API gaps and workload-dependent overhead |
| [Kata Containers](https://github.com/kata-containers/kata-containers) | Guest Linux in lightweight VMs; Kubernetes integration | Guest kernel, VMM, and VM resource management |
| [Firecracker](https://github.com/firecracker-microvm/firecracker) | Minimal serverless microVM VMM | Requires integration; PCI hotplug is developer preview, while [GPU work](https://github.com/firecracker-microvm/firecracker/discussions/4845) includes prototypes |
| [Kata + Confidential Containers](https://docs.nvidia.com/confidential-computing/containers/release-notes) | Hardware-backed confidentiality and attestation for supported GPU deployments | Specialized hardware and deployment stack |

Protecting the host from agent code and protecting model/data from an untrusted
host are different goals. Compare systems on the same hardware, workload, cache
state, and limits; measure correctness, useful-work latency, memory, and I/O.

## Next direction and our contribution

The [roadmap](https://gvisor.dev/roadmap/) prioritizes performance, compatibility,
testing, and integration. The checkpoint team is investigating faster state
serialization, better prefetch, shorter pauses, incremental checkpoints, and
shared pages between restored copies—directions, not delivery promises.
[Maintainer outlook](https://gvisor.dev/blog/2026/11/12/checkpoint-restore/).

Our [registered-file contribution](../README.md#implementation-plan) fits the
compatibility goal: preserve file identity across descriptor close/reuse, then
verify behavior against Linux. The [source audit](../implementation/DESIGN.md#existing-implementation)
confirms the gap. It does not establish an LLM speedup or application enablement.
