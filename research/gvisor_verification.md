# Validation status

**Updated November 13, 2026.** This is the record of completed checks; plans live
in the [proposal](../gvisor_project_proposal.md) and [semantics note](gvisor_semantics_audit.md).

| Check | Result |
|---|---|
| Teacher approval | Confirmed by user |
| Fresh upstream audit | Relevant files fetched at `f98c31b5b7d2`; guest registration still absent |
| Latest release / public overlap | Refreshed Nov 13; see [briefing](gvisor_progress_2026-11-13.md) and [overlap](gvisor_overlap_audit.md) |
| Local ABI-layout and mapping-bound tests | Passed on Darwin ARM64, Go 1.27.2 |
| Linux ARM64 / AMD64 static builds | Passed |
| Linux ARM64 / AMD64 `go vet` | Passed |
| Native Linux fixture | Not run |
| Full gVisor build / baseline fixture | Not run |
| Sentry runtime patch / patched fixture | Not implemented / not run |
| Concurrency, leak, restore, performance tests | Not run |
| Upstream PR | Not opened |

Source and network access work now. The local Docker daemon is not running;
a usable Linux runtime still needs preparation. Earlier session restrictions
are historical, not a current project blocker.

## Next milestone

1. Prepare Linux, pin the full source tree, and record kernel, architecture,
   filesystem, limits, source SHA, binary hashes, and runtime flags.
2. Run the same fixture natively and in baseline gVisor with `--iouring`.
   Confirm ordinary READV first, then native registration success / baseline `ENOSYS`.
3. Implement the reference table and rerun against patched gVisor before adding
   race/restore experiments.

Count skips separately. Published startup numbers are not our measurements;
cross-compilation is not runtime conformance. No speedup or production LLM
enablement has been demonstrated.
