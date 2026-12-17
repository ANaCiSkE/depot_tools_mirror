#!/usr/bin/env vpython3
# coding=utf-8
# Copyright 2012 The Chromium Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from io import StringIO
from unittest import mock

import gclient_paths
import gclient_utils
import subprocess2

EXCEPTION = subprocess2.CalledProcessError(
    128, ["cmd"], "cwd", "stdout", "stderr"
)


class TestBase(unittest.TestCase):
    def setUp(self):
        super(TestBase, self).setUp()
        self.file_tree = {}
        self.root = "C:\\" if sys.platform == "win32" else "/"
        # Use unique roots for each test to avoid cache hits from @lru_cache.
        self.root += self._testMethodName
        self.cwd = self.root
        mock.patch("gclient_utils.FileRead", self.read).start()
        mock.patch("os.environ", {}).start()
        mock.patch("os.getcwd", self.getcwd).start()
        mock.patch("os.path.exists", self.exists).start()
        mock.patch("os.path.realpath", side_effect=lambda path: path).start()
        mock.patch("subprocess2.check_output").start()
        mock.patch("sys.platform", "").start()
        mock.patch("sys.stderr", StringIO()).start()
        self.addCleanup(mock.patch.stopall)

    def getcwd(self):
        return self.cwd

    def exists(self, path):
        return path in self.file_tree

    def read(self, path):
        return self.file_tree[path]

    def make_file_tree(self, file_tree):
        self.file_tree = {
            os.path.join(self.root, path): content
            for path, content in file_tree.items()
        }


class FindGclientRootTest(TestBase):
    def testFindGclientRoot(self):
        self.make_file_tree({".gclient": ""})
        self.assertEqual(self.root, gclient_paths.FindGclientRoot(self.root))

    def testGclientRootInParentDir(self):
        self.make_file_tree(
            {
                ".gclient": "",
                ".gclient_entries": 'entries = {"foo/bar": "..."}',
            }
        )
        self.assertEqual(
            self.root,
            gclient_paths.FindGclientRoot(
                os.path.join(self.root, "foo", "bar", "baz")
            ),
        )
        os.path.realpath.assert_not_called()

    def testGclientRootInParentDir_SymlinkedEntryFallback(self):
        self.make_file_tree(
            {
                ".gclient": "",
                ".gclient_entries": 'entries = {"foo": "..."}',
            }
        )
        symlink_entry = os.path.join(self.root, "foo")
        real_entry = os.path.join(self.root, "real_foo")
        with mock.patch(
            "os.path.realpath",
            side_effect=lambda p: real_entry if p == symlink_entry else p,
        ):
            self.assertEqual(
                self.root,
                gclient_paths.FindGclientRoot(
                    os.path.join(self.root, "real_foo", "bar")
                ),
            )

    def testGclientRootInParentDir_SymlinkedSubdir(self) -> None:
        self.make_file_tree(
            {
                ".gclient": "",
                ".gclient_entries": 'entries = {"src": "..."}',
            }
        )
        symlink_out = os.path.join(self.root, "src", "c_icu", "Release")
        external_cache = os.path.join(
            self.root + "_cache", "out_icu", "Release"
        )
        with mock.patch(
            "os.path.realpath",
            side_effect=lambda p: external_cache if p == symlink_out else p,
        ):
            self.assertEqual(
                self.root,
                gclient_paths.FindGclientRoot(symlink_out),
            )

    def testGclientRootInParentDir_NotInGclientEntries(self):
        self.make_file_tree(
            {
                ".gclient": "",
                ".gclient_entries": 'entries = {"foo": "..."}',
            }
        )
        self.assertIsNone(
            gclient_paths.FindGclientRoot(os.path.join(self.root, "bar", "baz"))
        )

    def testGclientRootInParentDir_NoGclientEntriesFile(self):
        self.make_file_tree({".gclient": ""})
        self.assertEqual(
            self.root,
            gclient_paths.FindGclientRoot(
                os.path.join(self.root, "x", "y", "z")
            ),
        )
        self.assertEqual(
            "%s missing, .gclient file in parent directory %s might not be the "
            "file you want to use.\n"
            % (os.path.join(self.root, ".gclient_entries"), self.root),
            sys.stderr.getvalue(),
        )

    def testGclientRootInParentDir_ErrorWhenParsingEntries(self):
        self.make_file_tree({".gclient": "", ".gclient_entries": ":P"})
        with self.assertRaises(Exception):
            gclient_paths.FindGclientRoot(os.path.join(self.root, "foo", "bar"))

    def testRootNotFound(self):
        self.assertIsNone(
            gclient_paths.FindGclientRoot(
                os.path.join(self.root, "x", "y", "z")
            )
        )


