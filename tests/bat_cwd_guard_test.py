#!/usr/bin/env vpython3
# Copyright 2026 The Chromium Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BAT_DIRS = ("", "bootstrap", "python-bin", "python2-bin")

CMD_BUILTINS = frozenset(
    {
        "call",
        "cd",
        "copy",
        "del",
        "echo",
        "else",
        "endlocal",
        "exit",
        "for",
        "goto",
        "if",
        "mkdir",
        "popd",
        "pushd",
        "rem",
        "rmdir",
        "set",
        "setlocal",
        "shift",
    }
)

EXPLICIT_PATH_VARS = (
    "%~dp0",
    "%scriptdir%",
    "%cipd_exe%",
    "%bootstrap_python_bin%",
    "%cipd_binary%",
    "%python_bin_absdir%",
    "%depot_tools_dir%",
    "%temp%",
    "${git_program}",
)

GUARD_RE = re.compile(
    r'^set\s+"?NoDefaultCurrentDirectoryInExePath=1"?$',
    re.IGNORECASE,
)


def _iter_production_bat_files():
    """Yields repo-relative paths of production .bat files in depot_tools."""
    for subdir in BAT_DIRS:
        dirpath = os.path.join(ROOT_DIR, subdir) if subdir else ROOT_DIR
        if not os.path.isdir(dirpath):
            continue
        for entry in sorted(os.listdir(dirpath)):
            if not entry.lower().endswith(".bat"):
                continue
            full = os.path.join(dirpath, entry)
            if os.path.isfile(full):
                yield os.path.join(subdir, entry) if subdir else entry


def _logical_lines(text):
    """Joins caret-continued batch lines while preserving starting line numbers."""
    raw_lines = text.splitlines()
    result = []
    idx = 0
    while idx < len(raw_lines):
        start_lineno = idx + 1
        combined = raw_lines[idx]
        while combined.rstrip().endswith("^") and idx + 1 < len(raw_lines):
            combined = (
                combined.rstrip()[:-1] + " " + raw_lines[idx + 1].lstrip()
            )
            idx += 1
        result.append((start_lineno, combined))
        idx += 1
    return result


def _strip_redirections(line):
    """Removes batch I/O redirections so '&' in '2>&1' is not treated as a separator."""
    return re.sub(
        r'(?:\d*>&\d+|\d*>>?\s*(?:"[^"]*"|\S+)|<\s*(?:"[^"]*"|\S+))',
        " ",
        line,
    )


def _extract_command_head(segment):
    """Returns the command token for a single batch statement segment."""
    text = segment.strip().lstrip("@").strip()
    if not text or text.startswith("::") or text.startswith(":"):
        return None
    lower = text.lower()
    if lower == "rem" or lower.startswith("rem "):
        return None
    if lower.startswith("if "):
        if "(" in text:
            return None
        match = re.match(
            r"^if\s+(?:not\s+)?(?:exist\s+\S+|errorlevel\s+\S+|defined\s+\S+"
            r'|(?:"[^"]*"|\S+)\s*(?:==|equ|neq|lss|leq|gtr|geq)\s*(?:"[^"]*"|\S+))'
            r"\s+(.*)$",
            text,
            re.IGNORECASE,
        )
        if not match:
            return None
        return _extract_command_head(match.group(1))
    if lower.startswith("for "):
        match = re.search(r"\bdo\s+(.*)$", text, re.IGNORECASE)
        if not match:
            return None
        return _extract_command_head(match.group(1))
    if lower.startswith("call "):
        return _extract_command_head(text[5:])
    if lower.startswith("else "):
        return _extract_command_head(text[5:])

    if text.startswith('"'):
        end = text.find('"', 1)
        return text[: end + 1] if end != -1 else text
    return text.split(None, 1)[0].strip("()")


def _is_bare_external_command(token):
    """Returns True if token triggers cmd.exe's CWD-first executable search."""
    if not token:
        return False
    unquoted = token.strip('"')
    if not unquoted or unquoted.startswith(":"):
        return False
    lower = unquoted.lower()
    if lower in CMD_BUILTINS or lower.startswith("echo."):
        return False
    if "\\" in unquoted or "/" in unquoted:
        return False
    if any(lower.startswith(prefix) for prefix in EXPLICIT_PATH_VARS):
        return False
    return True


def _find_unguarded_bare_commands(filepath):
    """Returns (line_number, token) tuples for unguarded bare commands."""
    with open(filepath, encoding="utf-8", errors="replace") as f:
        text = f.read()

    guard_seen = False
    findings = []
    for lineno, raw_line in _logical_lines(text):
        stripped = raw_line.strip().lstrip("@").strip()
        if not stripped or stripped.startswith("::"):
            continue
        if stripped.lower() == "rem" or stripped.lower().startswith("rem "):
            continue
        if GUARD_RE.match(stripped):
            guard_seen = True
            continue
        cleaned = _strip_redirections(stripped)
        for segment in re.split(r"(?:&&|\|\||&|\|)", cleaned):
            token = _extract_command_head(segment)
            if _is_bare_external_command(token) and not guard_seen:
                findings.append((lineno, token))
    return findings


