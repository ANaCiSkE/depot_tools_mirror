# Fallback When LUCI CLI Is Unavailable or Fails

Fall back to `depot_tools` (`luci-auth`, `bb`, `prpc`, `rdb`, `vpython3`) or
the `swarming` skill when:

1.  `luci` is unavailable or fails to execute in the local `depot_tools`
    checkout (e.g., an older/pinned checkout with `DEPOT_TOOLS_UPDATE=0` or an
    unsupported architecture).
2.  `luci` returns `NotFound` (`"anonymous:anonymous" does not have permission`)
    or `PermissionDenied` — verify credentials with `luci-auth info` (and run
    `luci-auth login` if expired).
3.  You need a LUCI or Chromium endpoint outside `luci` CLI's current scope:
    -   **Raw Swarming shard stdout (`chromium-swarm.appspot.com`)**: When
        ResultDB has 0 verdicts because a Swarming shard crashed or timed out
        before uploading results, use the `swarming` skill or `prpc` to fetch
        raw Swarming task stdout.
    -   **Raw `summaryHtml` `<a href>` URLs (Skia Gold / Android instrumentation
        links)**: `luci verdict get` and `luci test-result get` strip HTML tags
        and `href` attributes from `summaryHtml` (leaving only link labels).
        When you need embedded URLs from `summaryHtml`, query raw `summaryHtml`
        via `prpc` (setting `readMask` explicitly because ResultDB's default
        `QueryTestResults` mask excludes `summary_html`) or `rdb query`
        (wrapping `-test` in `.*`). Note that `<SUBSTR>` in both `testIdRegexp`
        and `rdb query -test` is an RE2 regular expression, so escape regex
        metacharacters in test names (such as `.`, `(`, `)`, `[`, `]`, `+`,
        `?`, `$`) as `\.`, `\(`, `\)`, etc.
    -   **Standalone non-step LogDog streams (e.g. Android logcat URLs)**: Use
        `prpc call logs.chromium.org logdog.Logs.Get` (always target
        `logs.chromium.org`, not `luci-logdog.appspot.com`, which returns
        `Unimplemented`).

The `prpc` commands below use POSIX shell quoting (`printf ... | prpc ...`) and
`vpython3` (bundled in `depot_tools` — no `jq` or `base64` binary required). On
Windows `cmd.exe` (which treats single quotes literally), pipe JSON with
`vpython3 -c "import json; print(json.dumps({...}))" | prpc call ...` and use
double quotes for `rdb query -test ".*<SUBSTR>.*"`.

```bash
# 1. Verify depot_tools LUCI authentication:
luci-auth info

# 2. Inspect Buildbucket build status, properties, steps, CL tryjobs, or step logs via 'bb':
bb get "<BUILD_ID_or_PROJECT/BUCKET/BUILDER/BUILD_NUMBER>" -p -steps
bb ls "<PROJECT>/<BUCKET>/<BUILDER>" -n 10 -status failure
bb ls -cl https://chromium-review.googlesource.com/c/chromium/src/+/<CL>/<PATCHSET>
bb log "<BUILD_ID_or_PROJECT/BUCKET/BUILDER/BUILD_NUMBER>" "<STEP_NAME>"

# 3. Query ResultDB (including raw summaryHtml <a href> links via readMask / rdb) or Buildbucket via 'prpc':
#    Note: <SUBSTR> is embedded in an RE2 regex (.*<SUBSTR>.*); escape metacharacters like '.', '(', ')'.
printf '%s\n' '{"invocations": ["invocations/build-<BUILD_ID>"], "predicate": {"status": "UNEXPECTED_MASK"}, "pageSize": 20}' | prpc call results.api.luci.app luci.resultdb.v1.ResultDB.QueryTestVariants
printf '%s\n' '{"invocations": ["invocations/build-<BUILD_ID>"], "predicate": {"expectancy": "VARIANTS_WITH_UNEXPECTED_RESULTS", "testIdRegexp": ".*<SUBSTR>.*"}, "readMask": "testId,statusV2,summaryHtml,duration"}' | prpc call results.api.luci.app luci.resultdb.v1.ResultDB.QueryTestResults
rdb query -u -json -test '.*<SUBSTR>.*' -tr-fields testId,statusV2,summaryHtml,duration build-<BUILD_ID>
printf '%s\n' '{"id": "<BUILD_ID>", "mask": {"fields": "id,status,summaryMarkdown,steps"}}' | prpc call cr-buildbucket.appspot.com buildbucket.v2.Builds.GetBuild

# 4. Fetch raw Swarming shard stdout when a shard died with 0 ResultDB verdicts:
printf '%s\n' '{"task_id": "<TASK_ID>", "offset": 0, "length": 1048576}' | prpc call chromium-swarm.appspot.com swarming.v2.Tasks.GetStdout | vpython3 -c "import base64, json, sys; print(base64.b64decode(json.load(sys.stdin).get('output', '')).decode('utf-8', 'replace'), end='')"

# 5. Fetch a standalone LogDog stream (e.g. Android logcat URL; use logs.chromium.org):
printf '%s\n' '{"project": "<PROJECT>", "path": "<PREFIX>/+/<NAME>", "byteCount": 65536}' | prpc call logs.chromium.org logdog.Logs.Get | vpython3 -c "import base64, json, sys; [print(base64.b64decode(l.get('value', '')).decode('utf-8', 'replace'), end=l.get('delimiter', '')) for g in json.load(sys.stdin).get('logs', []) for l in g.get('text', {}).get('lines', [])]"
```