class IsPathInGclientEntriesTest(TestBase):
    def testMissingEntriesFileReturnsTrue(self):
        self.make_file_tree({".gclient": ""})
        self.assertTrue(
            gclient_paths._IsPathInGclientEntries(
                self.root, os.path.join(self.root, "third_party", "ninja")
            )
        )

    def testMatchesActiveGitCipdAndGcsEntries(self):
        self.make_file_tree(
            {
                ".gclient": "",
                ".gclient_entries": (
                    "entries = {\n"
                    '  "src/": "https://example.com/src.git",\n'
                    '  "third_party/ninja:infra/3pp/tools/ninja/linux-amd64":'
                    ' "https://cipd.example/ninja",\n'
                    '  "build\\\\config\\\\siso:obj": "gs://bucket/obj",\n'
                    '  "disabled": None,\n'
                    '  "src/third_party/tool_extra":'
                    ' "https://example.com/extra.git",\n'
                    "}\n"
                ),
            }
        )
        self.assertTrue(
            gclient_paths._IsPathInGclientEntries(
                self.root, os.path.join(self.root, "src", "a", "b")
            )
        )
        self.assertTrue(
            gclient_paths._IsPathInGclientEntries(
                self.root,
                os.path.join(self.root, "third_party", "ninja", "ninja"),
            )
        )
        self.assertTrue(
            gclient_paths._IsPathInGclientEntries(
                self.root,
                os.path.join(self.root, "build", "config", "siso", ".sisoenv"),
            )
        )
        self.assertFalse(
            gclient_paths._IsPathInGclientEntries(
                self.root, os.path.join(self.root, "disabled", "ninja")
            )
        )
        self.assertFalse(
            gclient_paths._IsPathInGclientEntries(
                self.root,
                os.path.join(self.root, "third_party", "siso", "siso"),
            )
        )
        self.assertFalse(
            gclient_paths._IsPathInGclientEntries(
                self.root,
                os.path.join(self.root, "src_other", "ninja"),
            )
        )

    def testIgnoresRootEscapingAndInvalidEntries(self):
        abs_entry = os.path.join(self.root, "abs").replace("\\", "\\\\")
        self.make_file_tree(
            {
                ".gclient": "",
                ".gclient_entries": (
                    "entries = {\n"
                    '  ".": "https://example.com/root.git",\n'
                    '  ".:pkg": "https://cipd.example/pkg",\n'
                    '  ":pkg": "https://cipd.example/pkg",\n'
                    '  "..": "https://example.com/up.git",\n'
                    '  "../outside": "https://example.com/out.git",\n'
                    f'  "{abs_entry}": "https://example.com/abs.git",\n'
                    "}\n"
                ),
            }
        )
        self.assertFalse(
            gclient_paths._IsPathInGclientEntries(self.root, self.root)
        )
        self.assertFalse(
            gclient_paths._IsPathInGclientEntries(
                self.root, os.path.join(self.root, "third_party", "ninja")
            )
        )
        self.assertFalse(
            gclient_paths._IsPathInGclientEntries(
                self.root, os.path.join(self.root, "abs", "ninja")
            )
        )
        self.assertFalse(
            gclient_paths._IsPathInGclientEntries(
                self.root,
                os.path.join(os.path.dirname(self.root), "outside", "ninja"),
            )
        )


