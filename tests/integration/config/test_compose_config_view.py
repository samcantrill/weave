"""Config views across composition, explicit target selection and export."""

import json
from functools import partial
from pathlib import Path

import pytest

from tests.support.config_samples import (
    AddService,
    RuntimePlaceholder,
    argument_recipe,
    construction_event_log,
    reset_instantiate_probe_state,
)
from weave import (
    ConfigEntrypoint,
    ConfigView,
    RecipeCatalog,
    compose_config,
    compose_config_from_args,
    compose_config_from_argv,
)


def test_cfg_uses_final_composed_values(tmp_path: Path) -> None:
    base = tmp_path / "base.yaml"
    overlay = tmp_path / "overlay.yaml"
    (tmp_path / "settings.yaml").write_text("seed: 1\nmode: base\n")
    base.write_text(
        "settings:\n"
        "  _include_: ./settings.yaml\n"
        "analysis:\n"
        "  iterations: ${settings.seed}\n"
        "  label: {_recipe_: argument, value: demo}\n"
    )
    overlay.write_text("settings: {mode: overlay}\n")
    catalog = RecipeCatalog()
    catalog.register("argument", argument_recipe)
    result = compose_config(
        base, overlays=[overlay], overrides=["settings.seed=5"], recipe_catalog=catalog
    )
    cfg = result.cfg
    assert cfg.settings.mode == "overlay"
    assert cfg.analysis.iterations == 5
    assert cfg.analysis.label.value == "demo:0"
    assert cfg == result.resolved


def test_access_does_not_execute_targets_or_directives(tmp_path: Path) -> None:
    base = tmp_path / "base.yaml"
    base.write_text(
        "service:\n"
        "  _target_: uninstalled_module:Missing\n"
        "  retries: 1\n"
        "output:\n"
        "  _resolve_: {resolver: example.runtime, version: 1}\n"
    )
    args = ["service.retries=3"]
    for result in (
        compose_config_from_args(base, args),
        compose_config_from_argv([str(base), *args]),
        ConfigEntrypoint(base_config_path=base).compose_args(args),
    ):
        cfg = result.cfg
        assert cfg.service._target_ == "uninstalled_module:Missing"
        assert cfg.service.retries == 3
        assert cfg.output._resolve_.resolver == "example.runtime"
        assert result.objects == {}


def test_selected_targets_use_config_paths_and_preserve_artifacts(
    tmp_path: Path,
) -> None:
    base = tmp_path / "base.yaml"
    base.write_text(
        "analysis:\n"
        "  tolerance: 0.05\n"
        "  metric:\n"
        "    _target_: tests.support.config_samples:RuntimePlaceholder\n"
        "    _inject_: {value: handle}\n"
        "  factory:\n"
        "    _target_: tests.support.config_samples:AddService\n"
        "    _partial_: true\n"
        "    right: 7\n"
        "other: {_target_: uninstalled_module:Missing}\n"
    )
    handle = object()
    result = ConfigEntrypoint(
        base_config_path=base,
        selected_objects={"chosen": "analysis.metric", "make": "analysis.factory"},
        runtime={"handle": handle},
    ).compose_args()
    before = json.dumps(result.to_dict())
    cfg = result.cfg
    assert cfg.analysis.tolerance == 0.05 and "chosen" not in cfg
    assert isinstance(cfg.analysis.metric, RuntimePlaceholder)
    assert cfg.analysis.metric is result.objects["chosen"]
    assert cfg["analysis"]["metric"] is result.cfg.analysis.metric
    assert cfg.analysis.metric.value is handle
    assert isinstance(cfg.analysis.factory, partial)
    assert cfg.analysis.factory is result.objects["make"]
    assert cfg.analysis.factory(1).total() == 8
    assert isinstance(cfg.other, ConfigView)
    declaration = result.composed_config.cfg.analysis.metric
    assert declaration._target_ == "tests.support.config_samples:RuntimePlaceholder"
    assert declaration._inject_.value == "handle"
    assert json.dumps(result.to_dict()) == before
    assert "cfg" not in result.to_dict()
    assert result.composed_config.fingerprint == compose_config(base).fingerprint


def test_selected_containers_keep_sections_and_target_identity(tmp_path: Path) -> None:
    base = tmp_path / "base.yaml"
    base.write_text(
        "analysis:\n"
        "  groups:\n"
        "    - name: first\n"
        "      metric: {_target_: 'tests.support.config_samples:AddService', left: 2}\n"
        "    - name: second\n"
        "  enabled: true\n"
        "steps:\n"
        "  - {_target_: 'tests.support.config_samples:AddService', left: 3}\n"
    )
    result = ConfigEntrypoint(
        base_config_path=base, selected_objects=["analysis", "steps"]
    ).compose_args()
    cfg = result.cfg
    assert isinstance(cfg.analysis, ConfigView)
    assert [g.name for g in cfg.analysis.groups] == ["first", "second"]
    metric = cfg.analysis.groups[0].metric
    assert isinstance(metric, AddService)
    assert metric is result.objects["analysis"]["groups"][0]["metric"]
    assert cfg.steps[0] is result.objects["steps"][0]
    assert cfg.steps[0].total() == 3
    with pytest.raises(TypeError):
        cfg.analysis.groups[0]["name"] = "changed"
    with pytest.raises(TypeError):
        cfg.steps[0] = None


@pytest.mark.parametrize("value", ["{key: 1}", "[1, 2]", "null"])
def test_target_return_values_are_opaque_and_never_rebuilt(
    tmp_path: Path, value: str
) -> None:
    reset_instantiate_probe_state()
    base = tmp_path / "base.yaml"
    base.write_text(
        "factory:\n"
        "  _target_: tests.support.config_samples:log_and_return\n"
        "  tag: built\n"
        f"  value: {value}\n"
    )
    result = ConfigEntrypoint(
        base_config_path=base, selected_objects=["factory"]
    ).compose_args()
    assert result.cfg.factory is result.objects["factory"]
    assert result.cfg["factory"] is result.objects["factory"]
    assert result.composed_config.cfg.factory.tag == "built"
    assert construction_event_log == ["built"]


def test_direct_selection_wins_inside_groups_and_first_alias_wins_ties(
    tmp_path: Path,
) -> None:
    base = tmp_path / "base.yaml"
    base.write_text(
        "group:\n"
        "  service: {_target_: 'tests.support.config_samples:AddService', left: 3}\n"
    )
    result = ConfigEntrypoint(
        base_config_path=base,
        selected_objects={
            "first": "group.service",
            "group": "group",
            "second": "group.service",
        },
    ).compose_args()
    service = result.cfg.group.service
    assert service is result.objects["first"]
    assert service is not result.objects["second"]
    assert service is not result.objects["group"]["service"]
