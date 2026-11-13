# Registered-file comparison harness

**Updated November 13, 2026.** A dependency-free Go fixture for Linux ARM64/AMD64.
The Sentry runtime patch is still pending. [Executed checks](../research/gvisor_verification.md).

It checks ordinary READV, registration rollback, sparse slots, fixed reads,
positive offsets/EOF, close/reuse, partial updates, SKIP/removal, and unregister.
The key demo is **register A → reuse its original FD for B → slot zero still reads A**.

## Build and run

From `implementation/`:

```sh
rtk go test -v ./...
rtk proxy env GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -o bin/registered-files-linux-arm64 .
rtk proxy env GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -o bin/registered-files-linux-amd64 .
```

Run the matching binary directly in Linux first; container seccomp can otherwise
hide native io_uring support:

```sh
rtk proxy ./bin/registered-files-linux-arm64 -environment native -expect supported
```

| Environment | Fixture arguments | Expected result |
|---|---|---|
| Native Linux | `-environment native -expect supported` | Full deterministic fixture |
| Original gVisor | `-environment runsc-baseline -expect enosys` | Ordinary read works; registration returns `ENOSYS` |
| Patched gVisor | `-environment runsc-patched -expect supported` | Full deterministic fixture |

For sandbox runs, place the binary at `/registered-files` in an OCI bundle and
set `process.args` to that path plus the appropriate arguments. Use:

```sh
rtk proxy /path/to/runsc --iouring --bundle=/path/to/bundle run fixed-files
```

Use matching rootfs/limits across runs. Output is JSON with case results and a
user-supplied environment label. Exit **0** means the selected expectation passed;
**1** means failure; **77** means skipped. macOS and setup `ENOSYS`/`EPERM`/`EACCES`
skip execution. Pending-request failures exit with a diagnostic; do not count a
missing JSON report as a pass.

## Design and limits

One producer honors SQ indices and drains each CQE. Atomic publication and pinned
buffers protect request lifetime. A five-second completion deadline avoids hanging
the demo; it avoids the baseline's zero-submission wait path.

Partial-update expectations come from Linux v6.12 source and still need a native
run. Current coverage excludes offset `-1`, concurrent stress, leak accounting,
and checkpoint/restore. Local unit tests check ABI layout and bounds only.

The patch plan is deliberately small: **owned file table → fixed-file lookup →
partial updates**, using existing VFS references. See the
[proposal](../gvisor_project_proposal.md), [design rules](../research/gvisor_semantics_audit.md),
and [pinned source audit](../research/gvisor_source_audit.md).