class GetToolBasePathsTest(TestBase):
    def _summary(self, candidates):
        return [(c.path, c.is_fallback, c.should_warn) for c in candidates]

    def testStandardSrcOrderAndIsAllowed(self):
        self.make_file_tree(
            {
                ".gclient": 'solutions = [{"name": "src"}]',
                ".gclient_entries": (
                    'entries = {"src": "...", "third_party/ok": "..."}'
                ),
            }
        )
        src_dir = os.path.join(self.root, "src")
        candidates = gclient_paths.GetToolBasePaths(src_dir)
        self.assertEqual(
            self._summary(candidates),
            [
                (src_dir, False, False),
                (self.root, True, True),
            ],
        )
        self.assertTrue(
            candidates[0].IsAllowed(os.path.join(src_dir, "any", "tool"))
        )
        self.assertTrue(
            candidates[1].IsAllowed(
                os.path.join(self.root, "third_party", "ok", "tool")
            )
        )
        self.assertFalse(
            candidates[1].IsAllowed(
                os.path.join(self.root, "third_party", "leftover", "tool")
            )
        )

    def testNonSrcAndNestedSolutionOrders(self):
        v8_root = os.path.join(self.root, "ws_v8")
        el_root = os.path.join(self.root, "ws_el")
        self.make_file_tree(
            {
                os.path.join("ws_v8", ".gclient"): (
                    'solutions = [{"name": "v8"}]'
                ),
                os.path.join("ws_el", ".gclient"): (
                    'solutions = [{"name": "src/electron"}]'
                ),
            }
        )
        self.assertEqual(
            self._summary(
                gclient_paths.GetToolBasePaths(os.path.join(v8_root, "v8"))
            ),
            [
                (os.path.join(v8_root, "v8"), False, False),
                (os.path.join(v8_root, "src"), True, True),
                (v8_root, True, True),
            ],
        )
        self.assertEqual(
            self._summary(
                gclient_paths.GetToolBasePaths(
                    os.path.join(el_root, "src", "electron")
                )
            ),
            [
                (os.path.join(el_root, "src", "electron"), False, False),
                (os.path.join(el_root, "src"), True, False),
                (el_root, True, True),
            ],
        )

    def testNormalizesDotAndTrailingSlashSolutions(self):
        dot_root = os.path.join(self.root, "dot")
        slash_root = os.path.join(self.root, "slash")
        self.make_file_tree(
            {
                os.path.join("dot", ".gclient"): 'solutions = [{"name": "."}]',
                os.path.join("slash", ".gclient"): (
                    'solutions = [{"name": "src/"}]'
                ),
            }
        )
        self.assertEqual(
            self._summary(gclient_paths.GetToolBasePaths(dot_root)),
            [
                (dot_root, False, False),
                (os.path.join(dot_root, "src"), True, True),
            ],
        )
        self.assertEqual(
            self._summary(gclient_paths.GetToolBasePaths(slash_root)),
            [
                (os.path.join(slash_root, "src"), False, False),
                (slash_root, True, True),
            ],
        )

    def testFallbackToCwd(self):
        ws = os.path.join(self.root, "ws")
        outside = os.path.join(self.root, "outside")
        self.make_file_tree({os.path.join("ws", ".gclient"): ""})
        subprocess2.check_output.side_effect = EXCEPTION
        self.cwd = os.path.join(ws, "src")

        self.assertEqual(gclient_paths.GetToolBasePaths(outside), [])
        self.assertEqual(
            self._summary(
                gclient_paths.GetToolBasePaths(outside, fallback_to_cwd=True)
            ),
            [
                (os.path.join(ws, "src"), False, False),
                (ws, True, True),
            ],
        )


class GetGClientConfigTest(TestBase):
    def testGetGClientConfig_SpecifiedPath(self):
        self.make_file_tree(
            {
                ".gclient": 'solutions = [{"name": "foo"}]\ntarget_os = ["android"]'
            }
        )
        config = gclient_paths.GetGClientConfig(self.root)
        self.assertEqual(
            config, {"solutions": [{"name": "foo"}], "target_os": ["android"]}
        )

    def testGetGClientConfig_AutoDetectPath(self):
        self.make_file_tree(
            {
                ".gclient": 'solutions = [{"name": "foo"}]',
                ".gclient_entries": 'entries = {"foo": "..."}',
            }
        )
        self.cwd = os.path.join(self.root, "foo", "bar")
        config = gclient_paths.GetGClientConfig()
        self.assertEqual(config, {"solutions": [{"name": "foo"}]})

    def testGetGClientConfig_NotFound(self):
        config = gclient_paths.GetGClientConfig()
        self.assertIsNone(config)


class GetGClientPrimarySolutionNameTest(TestBase):
    def testGetGClientPrimarySolutionName(self):
        self.make_file_tree({".gclient": 'solutions = [{"name": "foo"}]'})
        self.assertEqual(
            "foo", gclient_paths.GetGClientPrimarySolutionName(self.root)
        )

    def testNoSolutionsInGclientFile(self):
        self.make_file_tree({".gclient": ""})
        self.assertIsNone(
            gclient_paths.GetGClientPrimarySolutionName(self.root)
        )


