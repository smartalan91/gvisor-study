# Runtime project comparison: proposals 1, 4, and 8

Researched 2026-10-22. Primary documentation, source, papers, and maintainer discussions were inspected. No implementation was built or benchmarked. Repository head dates indicate the inspected revision, not proof that every feature was recently introduced. The student's M3 Mac with 16 GB RAM can host an ARM64 Linux VM; none of these projects requires a GPU or ML experience.

## Recommendation within these three

| Proposal | What a good student contribution would be | Existing overlap | Main risk | Recommendation |
|---|---|---|---|---|
| **1. Stateful live upgrade** | A cooperative runtime for one real streaming protocol, with buffered-state migration, version conversion, bounded old-process retirement, and adversarial handoff tests | Established-connection inheritance, dynamic state updates, and rollback already exist separately and in research systems | Claiming novelty for established DSU; promising generic TLS/HTTP2 migration | **Best of these three for a visible, finishable systems implementation**, provided the supported protocol is explicit |
| **4. Restore-safe resources** | A restore barrier plus lease fencing and dependency-aware recovery, tested against duplicate clones and partial recovery | CRaC/SnapStart already offer lifecycle hooks; Firecracker already exposes restore signals | Becoming a thin wrapper around existing hooks; difficult correctness across external effects | **Second**, strong SRE fit only with a concrete demonstrated failure existing hooks do not prevent |
| **8. QEMU user-mode ptrace** | A sharply bounded compatibility fix and differential tests, preferably in a receptive emulator project | QEMU still lacks ptrace, but an independent FEX fork now implements a substantial subset | Enormous signal/process/register semantics; QEMU maintainer explicitly opposed implementing it | **Last for this team**; impressive research stretch, poor default recommendation |

This ranking does not assess the other six proposals. A concrete gVisor compatibility gap with a native-versus-sandbox reproducer could be stronger than all three. Difficulty alone is not enough: a project needs an implementation the team can explain and an experiment that isolates its benefit.

## 1. Live upgrade while conversations remain open

**ELI5:** Replace the person answering a phone while keeping the call and the conversation's memory alive.

### What already works

