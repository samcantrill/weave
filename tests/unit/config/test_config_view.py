"""Read-only config navigation and diagnostics."""

from collections.abc import Mapping

import pytest

from weave import ConfigView


def test_subsections_preserve_native_values_order_and_empty_containers() -> None:
    cfg = ConfigView(
        {
            "analysis": {
                "method": "pearson",
                "tolerance": 0.05,
                "iterations": 0,
                "enabled": False,
                "optional": None,
                "empty": {},
                "groups": [],
            }
        }
    )
    section = cfg.analysis
    assert isinstance(section, ConfigView)
    assert isinstance(section, Mapping)
    assert section is cfg["analysis"]
    assert list(section) == [
        "method",
        "tolerance",
        "iterations",
        "enabled",
        "optional",
        "empty",
        "groups",
    ]
    assert section.method == "pearson"
    assert section.tolerance == section["tolerance"] == 0.05
    assert type(section.iterations) is int and section.iterations == 0
    assert section.enabled is False
    assert section.optional is None
    assert section.get("optional", 1) is None
    assert section.get("missing", 1) == 1
    assert isinstance(section.empty, ConfigView) and not section.empty
    assert section.groups == ()


def test_literal_keys_and_mapping_methods_do_not_conflict() -> None:
    cfg = ConfigView(
        {
            "a.b": 1,
            "a": {"b": 2},
            "learning-rate": 3,
            "items": 4,
            "keys": 5,
            "get": 6,
            "class": 7,
        }
    )
    assert cfg["a.b"] == 1 and cfg.a.b == 2
    assert cfg["learning-rate"] == 3
    assert dict(cfg.items())["items"] == 4
    assert "keys" in cfg.keys() and cfg["keys"] == 5
    assert cfg.get("get") == 6
    assert cfg["class"] == 7


def test_missing_keys_report_the_section_and_never_print_values() -> None:
    cfg = ConfigView({"batch-one": [{"tolerance": "private-value"}]})
    section = cfg["batch-one"][0]
    with pytest.raises(AttributeError) as exc:
        _ = section.tolerence
    assert "$['batch-one'][0].tolerence" in str(exc.value)
    assert "Did you mean $['batch-one'][0].tolerance?" in str(exc.value)
    assert "private-value" not in str(exc.value) + repr(section)
    assert not hasattr(section, "missing")
    with pytest.raises(KeyError):
        _ = section["missing"]
    with pytest.raises(IndexError):
        _ = cfg["batch-one"][1]


def test_views_are_read_only_through_sequences_and_detached_from_source() -> None:
    data = {"groups": [{"scores": [[1, 2], [3]]}]}
    cfg = ConfigView(data)
    group = cfg.groups[0]
    assert isinstance(group, ConfigView)
    assert group.scores[-1][0] == 3
    with pytest.raises(AttributeError, match="read-only"):
        group.scores = []
    with pytest.raises(AttributeError, match="read-only"):
        del cfg.groups
    with pytest.raises(TypeError):
        group["scores"] = []
    with pytest.raises(TypeError):
        group.scores[0][0] = 99
    data["groups"][0]["scores"][0].append(0)
    assert group.scores[0] == (1, 2)
