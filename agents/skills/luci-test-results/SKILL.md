---
name: luci-test-results
description: >-
  Triage Chrome and Chromium test failures, flakes, and test history across CI,
  CQ, and Test Reviver. Use for specific test regressions, grouping failures by
  Swarming task, single-build regex test checks, and cross-builder stability
  (chromium and chrome). For builder status or compile errors, use the 'luci'
  skill.
---

# Chrome LUCI Test Triage

Task-oriented workflow for triaging **test-level** failures, flakes, and test
history in Chromium/Chrome builds.

- **Delegate CLI mechanics to the `luci` skill**: Use the `luci` CLI bundled in
  `depot_tools` (Linux, macOS, and Windows) and refer to the sibling `luci`
  skill (`../luci/SKILL.md` and `../luci/references/`) for full flags, URL
  parsing, auth (`luci-auth info`), and ResultDB/CQ gotchas.
- **Bundled scripts (`scripts/*.py`, relative to this skill directory)**:
  Deprecated in favor of the `luci` CLI (TODO(crbug.com/594483573)); kept for
  two Chromium-specific gaps (`list_failures.py` for Swarming task grouping and
  `check_test.py` for single-build regex / class-wide / brand-new test checks)
  and existing downstream callers. Run any script with `-h` for flags.

## 1. Find CL Builds & Inspect Build Status

Find builds for a Gerrit CL (omit `/<PS>` and `-patchset` by default so
WIP/rebased patchsets with 0 builds automatically probe up to 3 preceding
patchsets):

```bash
luci build list -cl="<CL_NUMBER_OR_GERRIT_URL>" -n=100
```

Inspect a build directly from a Milo/Buildbucket URL, `<PROJECT>/<BUCKET>/<BUILDER>/<NUMBER>`
path, or `-buildid`:

```bash
luci build get -failed-steps "chromium/try/linux-chromeos-rel/2769679"
luci build get -buildid=<BUILD_ID> -failed-steps
```

- `-status=failure` on `luci build list` excludes `infra_failure`; omit
  `-status` when checking a CL for both test and infra failures.
- When a failed build has 0 test verdicts (compile, presubmit, or shard
  timeout), inspect the failed step logs with `luci build log tail|get` (see the
  `luci` skill's `references/chromium_cq.md` for presubmit and compilator
  conventions).

## 2. List Unexpected Test Failures

List unexonerated failed/errored test verdicts in UI priority order:

```bash
luci verdict list -invocationid=build-<BUILD_ID> [-flaky] [-exonerated] [-modulename=<MOD>] [-filter="<SUBSTR>"]
```

- **Shard crashes & `CascadingFailureException` (task-grouped view)**:
  `luci verdict list` prints a flat list without grouping by Swarming task. When
  a build has many failures or `CascadingFailureException`s and you want to
  identify shard crashes and triage the **first** failure per Swarming task, use
  `list_failures.py`:

  ```bash
  vpython3 scripts/list_failures.py \
    --build-id <BUILD_ID> \
    [--ignore-flaky] \
    [--include-exonerated] \
    [--limit <LIMIT>]
  ```

  (Also accepts `--builder "<BUILDER>" --build-number <NUMBER> [--project chromium] [--bucket ci]`. Unlike `luci verdict list`, `list_failures.py` includes flaky verdicts by default and has no output cap — pass `--ignore-flaky` and `--limit` on builds with many failures.)

## 3. Inspect Failure Logs & Artifacts

Inspect combined retries, primary error, exonerations, and inline failure
artifacts before fetching raw logs:

```bash
luci verdict get -invocationid=build-<BUILD_ID> -testid='<TEST_ID>' [-varianthash=<HASH>]
luci test-result get -invocationid=build-<BUILD_ID> -testid='<TEST_ID>' -resultid=<RESULT_ID>
```

