# Registered-file comparison harness

**Updated November 13, 2026.** A dependency-free Go fixture for Linux ARM64/AMD64.
The Sentry runtime patch is still pending. [Project status](../README.md#current-status).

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

The patch plan is **owned file table → fixed-file lookup → partial updates**,
using existing VFS references. See the [project plan](../README.md) and
[design and source evidence](DESIGN.md).

## Python agent sandbox with an EROFS root

The team's first round found a cost in NumPy and pandas imports. This follow-up
uses the same Python workload to compare two read-only root filesystems on
gVisor systrap. The control uses Directfs on the extracted container root. The
candidate packs that same root as an uncompressed EROFS image and supplies it to
`runsc` through OCI annotations.

To use the candidate configuration on Linux, build the image from a trusted
root directory with `mkfs.erofs -E noinline_data rootfs.erofs rootfs`. Set
`root.readonly` to `true` and put the EROFS image path in the OCI annotations.

```json
{
  "dev.gvisor.spec.rootfs.type": "erofs",
  "dev.gvisor.spec.rootfs.source": "/absolute/path/to/rootfs.erofs"
}
```

The benchmark keeps the root immutable, uses UID/GID 65534 and `--network=none`,
and supplies no host bind mounts to the guest. It checks the filesystem type,
write denial, identity, and network interface list before timing.
[gVisor filesystem guide](https://gvisor.dev/docs/user_guide/filesystem/#erofs-support)

### December 6 results

Measured on ARM64 OrbStack Linux with gVisor `release-20261130.0` and systrap.
Both variants used the same Python 3.12 fixture, NumPy 2.2.6, pandas 2.2.3 and
one BLAS thread.

| Metric | Directfs median | EROFS median | Change |
|---|---:|---:|---|
| Startup task | 157.8 ms | 156.8 ms | No clear difference |
| Import task, end to end | 696.7 ms | 660.0 ms | 5.3% faster |
| NumPy/pandas import phase in the import task | 508.3 ms | 478.3 ms | 5.9% faster |
| CSV task, end to end | 809.4 ms | 780.8 ms | No clear difference |
| Full task, end to end | 1.588 s | 1.548 s | 2.5% faster |

All 192 measured trials passed. The recorded CSV totals and matrix result
also matched independently computed values. Both variants ran as UID and GID 65534,
exposed only loopback, and rejected writes to the read-only root with
`EROFS`. EROFS is a configuration of the stock runtime. The times describe
this fixture on one ARM64 host with uncontrolled host caching.

The initial full-task attempt timed out on one Directfs invocation after ten
pairs. A separate 24-pair full-task repeat completed. The table uses that
repeat for the full task. The earlier complete startup, import, and CSV
groups supply the other rows.
[Full benchstat output](benchmarks/python_rootfs_benchstat.txt)

### Reproduce the comparison

Run from the project root. Build the Python fixture from its recorded team
revision `bb91150`, then export its filesystem without starting the container.

```sh
rtk proxy mkdir -p implementation/results/python-rootfs-lab
rtk proxy git archive bb91150 ai-llm/image |
  rtk proxy tar -xf - -C implementation/results/python-rootfs-lab
rtk proxy docker build -t cs5412-gvisor-python-rootfs \
  implementation/results/python-rootfs-lab/ai-llm/image
rtk proxy docker create --name cs5412-gvisor-rootfs-export cs5412-gvisor-python-rootfs
rtk proxy docker export -o implementation/results/python-rootfs-lab/rootfs.tar \
  cs5412-gvisor-rootfs-export
rtk proxy docker rm cs5412-gvisor-rootfs-export
rtk proxy docker build -t cs5412-gvisor-rootfs-lab \
  -f implementation/benchmarks/python_rootfs.Dockerfile \
  implementation/results/python-rootfs-lab/ai-llm/image
rtk proxy docker run --pull never --rm --privileged --network none --cpus 2 --memory 3g \
  --volume "$PWD/implementation/benchmarks/python_rootfs.py:/bench.py:ro" \
  --volume "$PWD/implementation/results/python-rootfs-lab:/evidence" \
  cs5412-gvisor-rootfs-lab python3 /bench.py /evidence/rootfs.tar /evidence/repeat
```

The outer Linux test container supplies the privileges needed to launch a nested
runtime and applies the resource limits. The benchmark warms each case once per
filesystem, alternates filesystem order, and records 24 fresh sandboxes per
filesystem and workload. It writes the release and archive digest, each run's
correctness record and timing, and a median/min/max summary. The `runsc run`
timer includes sandbox creation, task execution, and cleanup. Image export and
construction happen before timing. Use `--mode full` with a fresh output
directory to repeat only the full task.
