# Artifact Comparison, ResultDB Gotchas & Supported Identifiers

## `luci artifact compare` Baseline Discovery, Normalization & Flags

When running `luci artifact compare` to isolate failure-unique log line ranges
against recent passing runs:

-   **How Baseline Discovery & Matching Work**: Unless `-passing-result=<NAME>`
    or `-compare-artifact=<NAME>` is provided, `luci artifact compare` queries
    LUCI Analysis (`TestHistory.QueryRecentPasses`, up to `-passes-limit=5`, max
    `25`) for recent passing runs of the same test ID and variant hash, and
    ResultDB's `CompareArtifactLines` RPC fuzzy-matches artifacts on the same
    level by basename (stripping directory prefixes and digits) while
    normalizing numbers, dates, hex/hash tokens, IPs/MACs, URLs, and system
    paths (`/tmp`, `/dev`). Artifacts recorded only on failures or with
    different basenames across runs require `-compare-artifact=<NAME>` to match.
-   **Pagination & Views**: Pass `-n=<RANGES>` (or `-limit=<RANGES>`, default
    `100`) to cap returned ranges, `-view=ranges` for line/byte offsets without
    line text (`-view=content` is default), `-page-token=<TOKEN>` for subsequent
    pages, or `-o=<FILE>` to save output.

--------------------------------------------------------------------------------

## `luci analysis test-history` Name Resolution & Gotchas

-   **Partial Test Name Search (`-test-substring`)**: When the canonical
    `:module!scheme:...` or `<scheme>://...` prefix is unknown (e.g., you only
    have `Suite#Case`, `Suite.Case`, a leaf method name, `tast.<pkg>.<Test>`, or
    a WPT / web test file path), pass `-test-substring="<SUBSTR>"` (up to 512
    bytes; mutually exclusive with `-testid`, structured flags, and positional
    test-ID targets; add `-case-insensitive` when casing is uncertain, though
    0-match exact queries automatically retry case-insensitively once). It
    queries LUCI Analysis's 90-day `test_realms` index
    (`TestHistory.QueryTests`, matching `test_id` or `test_metadata.name`): a
    single match or unambiguous bounded-suffix match (when not truncated at
    1,000 IDs) auto-fetches history (`Resolved: "<query>" -> <canonical_id>`,
    listing up to 3 `Other matching test IDs:` with a `-testid` re-run command
    when sibling/superstring matches exist), whereas 2+ distinct test targets
    print up to 20 ranked canonical Test IDs and a copy-pasteable `Next step:`
    `-testid` command preserving `-subrealm`, `-variant`, `-days`, and `-limit`.
-   **`snake_case` Test-ID Normalization**: Suites whose ResultDB adapter
    normalizes human-readable Mocha `describe`/`it` titles to lowercase
    `snake_case` in `test_id` without populating `test_metadata.name` (e.g.,
    `-project=devtools-frontend`
    `test/e2e/<dir>/<file>.test.ts:<snake_case_describe>:<snake_case_it>`,
    replacing legacy `e2e/<dir>/<file>.test.ts: <Describe>/<it>` IDs) return
    `No matching test IDs found in the last 90 days.` when queried with spaced
    source-code strings:

    ```bash
    # Spaced Mocha title returns 0 matches when test_metadata.name is unpopulated.
    # Search by test file basename or snake_case words instead:
    luci analysis test-history -project=devtools-frontend -test-substring="network-datagrid.test.ts" -days=14
    luci analysis test-history -project=devtools-frontend -testid='test/e2e/network/network-datagrid.test.ts:the_network_tab:can_click_on_checkbox_label_to_toggle_checkbox' -days=14
    ```

-   **Canonical ID Guard vs. Partial `-testid` Fallback**: Prefer
    `-test-substring` over a partial `-testid` when the module prefix is unknown
    so `luci` queries `QueryTests` directly without an extra lookup. Canonical
    test IDs (`:module!scheme:...`, `<scheme>://...`, structured flags, or
    positional URLs) never auto-resolve to superstrings; on 0 verdicts (without
    `-variant`), they only append `"Did you mean one of these test IDs?"` leaf
    suggestions.