- **Cloudflare tableflip** is not restricted to listening sockets. Its source exposes `AddConn` and `Conn` for established `net.Conn` objects, plus arbitrary file inheritance. Therefore transferring an already-connected TCP file descriptor is **not a new capability**. It does not automatically serialize a server's parser state, buffered application bytes, or version-specific objects. Inspected head: `64983fb2d863b805bc6ddd0d1163b08c6e627a86`, 2024-09-20. [Pinned implementation](https://github.com/cloudflare/tableflip/blob/64983fb2d863b805bc6ddd0d1163b08c6e627a86/fds.go#L303)
- **Pingora** has maintained graceful upgrades: new processes inherit listening sockets; old processes drain their existing work. Its documented guarantee covers requests finishing inside the grace period. That is different from moving a long-lived active conversation into new code and retiring the old code promptly. Inspected head: `623e163dfab9685c4a49bab08ed78838dd366ba6`, 2026-10-19. [Pinned upgrade documentation](https://github.com/cloudflare/pingora/blob/623e163dfab9685c4a49bab08ed78838dd366ba6/docs/user_guide/graceful.md)
- **Kitsune, OOPSLA 2012**, already supports cooperative dynamic updates of C programs and programmer-directed state transformations. Its available implementation is `kitsune-dsu/kitsune-core`, not `kitsune-dsu/kitsune`. Head `6393a0c148976c910df313bda4b578e7c240a6d2` is dated 2015-09-11; its README warns newer OCaml versions can hang the old transformation tool. This is useful prior art, not an easy modern dependency. [Paper](https://www.cs.umd.edu/~mwh/papers/kitsune.pdf), [verified implementation](https://github.com/kitsune-dsu/kitsune-core)
- **Mutable Checkpoint-Restart, Middleware 2014**, already transfers server state, including open connections, between versions. It also describes aborting a failed new instance and resuming the checkpointed old instance. Its evaluations include Apache, nginx, OpenSSH and vsftpd. Thus even “state transfer plus rollback” is established research, not an untouched idea. The paper was verified; a maintained public MCR implementation was not established in this review. [Primary paper](https://download.vusec.net/papers/middleware-2014.pdf)

### A defensible implementation

Build a Go or Rust cooperative upgrade runtime for a framed TCP subscription/chat server, or a carefully limited WebSocket implementation. Define the supported state explicitly: partially received frames, pending output, authenticated session, subscription positions, and protocol version. Use an upgrade coordinator with prepare, quiesce, transfer, validate, and commit stages. Reuse file-descriptor transfer rather than counting it as the contribution. Export application state through a versioned schema and make exactly one worker own reads/writes at a time.

Keep the old worker suspended until validation succeeds. **Rollback after the new worker has produced external effects is a separate problem:** a duplicated socket does not restore bytes already consumed or undo a message already sent. Guarantee rollback before commit; any post-commit recovery requires an operation log, idempotency, or a protocol explicitly designed for replay. This limitation must appear in the project contract.

Compare ordinary restart, graceful draining, and stateful handoff. Test fragmented frames, blocked writes, many idle connections, upgrade-version mismatch, and crashes at every handoff stage. Measure disconnects, missing/duplicate messages, maximum pause, old-version lifetime, and memory cost. TLS state is additional userspace state; terminate TLS outside the experimental process or exclude it initially. Arbitrary HTTP/2, QUIC and arbitrary native processes are too broad.

**Pros:** fits serving/SRE experience, vivid demo, ordinary ARM Linux VM, genuine concurrency and state-transfer work. **Cons:** low conceptual novelty; substantial overlap with mature systems; success depends on a precise cooperative boundary. Best presented as a modern scoped implementation and correctness evaluation, not the first general solution.

## 4. Snapshot-safe identity, connections, and leases

**ELI5:** A copied sleeping worker wakes up believing its old ID, keys, and job ownership are still valid. Make it prove those things again before working.

### What already works

- **Firecracker** always enables VMGenID on x86 and AArch64; the guest kernel can reseed its RNG after a restore. It now also documents VMClock's userspace-visible `vm_generation_counter`, changed before vCPUs resume, with mmap/poll support. The document explicitly says the relevant guest support merged in **Linux 7.0**, with specified Amazon Linux backports. Do not assume an arbitrary Linux image has it. Cached application identities and resources still require application cooperation. Inspected head: `6ec271414300fb8f0ff1ff79ad321bb7467d072f`, 2026-10-21. [Pinned snapshot documentation](https://github.com/firecracker-microvm/firecracker/blob/6ec271414300fb8f0ff1ff79ad321bb7467d072f/docs/snapshotting/snapshot-support.md#L609)
- **CRaC** already supplies `beforeCheckpoint` and `afterRestore` callbacks and documents releasing/recreating resources and blocking concurrent access during the transition. This directly covers a generic “restore hook that reconnects a pool.” OpenJDK CRaC is active: inspected head `cc1269e1570491711cc8d88533d73fc172beb1ca`, 2026-10-21. [Lifecycle practices and implementation examples](https://crac.org/reference/best-practices/)
- **AWS Lambda SnapStart** already documents repairing cached uniqueness with restore hooks and provides a Java scanning tool for suspect uniqueness assumptions. Reseeding the kernel alone does not clear previously buffered random bytes or regenerate cached IDs. Therefore “detect restore then regenerate IDs” is already a production concern with implementations. [Official uniqueness guidance](https://docs.aws.amazon.com/lambda/latest/dg/snapstart-uniqueness.html)
- **ARM feasibility:** CRaC-enabled Linux/Arm64 runtimes exist. The macOS development builds exercise callbacks but do not create actual checkpoint images. Use a Linux VM for real restoration experiments. [Supported runtimes](https://crac.org/use/crac-runtime/)

### A defensible implementation

Choose a concrete failure: two clones restore the same supposedly exclusive lease, or a process restores after its external credentials/lease have expired. Implement a restore barrier around all participating resources: acquire a fresh identity, refresh credentials, establish connections, reacquire ownership, then expose readiness. Express and test dependencies; for example, new credentials must precede reconnecting a protected service.

The stronger contribution is **fenced external ownership**, not another hook API. An external authority issues a monotonically increasing ownership token, and the resource receiving writes rejects older tokens. A restored local clock or cached token cannot prove current ownership. A toy server that merely trusts the restored worker would invalidate the safety claim. Restrict guarantees to resources routed through the library; arbitrary application state cannot be repaired automatically.

A practical first implementation can extend CRaC with an explicit resource state machine, a small lease authority, and a fenced storage service. This avoids making nested KVM setup the project. A native C/Rust library using VMClock is a more ambitious VM-focused variant, but requires a compatible VMM/guest and cooperation at the resource boundary. Firecracker requires Linux/KVM; verify nested virtualization support before selecting that path on macOS.

Compare manual restore hooks against the coordinated implementation, not merely against doing nothing. Restore two or more clones, expire leases while asleep, rotate credentials, delay dependencies, and crash halfway through repair. Measure stale writes accepted, duplicate IDs, time until safe readiness, and steady-state access overhead. A failed repair should stop the worker from serving, not silently continue with old ownership.

**Pros:** strong SRE relevance, fault experiments work on a laptop, clear correctness outcomes. **Cons:** hooks/gating are already established; ownership fencing is also established distributed-systems practice. The project's value must come from a specific integration gap, implementation, and systematic experiment—not an unsupported claim of a new general restore solution.

## 8. QEMU user-mode ptrace compatibility

**ELI5:** A translator runs an Intel program on an ARM machine, but the Intel debugging tool asks questions the translator cannot answer. Teach the translator a small, precise set of those answers.

### Current implementations and constraints

- **QEMU's current manual** still states that guest `strace` cannot work because user-mode emulation has not implemented `ptrace`. QEMU already has `QEMU_STRACE` and a GDB remote stub, including attach-after-start behavior. Those are useful debugging alternatives but not guest Linux ptrace compatibility. [Current official manual](https://www.qemu.org/docs/master/user/main.html)
- **Upstream acceptance is a serious issue:** Richard Henderson's 2025-07-29 cleanup patch states that ptrace is something QEMU will never implement for linux-user. This is a maintainer statement in that discussion, not a prediction that no fork can implement it. It makes “we will upstream ptrace to QEMU” an especially weak commitment. [Primary mailing-list patch](https://lists.gnu.org/archive/html/qemu-devel/2025-07/msg06524.html)
- **FEX upstream** is actively maintained for x86/x86-64 execution on ARM64 Linux. At inspected head `3b7daa5e8dc004f6e9cec3a877f3f3f1ddd6ce11`, 2026-10-21, its generic syscall code still logs unsupported `CLONE_PTRACE`. That line alone is not proof that every ptrace operation is absent, but it reinforces that process-tracing semantics need careful per-operation inspection. [Pinned upstream code](https://github.com/FEX-Emu/FEX/blob/3b7daa5e8dc004f6e9cec3a877f3f3f1ddd6ce11/Source/Tools/LinuxEmulation/LinuxSyscalls/Syscalls.cpp#L705)
- **A current independent FEX fork already implements substantial ptrace functionality.** Branch `eac-2610` is based on FEX-2610 and includes x86-64 tracer/tracee emulation, debug registers, register sets, signal fixes, and regression tests. Inspected fork head `938eedfcd79eb00e86561fbdf4933770766f0ba9`, 2026-10-20. Its README explicitly says it does not submit patches upstream itself; this is not an official FEX feature or a general compatibility guarantee. Its game-specific motivation is unnecessary for a course project; use the standalone process-tracing tests. [Pinned implementation and patch inventory](https://github.com/StonkGuy/FEX/blob/938eedfcd79eb00e86561fbdf4933770766f0ba9/EAC-README.md)

### A defensible implementation

Do not propose “make all of strace/gdb work” as the minimum deliverable. First pin an emulator revision and reproduce one missing ptrace behavior using tiny tracer/tracee programs. Prefer a gap in a receptive implementation, including a carefully reviewed improvement to existing FEX work, over assuming QEMU will accept a subsystem its maintainer has rejected.

A possible narrow contract is x86-64 Linux tracer and one single-threaded tracee on ARM64, supporting one clearly delimited combination of trace requests, wait events, and signals. Even that entails virtual guest registers, process lifecycle, stop/restart sequencing, memory accesses, and distinguishing host events from guest-visible events. Existing fork code is prior art and potentially a baseline, not the team's original contribution.

Use a native x86 Linux machine as the oracle when available; compare normalized event sequences and register values, not just whether a program exits. An x86 full-system VM is a slower fallback, but it adds another emulator to the validation chain. Measure conformance cases, existing tests preserved, overhead, and unsupported cases. An ARM Linux VM on the M3 suffices for non-graphics execution; the 16 GB host constrains build parallelism and VM size rather than requiring dedicated hardware.

**Pros:** deepest emulator implementation, close in spirit to extending hardware/software compatibility, excellent demonstration if it works. **Cons:** highest semantic and maintenance risk, weak QEMU upstream fit, broad prior overlap in the new fork, and a narrow successful subset may still not run real tracing tools. Recommend only if a teammate already wants to own emulator internals and a specific failing test is identified.

## Corrections to the earlier recommendation

1. Established TCP FD transfer is already in tableflip; active state transfer and rollback also have substantial DSU prior art.
2. Restore notifications and lifecycle hooks are already available, including Firecracker VMClock and CRaC. The useful work is a concrete uncovered correctness issue, not reintroducing those APIs.
3. QEMU ptrace is technically missing but is not necessarily a welcome upstream extension. A current FEX fork substantially overlaps the proposal.
4. None of these findings makes the topics invalid coursework. They change how the contribution must be described and which risks the team would accept.
