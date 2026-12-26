"""Tests for zero-hardcoded-path SOLIDWORKS part template resolution in builders/solidworks/sw_core.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

SW_CORE_PATH = Path(__file__).resolve().parents[1] / "builders" / "solidworks" / "sw_core.py"


def _load_sw_core() -> ModuleType:
    spec = importlib.util.spec_from_file_location("bwb_sw_core_test", SW_CORE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_resolve_part_template_explicit_param_wins_over_env_and_discovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario 1: Explicit template_path parameter takes top priority; invalid explicit path fails clearly."""
    sw_core = _load_sw_core()
    explicit_tpl = tmp_path / "custom_explicit.prtdot"
    explicit_tpl.write_bytes(b"tpl-explicit")
    env_tpl = tmp_path / "env.prtdot"
    env_tpl.write_bytes(b"tpl-env")

    monkeypatch.setenv(sw_core.SOLIDWORKS_PART_TEMPLATE_ENV, str(env_tpl))
    monkeypatch.delenv("PROGRAMDATA", raising=False)

    resolved = sw_core.resolve_part_template(explicit_tpl, search_roots=(tmp_path,))
    assert resolved == explicit_tpl

    with pytest.raises(FileNotFoundError, match="Explicit SOLIDWORKS part template not found"):
        sw_core.resolve_part_template(tmp_path / "missing_explicit.prtdot", search_roots=(tmp_path,))


def test_resolve_part_template_env_var_overrides_relative_and_standard_discovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario 2: SOLIDWORKS_PART_TEMPLATE env var resolves template and overrides discovery; broken env fails clearly."""
    sw_core = _load_sw_core()
    env_tpl = tmp_path / "from_env.prtdot"
    env_tpl.write_bytes(b"tpl-env")
    rel_tpl = tmp_path / "templates" / "gb_part.prtdot"
    rel_tpl.parent.mkdir(parents=True)
    rel_tpl.write_bytes(b"tpl-rel")

    monkeypatch.setenv(sw_core.SOLIDWORKS_PART_TEMPLATE_ENV, str(env_tpl))
    monkeypatch.delenv("PROGRAMDATA", raising=False)

    resolved = sw_core.resolve_part_template(search_roots=(tmp_path,))
    assert resolved == env_tpl

    monkeypatch.setenv(sw_core.SOLIDWORKS_PART_TEMPLATE_ENV, str(tmp_path / "nonexistent_env.prtdot"))
    with pytest.raises(FileNotFoundError, match=sw_core.SOLIDWORKS_PART_TEMPLATE_ENV):
        sw_core.resolve_part_template(search_roots=(tmp_path,))


def test_resolve_part_template_relative_and_programdata_discovery_and_missing_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario 3: Falls back to relative templates/ or PROGRAMDATA standard discovery; raises explicit error when absent."""
    sw_core = _load_sw_core()
    monkeypatch.delenv(sw_core.SOLIDWORKS_PART_TEMPLATE_ENV, raising=False)
    monkeypatch.delenv("PROGRAMDATA", raising=False)

    empty_root = tmp_path / "empty_checkout"
    empty_root.mkdir()
    with pytest.raises(FileNotFoundError, match="SOLIDWORKS part template \\(\\.prtdot\\) not found"):
        sw_core.resolve_part_template(search_roots=(empty_root,))

    # Standard installation discovery via PROGRAMDATA (no hardcoded drive path)
    fake_progdata = tmp_path / "fake_programdata"
    std_tpl = fake_progdata / "SOLIDWORKS" / "SOLIDWORKS 2026" / "templates" / "gb_part.prtdot"
    std_tpl.parent.mkdir(parents=True)
    std_tpl.write_bytes(b"tpl-std")
    monkeypatch.setenv("PROGRAMDATA", str(fake_progdata))
    assert sw_core.resolve_part_template(search_roots=(empty_root,)) == std_tpl

    # Relative path inside checkout takes precedence over PROGRAMDATA discovery
    rel_tpl = empty_root / "templates" / "Part.prtdot"
    rel_tpl.parent.mkdir(parents=True)
    rel_tpl.write_bytes(b"tpl-rel")
    assert sw_core.resolve_part_template(search_roots=(empty_root,)) == rel_tpl
