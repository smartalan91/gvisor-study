# Public overlap: registered-file contribution

**Checked November 13, 2026.** The [pinned source](gvisor_source_audit.md) still
lacks guest registration. No directly matching guest implementation was found in
the public searches below; private work and unindexed branches remain unknown.

| Item | Current public status | Relevance |
|---|---|---|
| [#13244](https://github.com/google/gvisor/pull/13244) | Open; updated Sep 23 | Allocation/error cleanup; useful ownership discussion, not registration |
| [#13522](https://github.com/google/gvisor/pull/13522) | Closed Oct 30; not merged | Zero-submission return fix; the defect remains in the inspected source |
| [#14137](https://github.com/google/gvisor/pull/14137) | Merged Aug 22 | Host-side registered files for deferred teardown, not the guest syscall |
| [#15818](https://github.com/google/gvisor/pull/15818) | Merged Oct 15 | Host pinring teardown measurement |
| [#17029](https://github.com/google/gvisor/pull/17029), [#17559](https://github.com/google/gvisor/pull/17559) | Open | Host FD-parking cleanup; inspected descriptions do not implement guest registration |

Fresh GitHub issue/PR searches included all states, with `repo:google/gvisor`:

| Query | Results |
|---|---:|
| `io_uring_register` | 3: two host-parking PRs and historical setup work |
| `IOSQE_FIXED_FILE` | 0 |
| `"registered files"` | 3: unrelated devtmpfs work |
| `FILES_UPDATE` | 0 |

Each response reported `incomplete_results=false`; all counts fit one page.
[Repeat the search](https://github.com/google/gvisor/issues?q=io_uring_register).
Search absence alone is not proof; syscall-table evidence establishes the gap.

The [GSoC 2021 plan](https://gvisor.dev/community/gsoc_2021/#implement-io_uring)
already proposed fixed files. Our contribution is implementation and validation,
not a new concept. Historical Copybara workflows also mean a closed PR alone
does not prove rejection or absence of equivalent code.

**Our PR:** not opened. No maintainer commitment or upstream acceptance has been
established; course success is a tested, documented implementation.
