---
name: luci
description: >-
  Use when triaging Chromium, DevTools, ChromeOS, or Fuchsia CI/CQ builds,
  Gerrit CL tryjobs, gardener rotations/alerts, LUCI Analysis bugs/flakiness,
  or ResultDB test verdicts and artifacts from Milo, LogDog, or Gerrit URLs/IDs.
  Don't use for raw Swarming bot/pool queries (use swarming) or triggering tasks
  (use led).
compatibility: >-
  Requires depot_tools on PATH. The luci CLI is bundled for Linux and macOS
  only (linux-amd64, linux-arm64, mac-amd64, mac-arm64); on Windows, use the
  bb/prpc/rdb fallbacks in references/fallbacks.md.
---

# LUCI & ResultDB Triage

> [!WARNING]
> **Do Not Fetch LUCI URLs via Web / HTTP Tools.** Do not call `curl`, `wget`,
> or browser fetch tools on `ci.chromium.org`, `luci-milo.appspot.com`,
> `cr-buildbucket.appspot.com`, `notify.api.luci.app`,
> `sheriff-o-matic.appspot.com`, `luci-analysis.appspot.com`, or
> `logs.chromium.org`. These UIs are auth-gated SPAs that return empty HTML
> shells; pass supported URLs directly to `luci` (or `-rotation=<ROTATION>` for
> `sheriff-o-matic.appspot.com/<ROTATION>`).

## Scope & Target Formats

-   **Platform support**: `infra/tools/luci/luci` is bundled in `depot_tools`
    for Linux and macOS; on Windows (where it is not currently built or bundled
    in `depot_tools`), use [references/fallbacks.md](references/fallbacks.md).
-   **Auth errors**: Run `luci-auth info` (and `luci-auth login` if needed).
-   **Positional targets**: All subcommands except flag-only `luci build list`
    accept Milo, Buildbucket, LUCI Analysis, LUCI Notify monitoring, or LogDog
    URLs, `<PROJECT>/<BUCKET>/<BUILDER>/<BUILD_NUMBER>` paths,
    `build-<BUILD_ID>`, or `rotations/...` / `projects/.../rules/...` resource
    names positionally after flags and print derived IDs for follow-up commands.
    `luci ids` also accepts Gerrit CL URLs/shorthands (`crrev.com`,
    `chromium-review.googlesource.com`). Run `luci <subcommand> -help` for
    optional flags.

## Command Reference

| Command | Purpose & Canonical Flags |
| --- | --- |
| `luci ids "<TARGET>"` | Extract flags and reconstruct canonical ResultDB `Test ID`s from URLs/IDs. |
| `luci notify builder list` | List CI builder statuses (`"<MONITORING_URL_or_rotations/ROTATION>"`, `-rotation=<ROT>`, or `-builder="<P>[/<B>[/<NAME>]]"`; `-status=FAILURE,INFRA_FAILURE`, `-filter="<AIP160>"`, `-limit=<N>` default `20`, `0` for all). |
| `luci notify alert-group list\|get` | List or inspect gardener alert groups (`"<MONITORING_URL_or_rotations/ROTATION>"` or `-rotation=<ROT>` + `-id=<ID>`; bridges `_`/`-` names and decodes alert keys). |
| `luci analysis failures \| rule get` | Summarize variants/failing invocations or rule metadata (`"<RULE_or_CLUSTER_URL>"`, `-bugid=<ID>`, or `-project=<P> -ruleid=<ID>`; add repeatable `-variant=<K:V>`, e.g. `-variant="bucket:(unset)"`). |
| `luci analysis test-history` | Cross-build pass/flaky/fail stats (`"<TEST_HISTORY_URL>"` or `-project=<P>` with `-testid='<TEST>'`, `-test-substring="<SUBSTR>"` [max 512 B, auto-retries `-case-insensitive`], or structured flags; `-subrealm`, `-variant`, `-days=7`, `-limit`). |
| `luci build list` | Flag-only build/CL search (`-cl="<GERRIT_URL_or_ID>"` or `-project=<P> [-bucket=<B> [-builder="<NAME>"]]` / `-builder="<P>[/<B>[/<NAME>]]"`, `-status`, `-tag`/`-t`). `-limit`/`-n` defaults to `10` (use `-n=100` on CQ CLs, or `-n=0` for up to 10 pages / 10,000 builds). |
| `luci build get` | Build status, summary, and failed steps (`-buildid=<ID>` or URL/path; `-failed-steps`, `-steps`, `-properties`, `-json`). |
| `luci build log list\|head\|tail\|get` | List or read LogDog step logs (`-buildid=<ID> -step='<STEP>' [-log='<LOG>'] [-n=<N>] [-c=<BYTES>] [-o=<FILE>]`). |
| `luci invocation get` | Check `Inv State`, page-1 unexpected counts (up to 1,000), and total test result count (`-invocationid=build-<ID>` or URL). |
| `luci verdict list` | List up to 100 failed/execution-errored verdicts (`<= 9.5 KB`) in UI priority order (`-invocationid=build-<ID>`, `-modulename=<MOD>`, `-filter="<SUBSTR>"`, `-flaky`, `-exonerated`, `-limit=<N>`). |
| `luci verdict get` | Check a test's combined retries, failure reason, exonerations, and inline artifacts (`"<TEST_URL>"` or `-invocationid=build-<ID> -testid='<TEST>' [-varianthash=<HASH>]`). |
| `luci test-result get` | Inspect a single run attempt's stack trace, tags, and inline artifacts (`-invocationid=build-<ID> -testid='<TEST>' -resultid=<RES> [-show-metadata]`). |
| `luci artifact list\|head\|tail\|get\|compare` | List (`-glob="<GLOB>"` or `-filter="<RE2>"`), preview, download (`-output`, `-byte-range`), or diff (`compare`) test-result artifacts against recent passing runs. |