def _windows_env_without_guard(extra_env=None):
    """Builds a Windows environment dict with the CWD guard removed."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k.lower() != "nodefaultcurrentdirectoryinexepath"
    }
    env["DEPOT_TOOLS_METRICS"] = "0"
    if extra_env:
        env.update(extra_env)
    return env


class BatCwdGuardStaticTest(unittest.TestCase):
    """Verifies depot_tools .bat launchers guard bare commands against CWD."""

    def test_no_unguarded_bare_commands_in_bat_launchers(self):
        """All production .bat launchers guard bare external commands."""
        bat_files = list(_iter_production_bat_files())
        self.assertGreater(len(bat_files), 30)

        unguarded = {}
        for rel in bat_files:
            findings = _find_unguarded_bare_commands(
                os.path.join(ROOT_DIR, rel)
            )
            if findings:
                unguarded[rel] = findings
        self.assertEqual(
            unguarded,
            {},
            "Found .bat launchers invoking bare commands before setting "
            "NoDefaultCurrentDirectoryInExePath=1",
        )

    def test_colon_padding_preserved_in_self_updating_launchers(self):
        """Self-updating launchers keep the colon sled before the guard."""
        for name in ("gclient.bat", "gsutil.py.bat"):
            with open(os.path.join(ROOT_DIR, name), encoding="utf-8") as f:
                lines = f.read().splitlines()
            first_sled = next(
                i for i, line in enumerate(lines) if line.startswith("::::::::")
            )
            guard_line = next(
                i
                for i, line in enumerate(lines)
                if GUARD_RE.match(line.strip())
            )
            self.assertEqual(first_sled, 9, f"{name} colon sled shifted")
            self.assertGreater(
                guard_line,
                first_sled,
                f"{name} guard must appear below colon padding",
            )


@unittest.skipUnless(sys.platform == "win32", "Windows-only test")
class BatCwdGuardWindowsTest(unittest.TestCase):
    """Verifies real cmd.exe execution ignores planted CWD batch files."""

    def setUp(self):
        self.tempdir = tempfile.mkdtemp(prefix="depot_tools_bat_cwd_")
        self.depot_tools_dir = os.path.join(self.tempdir, "depot_tools")
        self.untrusted_cwd = os.path.join(self.tempdir, "untrusted_cwd")
        os.makedirs(self.depot_tools_dir)
        os.makedirs(self.untrusted_cwd)

    def tearDown(self):
        shutil.rmtree(self.tempdir, ignore_errors=True)

    def _plant_decoy(self, filename, marker_path, exit_code=0):
        """Plants a decoy batch file in the untrusted CWD."""
        decoy_path = os.path.join(self.untrusted_cwd, filename)
        with open(decoy_path, "w", encoding="utf-8") as f:
            f.write(
                f'@echo off\necho HIJACKED > "{marker_path}"\nexit /b {exit_code}\n'
            )

    def test_cipd_bin_setup_ignores_cwd_fc(self):
        """cipd_bin_setup.bat resolves System32 fc instead of CWD fc.bat."""
        cache_dir = os.path.join(
            self.depot_tools_dir, ".cipd_bin", ".cipd", "tmp"
        )
        os.makedirs(cache_dir)
        shutil.copy2(
            os.path.join(ROOT_DIR, "cipd_bin_setup.bat"),
            os.path.join(self.depot_tools_dir, "cipd_bin_setup.bat"),
        )
        for manifest in (
            "cipd_manifest.txt",
            "cipd_manifest.versions",
            "cipd_client_version",
        ):
            src = os.path.join(ROOT_DIR, manifest)
            shutil.copy2(src, os.path.join(self.depot_tools_dir, manifest))
            shutil.copy2(src, os.path.join(cache_dir, f".{manifest}"))

        marker = os.path.join(self.tempdir, "fc_hijacked.txt")
        self._plant_decoy("fc.bat", marker)

        comspec = os.environ.get("COMSPEC", "cmd.exe")
        result = subprocess.run(
            [
                comspec,
                "/c",
                os.path.join(self.depot_tools_dir, "cipd_bin_setup.bat"),
            ],
            cwd=self.untrusted_cwd,
            env=_windows_env_without_guard(),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(os.path.exists(marker), "CWD fc.bat was executed")

    def test_cipd_bat_ignores_cwd_findstr_and_powershell(self):
        """cipd.bat ignores planted findstr.bat and powershell.bat in CWD."""
        shutil.copy2(
            os.path.join(ROOT_DIR, "cipd.bat"),
            os.path.join(self.depot_tools_dir, "cipd.bat"),
        )
        shutil.copy2(
            os.path.join(ROOT_DIR, "cipd_client_version"),
            os.path.join(self.depot_tools_dir, "cipd_client_version"),
        )
        versions_dir = os.path.join(self.depot_tools_dir, ".versions")
        os.makedirs(versions_dir)
        version_file = os.path.join(
            versions_dir, ".cipd_client.exe.cipd_version"
        )
        with open(version_file, "w", encoding="utf-8") as f:
            f.write('{"package":"infra/tools/cipd/windows-amd64"}\n')
        with open(
            os.path.join(self.depot_tools_dir, ".cipd_impl.ps1"),
            "w",
            encoding="utf-8",
        ) as f:
            f.write('Write-Output "REAL_POWERSHELL"\nexit 1\n')

        findstr_marker = os.path.join(self.tempdir, "findstr_hijacked.txt")
        ps_marker = os.path.join(self.tempdir, "powershell_hijacked.txt")
        self._plant_decoy("findstr.bat", findstr_marker, exit_code=1)
        self._plant_decoy("powershell.bat", ps_marker, exit_code=1)

        comspec = os.environ.get("COMSPEC", "cmd.exe")
        result = subprocess.run(
            [
                comspec,
                "/c",
                os.path.join(self.depot_tools_dir, "cipd.bat"),
                "help",
            ],
            cwd=self.untrusted_cwd,
            env=_windows_env_without_guard(),
            capture_output=True,
            text=True,
        )
        self.assertTrue(
            os.path.exists(version_file),
            "System32 findstr did not match installed version file",
        )
        self.assertIn("REAL_POWERSHELL", result.stdout)
        self.assertFalse(
            os.path.exists(findstr_marker), "CWD findstr.bat was executed"
        )
        self.assertFalse(
            os.path.exists(ps_marker), "CWD powershell.bat was executed"
        )

    def test_gclient_bat_ignores_cwd_vpython3(self):
        """gclient.bat resolves depot_tools vpython3 instead of CWD vpython3.bat."""
        shutil.copy2(
            os.path.join(ROOT_DIR, "gclient.bat"),
            os.path.join(self.depot_tools_dir, "gclient.bat"),
        )
        with open(
            os.path.join(self.depot_tools_dir, "vpython3.bat"),
            "w",
            encoding="utf-8",
        ) as f:
            f.write("@echo off\necho REAL_VPYTHON3\nexit /b 0\n")

        marker = os.path.join(self.tempdir, "vpython3_hijacked.txt")
        self._plant_decoy("vpython3.bat", marker)

        sysroot = os.environ.get("SystemRoot", r"C:\Windows")
        minimal_path = os.pathsep.join(
            [os.path.join(sysroot, "System32"), sysroot]
        )
        comspec = os.environ.get("COMSPEC", "cmd.exe")
        result = subprocess.run(
            [
                comspec,
                "/c",
                os.path.join(self.depot_tools_dir, "gclient.bat"),
                "root",
            ],
            cwd=self.untrusted_cwd,
            env=_windows_env_without_guard(
                {
                    "DEPOT_TOOLS_UPDATE": "0",
                    "PATH": minimal_path,
                }
            ),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("REAL_VPYTHON3", result.stdout)
        self.assertFalse(
            os.path.exists(marker), "CWD vpython3.bat was executed"
        )

    def test_update_depot_tools_bat_ignores_cwd_git(self):
        """update_depot_tools.bat ignores planted git.bat in CWD."""
        shutil.copy2(
            os.path.join(ROOT_DIR, "update_depot_tools.bat"),
            os.path.join(self.depot_tools_dir, "update_depot_tools.bat"),
        )
        fake_bin = os.path.join(self.tempdir, "bin")
        isolated_temp = os.path.join(self.tempdir, "tmp")
        os.makedirs(fake_bin)
        os.makedirs(isolated_temp)
        with open(
            os.path.join(fake_bin, "git.bat"), "w", encoding="utf-8"
        ) as f:
            f.write("@echo off\necho git version 2.46.0\nexit /b 0\n")

        marker = os.path.join(self.tempdir, "git_hijacked.txt")
        self._plant_decoy("git.bat", marker)

        sysroot = os.environ.get("SystemRoot", r"C:\Windows")
        minimal_path = os.pathsep.join(
            [
                fake_bin,
                os.path.join(sysroot, "System32"),
                sysroot,
            ]
        )
        comspec = os.environ.get("COMSPEC", "cmd.exe")
        result = subprocess.run(
            [
                comspec,
                "/c",
                os.path.join(self.depot_tools_dir, "update_depot_tools.bat"),
            ],
            cwd=self.untrusted_cwd,
            env=_windows_env_without_guard(
                {
                    "DEPOT_TOOLS_UPDATE": "1",
                    "PATH": minimal_path,
                    "TEMP": isolated_temp,
                    "TMP": isolated_temp,
                }
            ),
            capture_output=True,
            text=True,
        )
        self.assertIn("does not appear to be a git repository", result.stdout)
        self.assertFalse(os.path.exists(marker), "CWD git.bat was executed")


if __name__ == "__main__":
    unittest.main()
