# gVisor research and registered-file I/O

**Updated November 13, 2026 · six-person project · approved by the teacher.**

We study where gVisor is heading, how it supports AI/LLM workloads, and how it
compares with other isolation systems. Our planned implementation adds
registered-file support to its experimental guest `io_uring` interface.

The implementation has one simple invariant: **a registered slot keeps referring
to the same open file even after its original descriptor is closed or reused.**

## Read in this order

| Document | Purpose |
|---|---|
| [Current briefing](research/gvisor_progress_2026-11-13.md) | Architecture, recent progress, AI uses, competitors |
| [Project proposal](gvisor_project_proposal.md) | Scope, demo, and team responsibilities |
| [Validation status](research/gvisor_verification.md) | What is verified and what remains |
| [Implementation guide](implementation/README.md) | Build and run the comparison harness |
| [Semantics](research/gvisor_semantics_audit.md) | Ownership, updates, and test expectations |
| [Source audit](research/gvisor_source_audit.md) / [overlap audit](research/gvisor_overlap_audit.md) | Pinned evidence and related upstream work |

The harness builds for Linux ARM64/AMD64; local ABI checks pass. Native/runsc
tests and the Sentry patch remain pending. See the validation status for details.

Git uses local branch `main`. The first commit preserves the original notes;
[earlier project alternatives](research/archive.md) are historical background.