## Triage Workflow & Guardrails

1.  **Start from the entry point**:
    -   Pass URLs/paths positionally on your first command, then reuse the
        derived flags. For `sheriff-o-matic.appspot.com/<ROTATION>` or
        `trees/<ROTATION>`, pass `-rotation=<ROTATION>`.
    -   For Gerrit CL tryjobs, run `luci build list -cl="<GERRIT_URL_or_ID>" -n=100`
        and omit `/<PS>` and `-patchset` by default so WIP/rebased patchsets
        with 0 builds probe up to 3 preceding patchsets (`-status=failure`
        excludes `infra_failure`). For headless `PermissionDenied`/`401`/`403` or
        `InvalidArgument`/`400` errors, see
        [references/artifacts_and_identifiers.md](references/artifacts_and_identifiers.md).
    -   For LUCI Analysis bugs/rules, inspect `Variant Distribution` in
        `analysis failures` and filter with `-variant=<K:V>` before drilling in.
        When an empty-variant project (e.g., `devtools-frontend`) collapses runs
        in `test-history`, resolve builder/OS via `luci build get`.
2.  **Diagnose failed verdicts vs. build/compile failures**:
    -   Run `luci verdict list` (**not** `luci test-result list`, which does not
        exist). Filter with `-modulename` or `-filter` instead of `-all`.
        **Never** run `verdict list -all-statuses` or `-passed` on large
        Chromium `build-...` CI runs (client-side pagination times out); resolve
        `-testid` via `analysis test-history -test-substring` and call
        `verdict get` instead.
    -   When `verdict list` returns 0 failed verdicts on a failed build
        (compile, presubmit, or shard timeout), run
        `luci build get -buildid=<BUILD_ID> -failed-steps` and read step logs
        with `luci build log tail|get`. `-step` matches full hierarchical names
        (`'compilator steps (with patch)|compile (with patch)'`), unique leaf
        names after `|`, or LogDog stream paths. Omitting `-log` prefers
        `failure_summary`, then `raw_io.output_text[failure_summary]`, then
        `stdout`, then the single available log; `build log get` caps stdout at
        `9,500 B` by default (pass `-c=<BYTES>` / `-c=0` or `-o=<FILE>`).
3.  **Inspect retries, empty-error failures & artifacts**:
    -   Always **single-quote** reconstructed ResultDB test IDs (`-testid='<TEST>'`)
        in POSIX shells so `\:` and `!` are preserved literally.
    -   Non-passing `verdict get` and `test-result get` already inline top
        failure artifacts — check them before calling `artifact list`. On legacy
        `build-<BUILD_ID>` invocations, `work-unit get` is unsupported and
        `artifact list` requires `-testid='<TEST>' -resultid=<RESULT>`.
    -   For empty-error failures (`Status: FAILED`, no `Error:`/`Summary:`),
        read shard `stdout` via `build get -failed-steps` + `build log`, or see
        [references/fallbacks.md](references/fallbacks.md) for raw `<a href>`
        links stripped from `summaryHtml`.

## References

-   **Chromium CQ, presubmit, compilators, ChromeOS Tast & Reviver**:
    [references/chromium_cq.md](references/chromium_cq.md).
-   **Artifact compare, `-test-substring` & `snake_case` Mocha IDs, masked
    expected web-test failures, legacy `build-<ID>` invocation output & Gerrit
    `-cl` rules**:
    [references/artifacts_and_identifiers.md](references/artifacts_and_identifiers.md).
-   **Windows (`bb`/`prpc`/`rdb`/`vpython3`), `luci-auth`, raw Swarming shard
    stdout & standalone LogDog streams**:
    [references/fallbacks.md](references/fallbacks.md).