class GetPrimarySolutionPathTest(TestBase):
    def testGetPrimarySolutionPath(self):
        self.make_file_tree({".gclient": 'solutions = [{"name": "foo"}]'})

        self.assertEqual(
            os.path.join(self.root, "foo"),
            gclient_paths.GetPrimarySolutionPath(),
        )

    def testSolutionNameDefaultsToSrc(self):
        self.make_file_tree({".gclient": ""})

        self.assertEqual(
            os.path.join(self.root, "src"),
            gclient_paths.GetPrimarySolutionPath(),
        )

    def testGclientRootNotFound_GitRootHasBuildtools(self):
        self.make_file_tree({os.path.join("foo", "buildtools"): ""})
        self.cwd = os.path.join(self.root, "foo", "bar")
        subprocess2.check_output.return_value = (
            os.path.join(self.root, "foo").replace(os.sep, "/").encode("utf-8")
            + b"\n"
        )

        self.assertEqual(
            os.path.join(self.root, "foo"),
            gclient_paths.GetPrimarySolutionPath(),
        )

    def testGclientRootNotFound_NoBuildtools(self):
        self.cwd = os.path.join(self.root, "foo", "bar")
        subprocess2.check_output.return_value = b"/foo\n"

        self.assertIsNone(gclient_paths.GetPrimarySolutionPath())

    def testGclientRootNotFound_NotInAGitRepo_CurrentDirHasBuildtools(self):
        self.make_file_tree({os.path.join("foo", "bar", "buildtools"): ""})
        self.cwd = os.path.join(self.root, "foo", "bar")
        subprocess2.check_output.side_effect = EXCEPTION

        self.assertEqual(self.cwd, gclient_paths.GetPrimarySolutionPath())

    def testGclientRootNotFound_NotInAGitRepo_NoBuildtools(self):
        self.cwd = os.path.join(self.root, "foo")
        subprocess2.check_output.side_effect = EXCEPTION

        self.assertIsNone(gclient_paths.GetPrimarySolutionPath())

    def testGclientRootNotFound_GitMissing(self) -> None:
        self.cwd = os.path.join(self.root, "foo")
        subprocess2.check_output.side_effect = OSError("No such file: git")

        self.assertIsNone(gclient_paths.GetPrimarySolutionPath())

    def testGclientRootNotFound_CodereviewSettingsOnlyIgnored(self):
        self.make_file_tree({os.path.join("foo", "codereview.settings"): ""})
        self.cwd = os.path.join(self.root, "foo", "bar")
        subprocess2.check_output.return_value = (
            os.path.join(self.root, "foo").replace(os.sep, "/").encode("utf-8")
            + b"\n"
        )

        self.assertIsNone(gclient_paths.GetPrimarySolutionPath())
        subprocess2.check_output.assert_called_once_with(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=self.cwd,
            stderr=subprocess2.DEVNULL,
            shell=False,
        )


class GetChromiumSrcPathTest(TestBase):
    def testPrimarySolutionIsSrc(self):
        self.make_file_tree(
            {".gclient": 'solutions = [{"name": "src"}]', "src": ""}
        )
        self.cwd = os.path.join(self.root, "src", "foo")

        self.assertEqual(
            os.path.join(self.root, "src"), gclient_paths.GetChromiumSrcPath()
        )

    def testPrimarySolutionNestedInSrc(self):
        self.make_file_tree(
            {".gclient": 'solutions = [{"name": "src/foo"}]', "src": ""}
        )
        self.cwd = os.path.join(self.root, "src", "foo")

        self.assertEqual(
            os.path.join(self.root, "src"), gclient_paths.GetChromiumSrcPath()
        )

    def testPrimarySolutionNotInSrc(self):
        self.make_file_tree({".gclient": 'solutions = [{"name": "foo"}]'})
        self.cwd = os.path.join(self.root, "foo")

        self.assertEqual(
            os.path.join(self.root, "foo"), gclient_paths.GetChromiumSrcPath()
        )

    def testPrimarySolutionIsRootWithSrcDir(self):
        self.make_file_tree(
            {".gclient": 'solutions = [{"name": "."}]', "src": ""}
        )
        self.cwd = self.root

        self.assertEqual(
            os.path.join(self.root, "."), gclient_paths.GetChromiumSrcPath()
        )


