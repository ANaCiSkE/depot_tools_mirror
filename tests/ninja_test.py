#!/usr/bin/env vpython3
# Copyright 2026 The Chromium Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.

import io
import os
import sys
import unittest
from unittest import mock

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

import gclient_paths  # noqa: E402
import ninja  # noqa: E402
from testing_support import trial_dir  # noqa: E402


def write_file(path, content=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def write_ninja(base_dir):
    path = os.path.join(
        base_dir,
        "third_party",
        "ninja",
        "ninja" + gclient_paths.GetExeSuffix(),
    )
    write_file(path, "")
    return path


class NinjaTest(trial_dir.TestCase):
    def setUp(self):
        super().setUp()
        self.previous_dir = os.getcwd()
        os.chdir(self.root_dir)
        gclient_paths.FindGclientRoot.cache_clear()
        gclient_paths._GetGClientEntryDirs.cache_clear()
        gclient_paths._GetGClientConfigInner.cache_clear()
        gclient_paths._GetPrimarySolutionPathInternal.cache_clear()
        gclient_paths._GetBuildtoolsPathInternal.cache_clear()
        gclient_paths._GetGClientSolutions.cache_clear()

    def tearDown(self):
        os.chdir(self.previous_dir)
        super().tearDown()

    def test_prefers_primary_solution_over_gclient_root(self):
        src_dir = os.path.join(self.root_dir, "src")
        out_dir = os.path.join(src_dir, "out", "Default")
        os.makedirs(out_dir)
        write_file(os.path.join(self.root_dir, ".gclient"), "")
        write_file(
            os.path.join(self.root_dir, ".gclient_entries"),
            "entries = {'src': '...'}\n",
        )
        src_ninja = write_ninja(src_dir)
        write_ninja(self.root_dir)
        os.chdir(src_dir)

        with (
            mock.patch("caffeinate.call", return_value=0) as mock_call,
            mock.patch("sys.stderr", new_callable=io.StringIO) as mock_stderr,
        ):
            rc = ninja.main(["ninja.py", "-C", "out/Default"])

        self.assertEqual(rc, 0)
        mock_call.assert_called_once_with([src_ninja, "-C", "out/Default"])
        self.assertEqual(mock_stderr.getvalue(), "")

    def test_prefers_non_src_primary_solution(self):
        v8_dir = os.path.join(self.root_dir, "v8")
        src_dir = os.path.join(self.root_dir, "src")
        os.makedirs(os.path.join(v8_dir, "out", "Default"))
        write_file(
            os.path.join(self.root_dir, ".gclient"),
            'solutions = [{"name": "v8"}]\n',
        )
        write_file(
            os.path.join(self.root_dir, ".gclient_entries"),
            "entries = {'v8': '...'}\n",
        )
        v8_ninja = write_ninja(v8_dir)
        write_ninja(src_dir)
        write_ninja(self.root_dir)
        os.chdir(v8_dir)

        with (
            mock.patch("caffeinate.call", return_value=0) as mock_call,
            mock.patch("sys.stderr", new_callable=io.StringIO) as mock_stderr,
        ):
            rc = ninja.main(["ninja.py", "-C", "out/Default"])

        self.assertEqual(rc, 0)
        mock_call.assert_called_once_with([v8_ninja, "-C", "out/Default"])
        self.assertEqual(mock_stderr.getvalue(), "")

    def test_ignores_untracked_fallback_binary(self):
        src_dir = os.path.join(self.root_dir, "src")
        os.makedirs(os.path.join(src_dir, "out", "Default"))
        write_file(os.path.join(self.root_dir, ".gclient"), "")
        write_file(
            os.path.join(self.root_dir, ".gclient_entries"),
            "entries = {'src': '...'}\n",
        )
        write_ninja(self.root_dir)
        os.chdir(src_dir)

        with (
            mock.patch("ninja.find_ninja_in_path", return_value=None),
            mock.patch("caffeinate.call", return_value=0) as mock_call,
            mock.patch("sys.stderr", new_callable=io.StringIO),
        ):
            rc = ninja.main(["ninja.py", "-C", "out/Default"])

        self.assertEqual(rc, 1)
        mock_call.assert_not_called()

    def test_allows_tracked_cipd_root_fallback_with_warning(self):
        src_dir = os.path.join(self.root_dir, "src")
        os.makedirs(os.path.join(src_dir, "out", "Default"))
        write_file(os.path.join(self.root_dir, ".gclient"), "")
        write_file(
            os.path.join(self.root_dir, ".gclient_entries"),
            "entries = {\n"
            "  'src': '...',\n"
            "  'third_party/ninja:infra/3pp/tools/ninja/linux-amd64': '...',\n"
            "}\n",
        )
        root_ninja = write_ninja(self.root_dir)
        os.chdir(src_dir)

        with (
            mock.patch("caffeinate.call", return_value=0) as mock_call,
            mock.patch("sys.stderr", new_callable=io.StringIO) as mock_stderr,
        ):
            rc = ninja.main(["ninja.py", "-C", "out/Default"])

        self.assertEqual(rc, 0)
        mock_call.assert_called_once_with([root_ninja, "-C", "out/Default"])
        self.assertIn(
            "WARNING: Using Ninja binary from", mock_stderr.getvalue()
        )

    def test_allows_tracked_nested_solution_src_fallback_without_warning(self):
        src_dir = os.path.join(self.root_dir, "src")
        os.makedirs(os.path.join(src_dir, "electron"))
        os.makedirs(os.path.join(src_dir, "out", "Default"))
        write_file(
            os.path.join(self.root_dir, ".gclient"),
            'solutions = [{"name": "src/electron"}]\n',
        )
        write_file(
            os.path.join(self.root_dir, ".gclient_entries"),
            "entries = {'src/electron': '...', 'src': '...'}\n",
        )
        src_ninja = write_ninja(src_dir)
        os.chdir(src_dir)

        with (
            mock.patch("caffeinate.call", return_value=0) as mock_call,
            mock.patch("sys.stderr", new_callable=io.StringIO) as mock_stderr,
        ):
            rc = ninja.main(["ninja.py", "-C", "out/Default"])

        self.assertEqual(rc, 0)
        mock_call.assert_called_once_with([src_ninja, "-C", "out/Default"])
        self.assertEqual(mock_stderr.getvalue(), "")

    @unittest.skipIf(sys.platform == "win32", "Symlinks require POSIX")
    def test_allows_cipd_symlink_inside_tracked_fallback(self):
        src_dir = os.path.join(self.root_dir, "src")
        os.makedirs(os.path.join(src_dir, "electron"))
        os.makedirs(os.path.join(src_dir, "out", "Default"))
        write_file(
            os.path.join(self.root_dir, ".gclient"),
            'solutions = [{"name": "src/electron"}]\n',
        )
        write_file(
            os.path.join(self.root_dir, ".gclient_entries"),
            "entries = {\n"
            "  'src/electron': '...',\n"
            "  'src/third_party/ninja:infra/3pp/tools/ninja/linux-amd64':"
            " '...',\n"
            "}\n",
        )
        cipd_bin = os.path.join(self.root_dir, ".cipd", "pkgs", "0", "ninja")
        write_file(cipd_bin, "")
        ninja_link = os.path.join(src_dir, "third_party", "ninja", "ninja")
        os.makedirs(os.path.dirname(ninja_link))
        os.symlink(cipd_bin, ninja_link)
        os.chdir(os.path.join(src_dir, "electron"))

        with (
            mock.patch("caffeinate.call", return_value=0) as mock_call,
            mock.patch("sys.stderr", new_callable=io.StringIO) as mock_stderr,
        ):
            rc = ninja.main(["ninja.py", "-C", "../out/Default"])

        self.assertEqual(rc, 0)
        mock_call.assert_called_once_with([ninja_link, "-C", "../out/Default"])
        self.assertEqual(mock_stderr.getvalue(), "")

    def test_normalizes_primary_solution_without_warning(self):
        for solution_name in (".", "src/"):
            with self.subTest(solution_name=solution_name):
                ws = os.path.join(
                    self.root_dir, "dot" if solution_name == "." else "slash"
                )
                base = os.path.join(ws, solution_name)
                os.makedirs(os.path.join(base, "out", "Default"))
                write_file(
                    os.path.join(ws, ".gclient"),
                    f'solutions = [{{"name": "{solution_name}"}}]\n',
                )
                write_file(
                    os.path.join(ws, ".gclient_entries"),
                    f"entries = {{'{solution_name}': '...'}}\n",
                )
                expected = os.path.normpath(write_ninja(base))
                os.chdir(base)

                with (
                    mock.patch("caffeinate.call", return_value=0) as mock_call,
                    mock.patch(
                        "sys.stderr", new_callable=io.StringIO
                    ) as mock_stderr,
                ):
                    rc = ninja.main(["ninja.py", "-C", "out/Default"])

                self.assertEqual(rc, 0)
                mock_call.assert_called_once_with(
                    [expected, "-C", "out/Default"]
                )
                self.assertEqual(mock_stderr.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