--------------------------------------------------------------------------------

## ResultDB Verdict & Legacy Invocation Gotchas

### 1. Masked Expected Failures (`Status: PASSED` Under `TestExpectations`)

Chromium `blink_web_tests` and Web Platform Tests (`run_web_tests.py` /
`wptrunner`) upload failures matched by `TestExpectations` (`[ Failure Pass ]`,
`[ Failure ]`, `[ Crash Pass ]`, or `[ Timeout Pass ]`) with `expected: true`.
ResultDB `statusV2` surfaces expected failures as `Status: PASSED` across
`luci analysis test-history`, `luci verdict get`, and `luci test-result get`.

Before reporting that a suppressed web test genuinely passed (or removing its
`TestExpectations` line), resolve its canonical `-testid` (never run
`luci verdict list -all-statuses` or `-passed` on a full Chromium CI build,
which paginates hundreds of thousands of passing verdicts client-side and times
out), inspect the inline `Test Result Artifacts` table in `luci test-result get`
on the `PASSED` result, and read any diff or crash artifacts:

```bash
# 1. Resolve canonical ID (or construct ://\:blink_web_tests!webtest::<DIR>#<TEST>) and grab result_id:
luci analysis test-history -project=chromium -test-substring="<TEST_FILE>"
luci verdict get -invocationid=build-<BUILD_ID> -testid='://\:blink_web_tests!webtest::<DIR>#<TEST>' [-varianthash=<HASH>]

# 2. Check inline Test Result Artifacts on the PASSED test result (1 or 2 on a genuine pass vs. > 2, typically 5 or 6, on a masked failure):
luci test-result get -invocationid=build-<BUILD_ID> -testid='://\:blink_web_tests!webtest::<DIR>#<TEST>' -resultid=<RESULT_ID>

# 3. Read text_diff / crash_log directly when diff or crash artifacts appear in Test Result Artifacts:
luci artifact get -invocationid=build-<BUILD_ID> -testid='://\:blink_web_tests!webtest::<DIR>#<TEST>' -resultid=<RESULT_ID> -artifactid=text_diff
```

-   **Genuine pass**: Lists only `command`
    (`Test Result Artifacts (1 artifact):`) or `command` and `stderr`
    (`Test Result Artifacts (2 artifacts):`).
-   **Masked expected failure**: Prints `Status: PASSED` with `> 2` inline
    `Test Result Artifacts (<N> artifacts):` (typically `5`–`6` for text/image
    mismatches such as `actual_text`, `expected_text`, `text_diff`,
    `pretty_text_diff`, or `actual_image`, `expected_image`, `image_diff`;
    `[ Crash Pass ]` or `[ Timeout Pass ]` runs can upload fewer than `5`, such
    as `command`, `stderr`, and `crash_log`). Diff and crash artifacts are the
    definitive signal — keep the `TestExpectations` suppression while they are
    present.

### 2. Empty-Variant Suites & Missing `Error:` / `Summary:` Failures

Projects that upload ResultDB verdicts without variant key-value pairs (such as
`devtools-frontend`) collapse all CI and try builders into a single empty
variant (no `builder=` or `os=` key in `luci analysis test-history`, hashed from
an empty `{}` variant definition).

Use `luci verdict get` (1-line `Summary:` preview) and `luci test-result get`
(full multi-line `Summary:` and `-show-metadata`) to inspect the failure, use
Buildbucket to resolve the builder/OS for empty-variant suites, and fall back to
LogDog shard `stdout` only when both `Error:` and `Summary:` are empty (e.g., a
harness crash):

```bash
# 1. Inspect the failing build-<BUILD_ID> verdict/result:
luci verdict get -invocationid=build-<BUILD_ID> -testid='<TEST_ID>'
luci test-result get -invocationid=build-<BUILD_ID> -testid='<TEST_ID>' -resultid=<RESULT_ID>

# 2. Resolve 'Build: <PROJECT>/<BUCKET>/<BUILDER>/<NUMBER>' and match <TASK_ID> to the failed shard step & OS:
luci build get -buildid=<BUILD_ID> -failed-steps

# 3. Only if both Error: and Summary: are empty, read the shard step's LogDog stdout:
luci build log tail -buildid=<BUILD_ID> -step="<FAILED_SHARD_STEP>" -n=200
```

