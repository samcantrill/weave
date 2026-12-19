"""Compose base and overlay YAML with ordinary overrides."""

from __future__ import annotations

from pathlib import Path
from pprint import pprint

from weave import ConfigView, compose_config


HERE = Path(__file__).resolve().parent


def describe_checks(checks: ConfigView) -> str:
    return f"threshold {checks.threshold}" if checks.enabled else "disabled"


def main() -> None:
    composed = compose_config(
        HERE / "base.yaml",
        overlays=(HERE / "overlay.yaml",),
        overrides=(
            "settings.batch_size=8",
            "+settings.note=added-by-override",
            '+pipeline.tags=["composition","smoke"]',
        ),
    )

    cfg = composed.cfg
    assert cfg.settings.batch_size == 8
    assert cfg.pipeline.tags[0] == "composition"
    assert cfg.pipeline.checks["threshold"] == 0.95
    print("first tag", cfg.pipeline.tags[0])
    print("checks", describe_checks(cfg.pipeline.checks))
    print("report", cfg.pipeline.output_uri)

    print("resolved pipeline:")
    pprint(composed.resolved["pipeline"], sort_dicts=True)
    print("unresolved pipeline:")
    pprint(composed.unresolved["pipeline"], sort_dicts=True)
    print("redacted settings:")
    pprint(composed.redacted["settings"], sort_dicts=True)


if __name__ == "__main__":
    main()
