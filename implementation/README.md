# Registered-file io_uring contribution: first implementation milestone

Started November 13, 2026. This directory contains the executable comparison
harness for our proposed gVisor contribution. **It does not yet contain a Sentry
runtime patch. No upstream PR has been opened.**

The existing proposal required a native/baseline reproduction before changing the
runtime. The fixture is now written and cross-compiles for Linux arm64 and amd64.
It uses the raw Linux ABI without liburing, cgo, or downloaded Go modules.

## What the fixture exercises

- Ordinary READV as a control, separately from registration.
- Failed initial registration rollback and duplicate registration.
- Fixed-file reads, positive offsets, EOF, invalid indices, and sparse tables.
- Closing the original FD, deliberately reusing that number for another file,
  and checking that the registered slot retains its original open file.
- Partial update counts and table contents after a later replacement fails.
- A first-slot replacement failure that empties the failing slot.
- Update SKIP/removal behavior and unregister/re-register lifecycle.

Expected partial-update behavior comes from the saved Linux v6.12 source audit;
the native run must verify this expectation on the selected reference kernel.
This suite does not test general asynchronous execution, networking, fixed
buffers, offset -1, concurrency, resource-leak counts, or checkpoint/restore.

The single producer honors the SQ index array and uses atomic publication and CQ
consumption. It retains and pins request memory until completion. Completion
polling has a five-second failure deadline and avoids the baseline's unrelated
zero-submission enter defect. It drains each completion before submitting again.

## Build and local checks

From this directory:

```sh
rtk go test -v ./...
rtk proxy env GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -o bin/registered-files-linux-arm64 .
rtk proxy env GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -o bin/registered-files-linux-amd64 .
```

Local tests validate UAPI structure sizes/offsets and mapping bounds. They do not
invoke Linux syscalls. Running the program on macOS prints SKIP and exits 77.

## Native and sandbox runs

Run directly in a Linux VM first; a Docker seccomp filter can block io_uring and
produce an environmental failure rather than evidence about gVisor. Use the
binary matching the VM architecture, for example:

```sh
rtk proxy ./bin/registered-files-linux-arm64 -environment native -expect supported
```

The program emits JSON with case names, outcomes, and the environment label.
Exit status 0 means the selected expectation passed; 1 means failure; 77 means no
kernel-conformance evidence was obtained. `EPERM`, `EACCES`, and `ENOSYS` during
setup are skips. A skip must never be counted as a conformance pass. In baseline
mode, passing means the ordinary read worked and registration returned ENOSYS;
it does not mean registered-file support passed.

Place the same binary in an existing OCI bundle as `/registered-files` and set
its process args to the corresponding label/expectation. Run that bundle with
the unmodified or patched `runsc`, explicitly enabling experimental `--iouring`:

```sh
rtk proxy /path/to/baseline/runsc --iouring --bundle=/path/to/baseline-bundle run fixed-files-baseline
rtk proxy /path/to/patched/runsc --iouring --bundle=/path/to/patched-bundle run fixed-files-patched
```

Baseline bundle args: `["/registered-files", "-environment", "runsc-baseline", "-expect", "enosys"]`.
Patched bundle args: `["/registered-files", "-environment", "runsc-patched", "-expect", "supported"]`.
Keep the Linux VM, rootfs, fixture binary, and resource limits the same.

Record `uname -a`, distribution, filesystem, Go version, exact gVisor commit,
`runsc --version`, flags, binary hash, and raw JSON for each run. The labels are
user-supplied; the program does not independently identify the runtime.

## Runtime patch sequence once the baseline runs

1. Pin a complete source checkout and read its applicable AGENTS.md and
   contribution guidance. Recheck `io_uring_register` and public overlap at that
   revision; the current web source is cached and is not an immutable HEAD pin.
2. Add registration dispatch in `pkg/sentry/syscalls/linux/sys_iouring.go` and
   wire syscall 427 in both architecture tables. Preserve `IOUringEnabled` gating.
3. Add ABI definitions and a bounded, synchronized owned-reference table to
   `iouringfs.FileDescription`. Support initial registration rollback, holes,
   unregister, Linux partial updates, and explicit unsupported-type handling.
4. Allow only the fixed-file flag on READV. Acquire a request reference under the
   table lock; release the lock before I/O or final-reference cleanup. Support
   nonnegative positional offsets without treating -1 as a positional read.
5. Integrate table ownership into ring destruction and stateify save/restore.
   Reject any ring FD to prevent cross-ring cycles. Review socket-reference
   cycles before expanding beyond the proposed regular-file scope.
6. Run native/baseline/patched comparisons, then add VFS lifetime tests with
   controlled removal during a read, concurrent stress, limits, and restore tests.

See [the semantics audit](../research/gvisor_semantics_audit.md) for design
details. This milestone makes the regression cases reviewable; runtime behavior
is still unverified.

## Validation observed in this session

- Darwin arm64, Go 1.27.2.
- `TestLinuxUAPILayouts` and `TestMappingBounds`: passed locally.
- Static Linux arm64 and amd64 binaries: cross-built successfully.
- Native Linux, original runsc, patched runsc: **not executed**.
- Full gVisor checkout/build: unavailable in this session. Terminal GitHub DNS
  fails; shell escalation is disabled; browser automation is unavailable; Docker
  socket access is denied. These limitations do not indicate a project defect.
