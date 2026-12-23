"""Resolve many independent variants of one trusted configuration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from pathlib import Path
import re

from .api import ComposedConfig, compose_config
from .digests import hash_bytes
from .errors import ConfigError, ConfigValidationError
from .interpolation import (
    _iter_interpolation_tokens,
    _snapshot_environment,
    resolve_interpolation,
)
from .overrides import apply_overrides, parse_overrides
from .plain import PlainData
from .provenance import ParsedOverride
from .recipes import RecipeCatalog
from .validation import validate_top_level_fields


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


_REFERENCE = re.compile(r"\$\{([a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*)\}", re.ASCII)
_Projection = tuple[dict[str, PlainData], bool]


def _independent(
    root: dict[str, PlainData], parts: tuple[str, ...], exclude: Sequence[str]
) -> bool:
    """Accept simple absolute references with both ends on the same side."""

    def inside(path: tuple[str, ...]) -> bool:
        return path[: len(parts)] == parts and (
            len(path) == len(parts) or path[len(parts)] not in exclude
        )

    def check(value: PlainData, path: tuple[str, ...]) -> bool:
        if isinstance(value, dict):
            return all(
                key not in {"_include_", "_recipe_"}
                and _literal(key)
                and check(child, (*path, key))
                for key, child in value.items()
            )
        if isinstance(value, list):
            return all(check(child, (*path, str(i))) for i, child in enumerate(value))
        if _literal(value):
            return True
        if not isinstance(value, str) or "\\" in value or parts[: len(path)] == path:
            return False
        # The scanner also yields nested tokens and skips unmatched openings.
        # Require full coverage and reject every non-simple expression.
        tokens = _iter_interpolation_tokens(value)
        if not tokens or len(tokens) != value.count("${"):
            return False
        for token, _ in tokens:
            if not (match := _REFERENCE.fullmatch(token)):
                return False
            target = tuple(match[1].split("."))
            # An ancestor may include selected and excluded values.
            if parts[: len(target)] == target or inside(path) != inside(target):
                return False
        return True

    return check(root, ())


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
        self._unresolved = base.unresolved
        self._recipes = bool(base.recipe_manifest)
        self._sections: dict[
            tuple[tuple[str, ...], tuple[str, ...]], _Projection | None
        ] = {}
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

    def _projection(
        self, parts: tuple[str, ...], exclude: tuple[str, ...]
    ) -> _Projection | None:
        key = parts, exclude
        if key not in self._sections:
            if self._recipes or not (
                self._static or _independent(self._unresolved, parts, exclude)
            ):
                self._sections[key] = None
            else:
                section: dict[str, PlainData] = _section(
                    self._unresolved, parts, exclude
                )
                interpolate = not self._static and not _literal(section)
                for parent in reversed(parts):
                    section = {parent: section}
                self._sections[key] = section, interpolate
        return self._sections[key]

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

        try:
            parsed = parse_overrides(overrides)
            if all(map(confined, parsed)):
                projection = self._projection(parts, tuple(exclude))
                if projection is not None:
                    template, interpolate = projection
                    updated = apply_overrides(template, parsed)
                    if interpolate:
                        updated = validate_top_level_fields(
                            resolve_interpolation(
                                updated, environment=self._environment
                            )
                        )
                    return _section(updated, parts, ())
        except ConfigError:
            # Recover the original authorship and combined override indices.
            pass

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
