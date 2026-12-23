"""Resolve many independent variants of one trusted configuration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from pathlib import Path

from .api import ComposedConfig, compose_config
from .digests import hash_bytes
from .errors import ConfigValidationError
from .interpolation import _snapshot_environment
from .overrides import apply_overrides, parse_overrides
from .plain import PlainData
from .provenance import ParsedOverride
from .recipes import RecipeCatalog


def _literal(value: PlainData) -> bool:
    """Even an escaped expression can be interpreted differently after a copy."""
    if isinstance(value, str):
        return "${" not in value and value != "???"
    if isinstance(value, list):
        return all(_literal(item) for item in value)
    if isinstance(value, dict):
        return all(
            key not in {"_include_", "_recipe_"} and _literal(key) and _literal(item)
            for key, item in value.items()
        )
    return True


def _section(
    root: dict[str, PlainData], parts: tuple[str, ...], exclude: Sequence[str]
) -> dict[str, PlainData]:
    node = root
    for key in parts:
        child = node.get(key)
        if not isinstance(child, dict):
            raise ConfigValidationError(f"Expected a mapping at {'.'.join(parts)}")
        node = child
    return {k: v for k, v in node.items() if k not in exclude}


class PreparedConfig:
    """One composition environment. Each resolve returns independent plain data."""

    def __init__(
        self,
        config_path: str | Path,
        overlays: Sequence[str | Path],
        overrides: Sequence[str],
        recipe_catalog: RecipeCatalog | None,
        environment: Mapping[str, str] | None,
    ):
        self._environment = _snapshot_environment(environment)
        self._path = Path(config_path).absolute()
        self._overlays = tuple(Path(p).absolute() for p in overlays)
        self._overrides = tuple(overrides)
        self._catalog = recipe_catalog
        self._sources: dict[Path, str] = {}
        base = self._compose(())
        self._base = base.resolved
        self._static = (
            not base.recipe_manifest
            and _literal(base.unresolved)
            and base.unresolved == base.resolved
        )

    def _compose(self, overrides: Sequence[str]) -> ComposedConfig:
        result = compose_config(
            self._path,
            overlays=self._overlays,
            overrides=(*self._overrides, *overrides),
            recipe_catalog=self._catalog,
            environment=self._environment,
        )
        for source in result.source_artifacts:
            if source.kind in {"base", "overlay", "include"}:
                path = Path(source.path)
                if (
                    self._sources.setdefault(path, source.content_digest)
                    != source.content_digest
                ):
                    raise ConfigValidationError(
                        f"Configuration changed during preparation: {path}"
                    )
        return result

    def verify_unchanged(self) -> None:
        """Recheck every file used by the base and any recomposed variants."""
        for path, expected in self._sources.items():
            if hash_bytes(path.read_bytes()) != expected:
                raise ConfigValidationError(
                    f"Configuration changed during preparation: {path}"
                )

    def resolve(
        self,
        *,
        overrides: Sequence[str] = (),
        select: str | None = None,
        exclude: Sequence[str] = (),
    ) -> dict[str, PlainData]:
        """Return a mapping as if composed with shared, then additional overrides.

        Selection uses a dotted mapping path. Exclusions name immediate children.
        A call cannot change the defaults or the result of any other call.
        """
        parts = () if select is None else tuple(select.split("."))
        if any(not key for key in parts) or isinstance(exclude, str):
            raise ConfigValidationError(
                "Expected a mapping path and a sequence of excluded keys"
            )
        if not overrides:
            return deepcopy(_section(self._base, parts, exclude))

        # Only literal updates confined to the projection commute with selection.
        # Keep the original path for strict override checks and diagnostics.
        def confined(item: ParsedOverride) -> bool:
            path = tuple(item.path.split("."))
            return (
                item.operation == "update"
                and path[-1] != "_include_"
                and path[: len(parts)] == parts
                and len(path) > len(parts)
                and path[len(parts)] not in exclude
                and _literal(item.value)
            )

        parsed = parse_overrides(overrides)
        if self._static and all(map(confined, parsed)):
            projected: dict[str, PlainData] = _section(self._base, parts, exclude)
            for key in reversed(parts):
                projected = {key: projected}
            return _section(apply_overrides(projected, parsed), parts, ())

        # Interpolation may cross the selected boundary in either direction.
        # Includes and recipes also run before ordinary overrides.
        return _section(self._compose(overrides).resolved, parts, exclude)


def prepare_config(
    config_path: str | Path,
    overlays: Sequence[str | Path] = (),
    overrides: Sequence[str] = (),
    recipe_catalog: RecipeCatalog | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> PreparedConfig:
    """Prepare shared configuration for repeated resolution within one operation."""
    return PreparedConfig(config_path, overlays, overrides, recipe_catalog, environment)
