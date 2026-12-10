#!/usr/bin/env vpython3
# Copyright 2026 The Chromium Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Tests for the `repo` wrapper script."""

import importlib.machinery
import importlib.util
from pathlib import Path
import subprocess
import sys
from typing import Any, List
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

_loader = importlib.machinery.SourceFileLoader(
    "repo_wrapper", str(ROOT_DIR / "repo")
)
_spec = importlib.util.spec_from_loader(_loader.name, _loader)
assert _spec is not None
repo_wrapper = importlib.util.module_from_spec(_spec)
_loader.exec_module(repo_wrapper)


@pytest.fixture
def fake_depot_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mocker: Any
) -> Path:
    update_script = tmp_path / "update_depot_tools"
    update_script.write_text("", encoding="utf-8")
    monkeypatch.delenv("DEPOT_TOOLS_UPDATE", raising=False)
    monkeypatch.setattr(repo_wrapper, "DEPOT_TOOLS_DIR", tmp_path)
    monkeypatch.setattr(repo_wrapper, "UPDATE_DEPOT_TOOLS", update_script)
    mocker.patch.object(
        repo_wrapper.gclient_utils, "IsEnvCog", return_value=False
    )
    return update_script


@pytest.mark.parametrize("returncode", [1, 128])
def test_sync_update_failure_returns_exit_code(
    fake_depot_tools: Path, mocker: Any, returncode: int
) -> None:
    mock_run = mocker.patch.object(
        repo_wrapper.subprocess,
        "run",
        return_value=subprocess.CompletedProcess(
            [fake_depot_tools], returncode
        ),
    )
    mock_execv = mocker.patch.object(repo_wrapper.os, "execv")

    assert repo_wrapper.main(["sync", "-c", "-j20"]) == returncode
    mock_run.assert_called_once_with([fake_depot_tools], check=False)
    mock_execv.assert_not_called()


@pytest.mark.parametrize(
    "argv, expect_update",
    [
        (["sync", "-c", "-j20"], True),
        (["status"], False),
        ([], False),
    ],
)
def test_main_execs_repo_launcher(
    fake_depot_tools: Path,
    mocker: Any,
    argv: List[str],
    expect_update: bool,
) -> None:
    mock_run = mocker.patch.object(
        repo_wrapper.subprocess,
        "run",
        return_value=subprocess.CompletedProcess([fake_depot_tools], 0),
    )
    mock_execv = mocker.patch.object(repo_wrapper.os, "execv")

    repo_wrapper.main(argv)

    if expect_update:
        mock_run.assert_called_once_with([fake_depot_tools], check=False)
    else:
        mock_run.assert_not_called()
    mock_execv.assert_called_once_with(
        sys.executable, [sys.executable, str(repo_wrapper.REPO)] + argv
    )


if __name__ == "__main__":
    sys.exit(pytest.main([__file__] + sys.argv[1:]))
