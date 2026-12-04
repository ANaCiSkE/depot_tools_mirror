# Chromium CQ, Presubmit, Compilator, Tast & Reviver Triage

Chromium-specific Buildbucket and ResultDB conventions for triaging CQ tryjobs,
presubmit builds, ChromeOS Tast runs, and Test Reviver runs with `luci`.

## 1. Presubmit Builds (`linux-presubmit`, `win-presubmit`, `chromium_presubmit`)

Chromium CQ presubmit builders (`linux-presubmit` and `win-presubmit`, plus the
legacy `chromium_presubmit` builder) run the `chromium_presubmit` recipe. Checks
whose `primary_error_message` exceeds ResultDB Sink's 1,024-byte limit are
rejected during upload, so `luci verdict list` returns 0 failed verdicts even
when presubmit checks fail.

Skip `verdict list` on failed `linux-presubmit`, `win-presubmit`, or
`chromium_presubmit` builds and inspect the failed presubmit step's
`json.output` or `stdout` directly:

```bash
luci build get -buildid=<BUILD_ID> -failed-steps
luci build log get -buildid=<BUILD_ID> -step="<PRESUBMIT_STEP>" -log="json.output"
luci build log tail -buildid=<BUILD_ID> -step="<PRESUBMIT_STEP>" -log=stdout -n=100
```

## 2. Chromium CQ Step Semantics & Compilator Builds

Chromium CQ tryjobs run test suites in staged steps to distinguish CL-induced
regressions from flakes and tip-of-tree breakage:

-   **`with patch`**: Initial execution with the CL applied.
-   **`retry shards with patch`**: Automatic retry of failed shards with the CL
    applied. A test that fails in `with patch` and passes on retry is flaky
    (typically exonerated by CQ).
-   **`without patch`**: Re-runs failing tests at tip-of-tree *without* the CL.
    If a test fails both `with patch` and `without patch`, CQ exonerates it and
    records the decision in the **`(test results summary)`** step.
-   **Newly added tests failing `without patch`**: A test introduced by the CL
    does not exist at tip-of-tree, so its `without patch` run fails or reports
    no matching test. Do **not** treat that as pre-existing tree breakage or
    exoneration; triage the `with patch` / `retry shards with patch` failure
    instead.
-   **Compilator vs. orchestrator builders (`<builder>-compilator`)**: Split CQ
    builders compile on a child `<builder>-compilator` build and run test shards
    on the parent orchestrator build. When compile fails,
    `luci build get -buildid=<PARENT_BUILD_ID> -failed-steps` on the parent
    orchestrator already prints the failed leaf compile step and exact `luci build log`
    command. Omit `-log` to use the built-in fallback (`failure_summary` ->
    `raw_io.output_text[failure_summary]` -> `stdout`), or pass single-quoted
    `-log='raw_io.output_text[failure_summary]'` when needed:

    ```bash
    luci build get -buildid=<PARENT_BUILD_ID> -failed-steps
    luci build log get -buildid=<PARENT_BUILD_ID> -step='<LEAF_COMPILE_STEP>'
    # Optional explicit log stream (e.g., on the parent or child <builder>-compilator build):
    luci build log tail -buildid=<PARENT_OR_COMPILATOR_BUILD_ID> -step='<LEAF_COMPILE_STEP>' -log='raw_io.output_text[failure_summary]' -n=50
    ```

## 3. ChromeOS Tast Child Invocations (`test_runner_gce`)

Parent Chromium/ChromeOS `build-<BUILD_ID>` invocations include child
`test_runner_gce` invocations where individual Tast test results and artifacts
are uploaded.

When `luci verdict list` or `luci verdict get` on `build-<BUILD_ID>` reports a
Tast failure under a child invocation, pass that **child `test_runner_gce`
`-invocationid`** (along with `-testid` and `-resultid`) to
`luci test-result get`, `luci artifact list`, and `luci artifact get` — listing
artifacts on the parent `build-<BUILD_ID>` invocation does not surface child
Tast artifacts:

```bash
luci test-result get -invocationid=<CHILD_TEST_RUNNER_GCE_INV> -testid='<TEST_ID>' -resultid=<RESULT_ID>
luci artifact list -invocationid=<CHILD_TEST_RUNNER_GCE_INV> -testid='<TEST_ID>' -resultid=<RESULT_ID>
```

## 4. Test Reviver (`-variant=bucket:reviver`)

Chromium's Test Reviver executes disabled tests in the `reviver` bucket to track
whether they still fail or can be re-enabled. Filter
`luci analysis test-history` with `-variant=bucket:reviver` to isolate reviver
verdicts from standard CI/try runs:

```bash
luci analysis test-history -project=chromium -testid='<TEST_ID>' -variant=bucket:reviver -days=14
luci build list -project=chromium -bucket=reviver -n=20
```
