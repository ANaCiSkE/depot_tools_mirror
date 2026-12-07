#!/usr/bin/env vpython3
# Copyright 2026 The Chromium Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.

import contextlib
import os
import subprocess
import sys
import tempfile
import time
from typing import Dict, Iterator
import unittest
from unittest import mock

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT_DIR, "bootstrap"))

import bootstrap  # noqa: E402

_NOW = 1_800_000_000.0
_DAY = 24 * 60 * 60


def _set_tree_mtime(root: str, mtime: float) -> None:
    """Sets mtime on all files and directories under root bottom-up."""
    for dirpath, dirnames, filenames in os.walk(
        root, topdown=False, followlinks=False
    ):
        for name in filenames + dirnames:
            path = os.path.join(dirpath, name)
            if not os.path.islink(path):
                os.utime(path, (mtime, mtime))
        os.utime(dirpath, (mtime, mtime))


def _create_dir_link(target: str, link_path: str) -> bool:
    """Creates a directory symlink on POSIX or directory junction on Windows."""
    if sys.platform.startswith("win"):
        result = subprocess.run(
            ["cmd.exe", "/c", "mklink", "/J", link_path, target],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return result.returncode == 0
    try:
        os.symlink(target, link_path, target_is_directory=True)
        return True
    except OSError:
        return False


@contextlib.contextmanager
def _mock_platform_env(
    platform: str,
    home_dir: str,
    env: Dict[str, str],
    now: float = _NOW,
) -> Iterator[None]:
    """Patches sys.platform, expanduser, os.environ, and time.time for tests."""
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(sys, "platform", platform))
        stack.enter_context(
            mock.patch.object(os.path, "expanduser", return_value=home_dir)
        )
        stack.enter_context(mock.patch.dict(os.environ, env, clear=True))
        stack.enter_context(mock.patch.object(time, "time", return_value=now))
        yield


