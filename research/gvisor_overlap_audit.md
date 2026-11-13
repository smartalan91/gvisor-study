# gVisor registered-files public overlap audit

Checked 2026-10-22. Refreshed `google/gvisor` master is **734b12546c10a5433385313332c57f659a7c6988**, committed 2026-10-21 17:23:31 UTC. This audit covers public issues, PRs, their visible discussions, selected commit history, and official project guidance. No code was built, changed, or executed and no external message was sent.

## Assessment

**Guest `io_uring` registered files remain a real upstream implementation gap at this revision.** Both amd64 and arm64 syscall tables map `io_uring_register` to `ENOSYS`. This is direct source evidence, stronger than an empty search result. [Pinned syscall tables, amd64 line 378 / arm64 line 696](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/pkg/sentry/syscalls/linux/linux64.go#L378)

**I found no public issue or PR specifically implementing guest registered files, `IOSQE_FIXED_FILE`, or `FILES_UPDATE` in the searches below.** That does not establish that nobody is working on it: unpublished work, differently worded items, forks, and internal development are outside this conclusion. There is existing adjacent work, and the idea itself is explicitly in gVisor's historical plan.

The defensible project claim is: **implement and validate a bounded part of gVisor's missing Linux compatibility**, not invent registered files or finish all of io_uring. Upstream acceptance and reviewer availability remain unconfirmed.

## Exact overlap and nearby work

| Public item | Status and people, checked 2026-10-22 | Relevance |
|---|---|---|
| [#13522: return 0 for `toSubmit=0`](https://github.com/google/gvisor/pull/13522) | Open; author **TristanInSec**; created **2026-06-19**; no assignee, no reviews. Last activity **2026-10-18** is a bot reminder after 120 days without activity, with `stale-pr` label. | Guest io_uring correctness work. Author reports the zero-submission path can surface as `EPERM` to libc. Relevant baseline defect, **not** registration implementation. Do not describe October activity as a recent human update. |
| [#13244: release iouringfs allocations on error](https://github.com/google/gvisor/pull/13244) | Open; author **ibondarenko1**; opened **2026-05-22**; review by **shayonj** May 26; author revised May 27; author requested another review **2026-09-23**. No assignee or milestone. | Guest io_uring resource-lifetime work. Review identifies mount/dentry references and writer accounting after `vfsfd.Init`; revised cleanup uses `vfsfd.DecRef`. Relevant to registration's reference management and error unwinding, but **not** a competing registered-file table. |
| [#14137: defer slow FD destruction with disabled io_uring](https://github.com/google/gvisor/pull/14137), mirrored by [#14271](https://github.com/google/gvisor/pull/14271) | Author **EtiennePerot**; opened **2026-08-15**, merged **2026-08-22**. Mirror by Copybara bot. | This actually calls host `io_uring_register(IORING_REGISTER_FILES)`, but does so for **runsc/gofer host resources**, using a disabled ring for deferred teardown. The PR explicitly distinguishes the gofer from the Sentry. It does **not** implement the guest syscall. |
| [#15818: measure pinring teardown after child setup](https://github.com/google/gvisor/pull/15818), mirror [#15825](https://github.com/google/gvisor/pull/15825) | Author **tamird** / Copybara mirror; both closed; updated **2026-10-15**. | Recent work around host-side pinring. It must not be counted as proof of recent guest registered-files development. |
| [#6199: `io_uring_setup`](https://github.com/google/gvisor/pull/6199) and [#6397: `io_uring_enter`](https://github.com/google/gvisor/pull/6397) | Historical 2021 work by **Skallwar**; #6199 created June 17, closed by author August 31 without merge; assigned **mrahatm**. #6397 was a dependent follow-up. | Review discusses ABI layout and file-lock behavior, including a mention of registration. They are not current registration proposals. The visible closure does not establish a policy against implementing registration. |
| [#8342: disable io_uring by default](https://github.com/google/gvisor/pull/8342) | Merged **2023-01-09**; commit authored by **Rahat Mahmood**. | Rationale is limited, experimental support. This is **not a blanket refusal** to implement more io_uring. It does mean this project targets an experimental subsystem, with weaker deployment impact than a default-enabled feature. |
| [#5503: GSoC proposal](https://github.com/google/gvisor/pull/5503) | Merged **2021-02-10**, authored by **Rahat Mahmood** / exported by Copybara. | Explicitly names fixed files and buffers through `io_uring_register` as second-stage work. Strong historical evidence the proposed direction belongs in the architecture; not evidence of a current owner or promised review. |

The current flag remains `--iouring`, default false, described as test-only and experimental. A successful extension should preserve that distinction rather than claiming production readiness. [Pinned flags.go line 156](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/runsc/config/flags.go#L156)

## Roadmap and maintainer stance

The official [GSoC 2021 proposal](https://gvisor.dev/community/gsoc_2021/) explicitly lists fixed files/buffers through registration in stage two, after basic setup/enter and a few simple operations. It calls the overall project hard and the complete second stage time consuming, while amenable to multiple contributors. This supports a narrow registered-files slice; it does not justify promising complete io_uring in a course project.

The [current roadmap](https://github.com/google/gvisor/blob/734b12546c10a5433385313332c57f659a7c6988/g3doc/roadmap.md) points to GitHub issues as the principal record of work in progress and discusses compatibility, performance, and tests broadly. It does not assign a current registered-files owner or schedule.

I found **no inspected maintainer statement rejecting guest registered-files support**, and no specific registered-files item closed as not planned. This is a bounded finding, not blanket maintainer approval. The visible pace of the two open adjacent PRs makes review latency a material concern. Course success should be measured by a tested implementation and documented behavior, with upstream submission/merge treated separately.

**Important status trap:** gVisor imports work through Copybara. A historical PR can appear closed with `merged_at=null` even when equivalent code landed as an exported commit. For example, [#8130 READV](https://github.com/google/gvisor/pull/8130) is closed, but [commit 60f83d99](https://github.com/google/gvisor/commit/60f83d99ea1df148ea9ed6e1055f8fe28ca25780) implements it in master. “Closed” therefore cannot be translated into “rejected” without examining the commit history and discussion.

## Source-path history

GitHub's commits API for `pkg/sentry/fsimpl/iouringfs` returned 25 entries, fewer than the requested 30, spanning its September 2022 introduction through October 2026. This is path-specific history, not an audit of every repository branch or earlier path.

- **2022-09-10:** [31d8668e](https://github.com/google/gvisor/commit/31d8668e5178c34343f26020748050a0434419dc), Sergey Madaminov, initial iouringfs/setup work.
- **2022-10-31:** [9ae2eea3](https://github.com/google/gvisor/commit/9ae2eea3ba9abbfafcd0fc7fed383946b368d666), Sergey Madaminov, NOP processing.
- **2022-11-10:** [60f83d99](https://github.com/google/gvisor/commit/60f83d99ea1df148ea9ed6e1055f8fe28ca25780), Sergey Madaminov, READV.
- **2022-11/12:** multiple fixes by Rahat Mahmood for mutable shared-ring parameters, pointer access, blocking callers and watchdog behavior. These show that even the existing small implementation has nontrivial concurrency and resource concerns.
- **2023-01-09:** [ef96e932](https://github.com/google/gvisor/commit/ef96e9328ea5bf92aa24875a3c3537b8edf04d81), Rahat Mahmood, default-disable.
- **2023-04-26:** [04450bfb](https://github.com/google/gvisor/commit/04450bfbeb7fc88b0e6ef5b1788081c66c1e1bd8), Ayush Ranjan, align READV's `buf_index` behavior with newer Linux.
- **2024–2026:** returned entries primarily concern shared memory, VFS/credentials, restore plumbing, and build maintenance. The 2026-03-03 commit titled “Internal change” was inspected: its iouringfs diff replaces no-op mapping methods with `memmap.MappableNoTrackMappings`; it is not registration support. Latest path entry, [f999b309](https://github.com/google/gvisor/commit/f999b3090a037d6882a9dbe4ac9efdfcbc7635c0), 2026-10-06, is Gazelle build enforcement.

This history suggests slow expansion of guest-visible io_uring functionality, not an active registration rollout. That is an inference from the public record, not knowledge of Google's internal plans.

## Search coverage and limitations

GitHub REST issue search was run without open/closed filters, so results included both issues and PRs in all states. Each successful query used `per_page=100`; all counts were below 100 and `incomplete_results=false`. Every query below included `repo:google/gvisor`:

| Query term | Results | What it established |
|---|---:|---|
| `io_uring_register` | 1 | Historical #6199 discussion only |
| `IORING_REGISTER_FILES` | 0 | No matching indexed issue/PR text |
| `IORING_REGISTER_FILES_UPDATE` | 0 | No matching indexed issue/PR text |
| `IOSQE_FIXED_FILE` | 0 | No matching indexed issue/PR text |
| `FILES_UPDATE` | 0 | No matching indexed issue/PR text |
| `IOUringRegister` | 0 | No matching indexed issue/PR text |
| `"uring register"` | 1 | Historical #6199 |
| `"registered files"` | 3 | Returned devtmpfs symlink PRs; no direct registration implementation identified |
| `"registered file"` | 9 | Returned GPU/VFS/epoll and other items; no direct registration implementation identified |
| `"fixed files"` | 6 | Returned unrelated filesystem/GPU/test items; no direct registration implementation identified |
| `io_uring in:title` | 13 | Historical implementation plus recent host pinring items |
| `io_uring` | 20 | Broad baseline, host-side work, historical PRs |
| `iouring` | 29 | Revealed #13522 and unrelated logs/config references |
| `"io-uring"` | 24 | Revealed #13244 and #6397 missed by other spellings |

Direct GitHub Discussions searches for [io_uring](https://github.com/google/gvisor/discussions?discussions_q=io_uring) and [iouring](https://github.com/google/gvisor/discussions?discussions_q=iouring) displayed no matching discussions. Site-restricted web searches supplemented the API results, and the primary PR pages/patches were inspected for the key findings above.

Anonymous GitHub API limits were eventually reached; some later core-API calls failed. Available direct GitHub pages, raw source, and patch URLs were used for the important remaining checks. The audit does not enumerate all forks, private branches, internal code review, mailing-list archives, or unindexed discussion text. Empty indexed search results are consequently reported as **no public matching work found**, never as proof that no work exists.

## Project implications

1. Keep the goal to `IORING_REGISTER_FILES`, unregistering, selected update semantics, and fixed-file use by the already-supported READV path; define any excluded variants explicitly.
2. Treat VFS references, concurrent updates, cleanup/error paths and ring lifetime as core implementation work. #13244 is directly useful prior work for ownership mistakes.
3. Separate known baseline defects such as #13522 from new registration regressions. Report any reused patch accurately instead of claiming it as original work.
4. Measure compatibility/correctness first. Resource lookup savings are a hypothesis to measure, not an assured end-to-end speedup.
5. A future public design inquiry should ask about overlap and review willingness, but **none was sent as part of this read-only audit**. A course fork remains valid even if an upstream reviewer is unavailable.