### 3. Legacy Invocation (`build-<BUILD_ID>`) CLI Output

Chromium, DevTools, and ChromeOS Buildbucket builds use legacy
`build-<BUILD_ID>` invocations in ResultDB:

Command | Legacy Invocation (`build-<BUILD_ID>`) Behavior
:--- | :---
`luci invocation get` | Queries `QueryTestResultStatistics` + page 1 (up to `1,000`) of unexpected variants only. Prints `0 tests ran` (with `Inv State` note & `Next steps`) or `[X failed, ...[, more available]] (N total test results)` / `[0 unexpected] (N total test results)`. **Never** breaks out `passed` vs. `skipped` (`[0 unexpected]` cannot distinguish passing from all-skipped). Omits `Test Verdicts:` if the statistics RPC fails with 0 unexpected variants.
`luci work-unit get` | **Unsupported** (legacy invocations do not have work units). Use `luci invocation get` instead.
`luci verdict get` / `luci test-result get` | **Omits** inline hierarchy verdict counts (`FetchHierarchyAggregations` is only supported on root invocations).
`luci artifact list` | Requires `-testid='<TEST>' -resultid=<RESULT>` on legacy `build-<BUILD_ID>` invocations.

--------------------------------------------------------------------------------

## Supported Identifier Formats

All `luci` subcommands (except flag-only `luci build list`) and `luci ids`
accept a positional `"<target>"` argument and automatically extract canonical
IDs from:

-   **Milo & Buildbucket URLs**:
    `https://ci.chromium.org/ui/test-investigate/invocations/<INV>/modules/<MOD>/schemes/<SCHEME>/variants/<HASH>[/coarse/<COARSE>][/fine/<FINE>]/cases/<CASE>`,
    `https://ci.chromium.org/ui/b/<BUILD_ID>`,
    `https://ci.chromium.org/ui/inv/<INV>`,
    `https://luci-milo.appspot.com/...`,
    `https://cr-buildbucket.appspot.com/build/<BUILD_ID>`. Structured
    `test-investigate` URLs auto-reconstruct the canonical flat ResultDB test ID
    `:<MOD>!<SCHEME>:[<COARSE>]:[<FINE>]#<CASE>` (including optional `/coarse/`
    for schemes like `junit`, e.g.,
    `://android_webview/test\:webview_instrumentation_test_apk!junit:org.chromium.android_webview.test:AwLegacyQuirksTest#testTargetDensityDpi`).
    When reusing reconstructed Chromium GN target IDs containing `\:` on
    follow-up commands, pass them **single-quoted**
    (`-testid='://chrome/test\:browser_tests!gtest::Suite#Case'`) so the shell
    does not strip the backslash.
-   **Builder Paths**: `<PROJECT>/<BUCKET>/<BUILDER>/<BUILD_NUMBER>` (e.g.,
    `"chromium/ci/Linux Tests/12345"`), automatically resolved via Buildbucket
    to `Build ID` (`-buildid`) and `Invocation ID`
    (`-invocationid=build-<BUILD_ID>`).
-   **Gerrit CL URLs & Shorthands**: Pass via `-cl` on `luci build list`, or
    positionally on `luci ids` (see below).
-   **LUCI Analysis & Milo Test History URLs / Resource Names**:
    `https://luci-analysis.appspot.com/p/<PROJECT>/rules/<RULE_ID>`,
    `https://luci-milo.appspot.com/ui/tests/p/<PROJECT>/rules/<RULE_ID>`,
    `https://ci.chromium.org/ui/tests/p/<PROJECT>/clusters/<ALG>/<ID>`,
    `https://ci.chromium.org/ui/test/<PROJECT>/<TEST_ID>`,
    `projects/<PROJECT>/rules/<RULE_ID>`,
    `projects/<PROJECT>/clusters/<ALG>/<ID>`.
