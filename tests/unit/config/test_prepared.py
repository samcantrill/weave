"""Prepared variants have the same settings as separate full compositions."""

from unittest.mock import patch

import pytest

from weave import PreparedConfig, compose_config, prepare_config
from weave.errors import ConfigValidationError, OverrideApplyError


def test_projected_updates_reuse_base_and_keep_results_independent(tmp_path):
    nested = tmp_path / "nested.yaml"
    nested.write_text("size: 1\nselected: null\n")
    path = tmp_path / "main.yaml"
    path.write_text("job:\n  config: {_include_: nested.yaml}\n  candidates: [1, 2]\n")
    shared = ["job.config.size=2"]
    prepared = prepare_config(path, overrides=shared)
    assert isinstance(prepared, PreparedConfig)
    original = prepared.resolve()
    original["job"]["config"]["size"] = 9
    for n in range(4):
        update = [f'job.config.selected={{"x":[{n},true,null,"42"]}}']
        expected = compose_config(path, overrides=shared + update).resolved
        with patch("weave.prepared.compose_config", side_effect=AssertionError):
            selected = prepared.resolve(
                overrides=update, select="job", exclude=("candidates",)
            )
        assert selected == {"config": expected["job"]["config"]}
        selected["config"]["selected"]["x"].clear()
    assert prepared.resolve(select="job.config") == {"size": 2, "selected": None}
    prepared.verify_unchanged()
    nested.write_text("size: 3\nselected: null\n")
    with pytest.raises(ConfigValidationError, match="changed"):
        prepared.verify_unchanged()


def test_interpolation_crosses_projection_and_uses_one_environment(tmp_path):
    path = tmp_path / "main.yaml"
    path.write_text(
        "outer: ${job.n}\njob:\n  n: 1\n  other: ${outer}\n  env: ${oc.env:TEST}\n"
    )
    environment = {"TEST": "first"}
    prepared = prepare_config(path, environment=environment)
    environment["TEST"] = "second"
    assert prepared.resolve(select="job", overrides=["job.n=4"]) == {
        "n": 4,
        "other": 4,
        "env": "first",
    }
    assert prepared.resolve()["outer"] == 1


def test_validation_and_late_interpolation_use_full_context(tmp_path):
    path = tmp_path / "base.yaml"
    other = tmp_path / "overlay.yaml"
    path.write_text("x: 1\njob: {n: 2}\n")
    other.write_text("x: 3\n")
    prepared = prepare_config(path, overlays=[other])
    assert prepared.resolve(select="job", overrides=["job.n=${x}"]) == {"n": 3}
    assert prepared.resolve(select="job", overrides=["+job.m=4"]) == {"n": 2, "m": 4}
    with pytest.raises(OverrideApplyError):
        prepared.resolve(select="job", overrides=["job.m=3"])
    with pytest.raises(OverrideApplyError):
        prepared.resolve(select="job", overrides=["missing=2"])
    with pytest.raises(ConfigValidationError):
        prepared.resolve(select="job.n")
    other.write_text("x: 4\n")
    with pytest.raises(ConfigValidationError, match="changed"):
        prepared.resolve(select="job", overrides=["job.n=${x}"])


def test_include_replacement_replays_local_settings(tmp_path):
    path = tmp_path / "base.yaml"
    path.write_text("job: {_include_: a.yaml, other: 2}\n")
    (tmp_path / "a.yaml").write_text("v: 1\n")
    (tmp_path / "b.yaml").write_text("v: 2\n")
    prepared = prepare_config(path)
    updates = ["job._include_=b.yaml"]
    assert (
        prepared.resolve(overrides=updates)
        == compose_config(path, overrides=updates).resolved
    )
    assert prepared.resolve(select="job") == {"v": 1, "other": 2}
    prepared.verify_unchanged()