class GetBuildtoolsPathTest(TestBase):
    def testEnvVarOverride(self):
        os.environ = {"CHROMIUM_BUILDTOOLS_PATH": "foo"}

        self.assertEqual("foo", gclient_paths.GetBuildtoolsPath())

    def testNoSolutionsFound(self):
        self.cwd = os.path.join(self.root, "foo", "bar")
        subprocess2.check_output.side_effect = EXCEPTION

        self.assertIsNone(gclient_paths.GetBuildtoolsPath())

    def testBuildtoolsInSolution(self):
        self.make_file_tree(
            {
                ".gclient": "",
                os.path.join("src", "buildtools"): "",
            }
        )
        self.cwd = os.path.join(self.root, "src", "foo")

        self.assertEqual(
            os.path.join(self.root, "src", "buildtools"),
            gclient_paths.GetBuildtoolsPath(),
        )

    def testBuildtoolsInGclientRoot(self):
        self.make_file_tree(
            {
                ".gclient": 'solutions = [{"name": "src/foo"}]',
                "buildtools": "",
            }
        )
        self.cwd = os.path.join(self.root, "src", "foo")

        self.assertEqual(
            os.path.join(self.root, "buildtools"),
            gclient_paths.GetBuildtoolsPath(),
        )

    def testSrcBuildtoolsInGclientRoot(self):
        self.make_file_tree(
            {
                ".gclient": 'solutions = [{"name": "src/foo"}]',
                os.path.join("src", "buildtools"): "",
            }
        )
        self.cwd = os.path.join(self.root, "src", "foo")

        self.assertEqual(
            os.path.join(self.root, "src", "buildtools"),
            gclient_paths.GetBuildtoolsPath(),
        )

    def testNestedSolutionDoesNotShadowSrcBuildtools(self):
        self.make_file_tree(
            {
                ".gclient": 'solutions = [{"name": "src/foo"}]',
                os.path.join("src", "buildtools"): "",
                os.path.join("src", "foo", "buildtools"): "",
            }
        )
        self.cwd = os.path.join(self.root, "src", "foo")

        self.assertEqual(
            os.path.join(self.root, "src", "buildtools"),
            gclient_paths.GetBuildtoolsPath(),
        )

    def testNoBuildtools(self):
        self.make_file_tree({".gclient": ""})
        self.cwd = os.path.join(self.root, "foo", "bar")

        self.assertIsNone(gclient_paths.GetBuildtoolsPath())


class GetBuildtoolsPlatformBinaryPath(TestBase):
    def testNoBuildtoolsPath(self):
        self.make_file_tree({".gclient": ""})
        self.cwd = os.path.join(self.root, "foo", "bar")
        self.assertIsNone(gclient_paths.GetBuildtoolsPlatformBinaryPath())

    def testWin(self):
        self.make_file_tree({".gclient": "", "buildtools": ""})
        sys.platform = "win"

        self.assertEqual(
            os.path.join(self.root, "buildtools", "win"),
            gclient_paths.GetBuildtoolsPlatformBinaryPath(),
        )

    def testCygwin(self):
        self.make_file_tree({".gclient": "", "buildtools": ""})
        sys.platform = "cygwin"

        self.assertEqual(
            os.path.join(self.root, "buildtools", "win"),
            gclient_paths.GetBuildtoolsPlatformBinaryPath(),
        )

    def testMac(self):
        self.make_file_tree({".gclient": "", "buildtools": ""})
        sys.platform = "darwin"

        self.assertEqual(
            os.path.join(self.root, "buildtools", "mac"),
            gclient_paths.GetBuildtoolsPlatformBinaryPath(),
        )

    def testLinux(self):
        self.make_file_tree({".gclient": "", "buildtools": ""})
        sys.platform = "linux"

        self.assertEqual(
            os.path.join(self.root, "buildtools", "linux64"),
            gclient_paths.GetBuildtoolsPlatformBinaryPath(),
        )

    def testError(self):
        self.make_file_tree({".gclient": "", "buildtools": ""})
        sys.platform = "foo"

        with self.assertRaises(
            gclient_utils.Error, msg="Unknown platform: foo"
        ):
            gclient_paths.GetBuildtoolsPlatformBinaryPath()


class GetExeSuffixTest(TestBase):
    def testGetExeSuffix(self):
        sys.platform = "win"
        self.assertEqual(".exe", gclient_paths.GetExeSuffix())

        sys.platform = "cygwin"
        self.assertEqual(".exe", gclient_paths.GetExeSuffix())

        sys.platform = "foo"
        self.assertEqual("", gclient_paths.GetExeSuffix())


if __name__ == "__main__":
    unittest.main()