class CleanUpOldVpythonRootsTest(unittest.TestCase):
    def test_sweeps_stale_retired_roots_and_keeps_active_uid_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            home_dir = os.path.join(tmpdir, "home")
            cache_dir = os.path.join(home_dir, ".cache")
            era1_root = os.path.join(home_dir, ".vpython-root")
            era2_root = os.path.join(cache_dir, ".vpython-root")
            active_uid_root = os.path.join(cache_dir, "vpython-root.1000")

            era1_venv = os.path.join(era1_root, "aba0f7")
            ro_dir = os.path.join(era1_venv, "ro_dir")
            os.makedirs(ro_dir)
            ro_wheel = os.path.join(ro_dir, "Brotli-1.0.9.dist-info")
            with open(ro_wheel, "w", encoding="utf-8") as fd:
                fd.write("Metadata-Version: 2.1\n")
            flag_file = os.path.join(era1_venv, "complete.flag")
            with open(flag_file, "w", encoding="utf-8") as fd:
                fd.write("")

            era2_pkg = os.path.join(era2_root, "store", "python_venv-abc123")
            os.makedirs(era2_pkg)
            stamp_file = os.path.join(era2_pkg, "stamp")
            with open(stamp_file, "w", encoding="utf-8") as fd:
                fd.write("")

            os.makedirs(os.path.join(active_uid_root, "store"))

            stale_ts = _NOW - 10 * _DAY
            _set_tree_mtime(era1_root, stale_ts)
            _set_tree_mtime(era2_root, stale_ts)
            _set_tree_mtime(active_uid_root, stale_ts)
            os.chmod(ro_wheel, 0o444)
            os.chmod(ro_dir, 0o555)

            env = {"HOME": home_dir, "USERPROFILE": home_dir}
            try:
                with _mock_platform_env("linux", home_dir, env):
                    bootstrap.clean_up_old_vpython_roots()
            finally:
                if os.path.exists(ro_dir):
                    os.chmod(ro_dir, 0o755)
                if os.path.exists(ro_wheel):
                    os.chmod(ro_wheel, 0o644)

            self.assertFalse(os.path.exists(era1_root))
            self.assertFalse(os.path.exists(era2_root))
            self.assertTrue(os.path.isdir(active_uid_root))

    def test_preserves_root_with_recent_stamp_inside_old_directory(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            home_dir = os.path.join(tmpdir, "home")
            era1_root = os.path.join(home_dir, ".vpython-root")
            era2_root = os.path.join(home_dir, ".cache", ".vpython-root")

            os.makedirs(os.path.join(era1_root, "dead01"))
            era2_pkg = os.path.join(era2_root, "store", "python_venv-recent")
            os.makedirs(era2_pkg)
            stamp_file = os.path.join(era2_pkg, "stamp")
            with open(stamp_file, "w", encoding="utf-8") as fd:
                fd.write("")

            stale_ts = _NOW - 30 * _DAY
            recent_ts = _NOW - 2 * _DAY
            _set_tree_mtime(era1_root, stale_ts)
            _set_tree_mtime(era2_root, stale_ts)
            os.utime(stamp_file, (recent_ts, recent_ts))

            env = {"HOME": home_dir, "USERPROFILE": home_dir}
            with _mock_platform_env("linux", home_dir, env):
                bootstrap.clean_up_old_vpython_roots()

            self.assertFalse(os.path.exists(era1_root))
            self.assertTrue(os.path.isfile(stamp_file))

    def test_skips_env_override_and_linked_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            home_dir = os.path.join(tmpdir, "home")
            cache_dir = os.path.join(home_dir, ".cache")
            os.makedirs(cache_dir)

            era1_root = os.path.join(home_dir, ".vpython-root")
            os.makedirs(os.path.join(era1_root, "store"))
            _set_tree_mtime(era1_root, _NOW - 20 * _DAY)

            target_dir = os.path.join(tmpdir, "external_cache")
            os.makedirs(target_dir)
            _set_tree_mtime(target_dir, _NOW - 20 * _DAY)
            era2_link = os.path.join(cache_dir, ".vpython-root")
            link_created = _create_dir_link(target_dir, era2_link)

            platform_name = (
                "win32" if sys.platform.startswith("win") else "linux"
            )
            future_now = time.time() + 20 * _DAY
            env = {
                "HOME": home_dir,
                "USERPROFILE": home_dir,
                "LOCALAPPDATA": cache_dir,
                "VPYTHON_VIRTUALENV_ROOT": os.path.join(era1_root, "store"),
            }
            try:
                with _mock_platform_env(
                    platform_name, home_dir, env, now=future_now
                ):
                    bootstrap.clean_up_old_vpython_roots()

                self.assertTrue(os.path.isdir(era1_root))
                self.assertTrue(os.path.isdir(target_dir))
                if link_created:
                    self.assertTrue(os.path.lexists(era2_link))
            finally:
                if link_created and os.path.lexists(era2_link):
                    if sys.platform.startswith("win"):
                        os.rmdir(era2_link)
                    else:
                        os.unlink(era2_link)

    def test_skips_env_override_through_symlinked_ancestor(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            real_home = os.path.join(tmpdir, "real_home")
            link_home = os.path.join(tmpdir, "link_home")
            era1_root = os.path.join(real_home, ".vpython-root")
            os.makedirs(os.path.join(era1_root, "store"))
            _set_tree_mtime(era1_root, _NOW - 20 * _DAY)

            if not _create_dir_link(real_home, link_home):
                self.skipTest("directory links are not supported")

            platform_name = (
                "win32" if sys.platform.startswith("win") else "linux"
            )
            env = {
                "HOME": link_home,
                "USERPROFILE": link_home,
                "VPYTHON_VIRTUALENV_ROOT": era1_root,
            }
            try:
                with _mock_platform_env(platform_name, link_home, env):
                    bootstrap.clean_up_old_vpython_roots()

                self.assertTrue(os.path.isdir(era1_root))
            finally:
                if os.path.lexists(link_home):
                    if sys.platform.startswith("win"):
                        os.rmdir(link_home)
                    else:
                        os.unlink(link_home)

    @unittest.skipIf(
        sys.platform.startswith("win"),
        "POSIX directory permissions",
    )
    def test_preserves_readonly_parent_directory_mode(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root bypasses directory write permissions")
        with tempfile.TemporaryDirectory() as tmpdir:
            home_dir = os.path.join(tmpdir, "home")
            cache_dir = os.path.join(home_dir, ".cache")
            era2_root = os.path.join(cache_dir, ".vpython-root")
            os.makedirs(era2_root)
            _set_tree_mtime(era2_root, _NOW - 10 * _DAY)
            os.chmod(cache_dir, 0o555)

            env = {"HOME": home_dir, "USERPROFILE": home_dir}
            try:
                with _mock_platform_env("linux", home_dir, env):
                    bootstrap.clean_up_old_vpython_roots()

                self.assertTrue(os.path.isdir(era2_root))
                self.assertEqual(os.lstat(cache_dir).st_mode & 0o777, 0o555)
            finally:
                os.chmod(cache_dir, 0o755)

    @unittest.skipIf(
        sys.platform.startswith("win"),
        "POSIX directory permissions",
    )
    def test_skips_deletion_when_subdirectory_unreadable(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root bypasses directory read permissions")
        with tempfile.TemporaryDirectory() as tmpdir:
            home_dir = os.path.join(tmpdir, "home")
            era1_root = os.path.join(home_dir, ".vpython-root")
            unreadable_dir = os.path.join(era1_root, "unreadable")
            os.makedirs(unreadable_dir)
            _set_tree_mtime(era1_root, _NOW - 10 * _DAY)
            os.chmod(unreadable_dir, 0o000)

            env = {"HOME": home_dir, "USERPROFILE": home_dir}
            try:
                with _mock_platform_env("linux", home_dir, env):
                    bootstrap.clean_up_old_vpython_roots()

                self.assertTrue(os.path.isdir(era1_root))
            finally:
                os.chmod(unreadable_dir, 0o755)

    def test_does_not_traverse_or_delete_linked_target_inside_root(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            home_dir = os.path.join(tmpdir, "home")
            era1_root = os.path.join(home_dir, ".vpython-root")
            os.makedirs(era1_root)

            external_target = os.path.join(tmpdir, "external_target")
            os.makedirs(external_target)
            keep_file = os.path.join(external_target, "keep.txt")
            with open(keep_file, "w", encoding="utf-8") as fd:
                fd.write("preserve\n")

            inner_link = os.path.join(era1_root, "ext_link")
            if not _create_dir_link(external_target, inner_link):
                self.skipTest("directory links are not supported")

            future_now = time.time() + 10 * _DAY
            recent_ts = future_now - 1 * _DAY
            os.utime(keep_file, (recent_ts, recent_ts))

            platform_name = (
                "win32" if sys.platform.startswith("win") else "linux"
            )
            env = {"HOME": home_dir, "USERPROFILE": home_dir}
            try:
                with _mock_platform_env(
                    platform_name, home_dir, env, now=future_now
                ):
                    bootstrap.clean_up_old_vpython_roots()

                self.assertFalse(os.path.exists(era1_root))
                self.assertTrue(os.path.isfile(keep_file))
            finally:
                if os.path.lexists(inner_link):
                    if sys.platform.startswith("win"):
                        os.rmdir(inner_link)
                    else:
                        os.unlink(inner_link)

    def test_safe_rmtree_logs_warning_on_linked_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "target")
            link_path = os.path.join(tmpdir, "link")
            os.makedirs(target)
            if not _create_dir_link(target, link_path):
                self.skipTest("directory links are not supported")

            try:
                with mock.patch.object(
                    bootstrap.logging, "warning"
                ) as mock_warn:
                    bootstrap._safe_rmtree(link_path, quiet=False)

                mock_warn.assert_called_once()
                self.assertTrue(os.path.isdir(target))
            finally:
                if os.path.lexists(link_path):
                    if sys.platform.startswith("win"):
                        os.rmdir(link_path)
                    else:
                        os.unlink(link_path)

    def test_platform_retired_root_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            home_dir = os.path.join(tmpdir, "user")
            alt_home = os.path.join(tmpdir, "msys_home")
            local_app_data = os.path.join(tmpdir, "AppData", "Local")
            xdg_cache = os.path.join(tmpdir, "xdg_cache")

            win_env = {
                "USERPROFILE": home_dir,
                "HOME": alt_home,
                "LOCALAPPDATA": local_app_data,
            }
            with _mock_platform_env("win32", home_dir, win_env):
                self.assertEqual(
                    bootstrap._retired_vpython_roots(),
                    [
                        os.path.abspath(
                            os.path.join(home_dir, ".vpython-root")
                        ),
                        os.path.abspath(
                            os.path.join(alt_home, ".vpython-root")
                        ),
                        os.path.abspath(
                            os.path.join(local_app_data, ".vpython-root")
                        ),
                    ],
                )

            with _mock_platform_env("darwin", home_dir, {"HOME": home_dir}):
                self.assertEqual(
                    bootstrap._retired_vpython_roots(),
                    [
                        os.path.abspath(
                            os.path.join(home_dir, ".vpython-root")
                        ),
                        os.path.abspath(
                            os.path.join(
                                home_dir, "Library", "Caches", ".vpython-root"
                            )
                        ),
                    ],
                )

            linux_env = {"HOME": home_dir, "XDG_CACHE_HOME": xdg_cache}
            with _mock_platform_env("linux", home_dir, linux_env):
                self.assertEqual(
                    bootstrap._retired_vpython_roots(),
                    [
                        os.path.abspath(
                            os.path.join(home_dir, ".vpython-root")
                        ),
                        os.path.abspath(
                            os.path.join(xdg_cache, ".vpython-root")
                        ),
                    ],
                )

            rel_xdg_env = {"HOME": home_dir, "XDG_CACHE_HOME": "relative/cache"}
            with _mock_platform_env("linux", home_dir, rel_xdg_env):
                self.assertEqual(
                    bootstrap._retired_vpython_roots(),
                    [
                        os.path.abspath(
                            os.path.join(home_dir, ".vpython-root")
                        ),
                        os.path.abspath(
                            os.path.join(home_dir, ".cache", ".vpython-root")
                        ),
                    ],
                )


if __name__ == "__main__":
    unittest.main()