-   **LUCI Notify Monitoring URLs & Resource Names**:
    `https://ci.chromium.org/ui/monitoring/<ROTATION>[?alerts_tab=group:rotations/<ROTATION>/alertGroups/<ID>]`,
    `https://ci.chromium.org/ui/labs/monitoring/<ROTATION>[/alert-groups/<ID>]`,
    `https://ci.chromium.org/ui/labs/monitoringv2/<ROTATION>`,
    `https://luci-milo.appspot.com/ui/labs/monitoring/<ROTATION>[/alert-groups/<ID>]`,
    `rotations/<ROTATION>`, `rotations/<ROTATION>/alertGroups/<ID>`
    (`luci notify` automatically bridges underscore `Builders` rotation names
    like `chrome_browser_release` with hyphenated `AlertGroups` names like
    `rotations/chrome-browser-release`, and decodes URL-escaped and
    `$!`-delimited Sheriff-o-Matic alert keys).
-   **LogDog Build Step Log URLs**:
    `https://logs.chromium.org/logs/<PROJECT>/buildbucket/<HOST>/<BUILD_ID>/+/u/<STEP>/<LOG>`.
-   **Build & ResultDB IDs / Resource Names**: `build-<digits>`,
    `invocations/.../tests/.../results/...`.

### Gerrit CL Targets and `luci build list` Filters

`luci build list` rejects all positional arguments (`unexpected positional
arguments; use flags -project, -bucket, -builder, -tag, -status, or -cl`), so
every Gerrit CL target on `luci build list` **must** be passed via `-cl` (only
`luci ids "<target>"` accepts Gerrit URLs and host shorthands positionally and
prints the matching `luci build list -cl` command):

-   **Accepted `-cl` Formats**: Full Gerrit review URLs on `*.googlesource.com`
    (including `/#/c/` and `<BASE>..<PS>`), `https://crrev.com/c/<CL>[/<PS>]`,
    shorthand `c/<CL>[/<PS>]`, or bare numeric `-cl=<CL>`.
-   **Host Default & Collisions**: Bare numeric `-cl=<CL>` defaults the Gerrit
    host to `chromium-review.googlesource.com`. Non-Chromium public Gerrit hosts
    require a full URL rather than bare digits. `luci ids` accepts Gerrit URLs
    and `crrev.com/c/...` / `c/` shorthands positionally and ignores bare digits
    to avoid Buildbucket Build ID collisions.
-   **Filter Flags, Coupling & Patchset Fallback**: `-status` accepts
    `scheduled`, `started`, `ended`, `success`, `failure`, `infra_failure`, or
    `canceled` (`failure` excludes `infra_failure`); `-tag`/`-t` accepts
    repeatable `key:value` pairs; `-limit`/`-n` defaults to `10` (raise `-n` or
    pass `-n=0` for up to 10 pages if `Builds (<N>):` hits the cap on 40–80 tryjob CQ CLs);
    `-patchset`/`-ps`
    requires `-cl` (overriding any `/<PS>` in `-cl`, and omitting both probes up
    to 3 preceding patchsets with a `Notice:` when the latest patchset has 0
    builds of any status, stopping at the first patchset with any builds even if
    `-status`/`-builder`/`-tag` matches 0); `-bucket` requires `-project`, and
    `-builder` requires both `-project` and `-bucket` unless `-builder` alone is
    passed as `<PROJECT>[/<BUCKET>[/<BUILDER>]]` (a bare `-builder=<NAME>`
    without `/` is parsed as `<PROJECT>`).
-   **Headless Gerrit `PermissionDenied` / `401` / `403` / `InvalidArgument` / `400` Fallback**:
    If omitting `-patchset` fails to fetch the CL from Gerrit with
    `PermissionDenied`, HTTP `401`/`403`, or `InvalidArgument` / HTTP `400`
    (`User has no Gerrit Account`) on an unregistered headless account, query
    `revisions[current_revision]._number` (stripping Gerrit's leading `)]}'`
    line) from `https://<HOST>/changes/<ID>?o=CURRENT_REVISION` (e.g.,
    `chromium-review.googlesource.com`, not `crrev.com`) and pass
    `-patchset=<N>` (probing `N-1..N-3` if patchset `N` has 0 builds).