> [!IMPORTANT]
> **Single-quote ResultDB test IDs**: Always wrap `-testid='<TEST_ID>'` in
> single quotes in POSIX shells so `\:` and `!` (e.g. `!junit`, `!gtest`) are
> not mangled by shell escaping or history expansion.

- For large/noisy test logs, diff against recent passing runs with
  `luci artifact compare` or inspect specific artifacts with
  `luci artifact list|head|tail|get` (see the `luci` skill).
- If ResultDB has no artifacts (early crash or purged logs), inspect the step
  log via `luci build log tail -buildid=<BUILD_ID> -step='<STEP>'` or `bb log`.

## 4. Check Whether a Specific Test Ran in a Single Build

> [!WARNING]
> **Never** run `luci verdict list -all-statuses` or `-passed` on a full
> Chromium CI build — client-side pagination over hundreds of thousands of
> passing verdicts times out.

- **Existing test**: Resolve the canonical `-testid` with
  `luci analysis test-history -project=chromium -test-substring="<SUBSTR>"`,
  then call `luci verdict get -invocationid=build-<BUILD_ID> -testid='<TEST_ID>'`.
- **Partial regex, whole test class in one call, or brand-new test added on a
  CL** (not yet in LUCI Analysis's 90-day index): Use `check_test.py`, which
  queries `ResultDB.QueryTestResults` with `expectancy: ALL` and `testIdRegexp`
  scoped to that single build:

  ```bash
  vpython3 scripts/check_test.py \
    --build-id <BUILD_ID> \
    --test-regex "<TEST_REGEX>"
  ```

  Returns every matching run (including `PASS`), with `res` resource names
  (usable with `fetch_log.py --res "<RES>"`) and `err`.

## 5. Query Cross-Builder Test History (CI, CQ, Reviver)

Check whether a failure is a fresh trunk regression, a known multi-builder
flake, or isolated to one CL:

```bash
luci analysis test-history -project=chromium \
  (-testid='<TEST_ID>' | -test-substring="<CLASS_OR_METHOD>") \
  [-variant=bucket:ci] \
  [-variant=builder:<BUILDER>] \
  [-days=14] \
  [-limit=10]
```

Chrome-specific filtering conventions:

- **CI vs. CQ trybots**: Pass `-variant=bucket:ci` to evaluate CI stability
  without trybot noise. For CQ trybot history, pass `-subrealm=try` (try
  variants carry no `bucket` key, so `-variant=bucket:try` does not match).
- **Upstream vs. downstream**: Query both `-project=chromium` (upstream) and
  `-project=chrome` (downstream/branded) when triaging Clank or Chrome-branded
  failures.
- **Test Reviver**: Filter with `-variant=bucket:reviver` for all reviver runs,
  or `-variant=reviver_builder:<TARGET_BUILDER>` to isolate the target builder a
  reviver runner stands in for.
- **Skipped-only variants**: `luci analysis test-history` separates
  `skipped-only` variants (e.g., disabled or restricted by `@DisableIf` /
  `@Restriction`); a skipped-only builder does not indicate the test passes
  there.
- **Masked expected failures (`blink_web_tests` / WPT)**: Failures matched by
  `TestExpectations` report `Status: PASSED`. Before treating a suppressed web
  test as passing, inspect its inline artifacts with `luci test-result get`
  (see the `luci` skill's `references/artifacts_and_identifiers.md`).

## 6. Fallbacks & Bundled Scripts

For raw `summaryHtml` `<a href>` links (e.g., Skia Gold / Android
instrumentation links stripped by `luci`), standalone LogDog streams, or
`bb`/`prpc`/`rdb` fallbacks, see the `luci` skill's `references/fallbacks.md`.

Bundled `scripts/` kept for the gaps above and existing downstream callers
(deprecated in favor of the `luci` CLI; TODO(crbug.com/594483573): remove once
remaining callers and gaps migrate): `find_cl_builds.py`, `list_failures.py`,
`check_test.py`, `fetch_log.py`, `test_history.py`, and `luci_client.py`.
