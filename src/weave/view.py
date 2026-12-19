"""Read-only navigation of resolved configuration and selected target results."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from difflib import get_close_matches
from types import MappingProxyType
from typing import Any

from .plain import PlainData
from .source_maps import ConfigPath, format_config_path

_UNSELECTED = object()


class ConfigView(Mapping[str, Any]):
    """A read-only snapshot of a config section. Brackets always use literal keys."""

    __slots__ = ("_data", "_path")
    _data: Mapping[str, Any]
    _path: ConfigPath

    def __init__(
        self,
        data: Mapping[str, PlainData],
        *,
        _path: ConfigPath = (),
        _selected: Mapping[ConfigPath, object] | None = None,
        _runtime: Any = _UNSELECTED,
    ) -> None:
        children = {
            key: _view_node(
                value,
                (*_path, key),
                _selected,
                _runtime[key] if _runtime is not _UNSELECTED else _UNSELECTED,
            )
            for key, value in data.items()
        }
        object.__setattr__(self, "_data", MappingProxyType(children))
        object.__setattr__(self, "_path", _path)

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __getattr__(self, name: str) -> Any:
        if name in self._data:
            return self._data[name]
        path = format_config_path((*self._path, name))
        message = f"Configuration path {path} does not exist."
        matches = get_close_matches(name, self._data, n=1)
        if matches:
            message += f" Did you mean {format_config_path((*self._path, matches[0]))}?"
        raise AttributeError(message)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("ConfigView is read-only")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("ConfigView is read-only")

    def __repr__(self) -> str:
        return f"ConfigView({format_config_path(self._path)})"


def _view_node(
    value: PlainData,
    path: ConfigPath,
    selected: Mapping[ConfigPath, object] | None,
    runtime: Any,
) -> Any:
    # A more specific selection wins over a recursively instantiated container.
    if selected is not None:
        runtime = selected.get(path, runtime)
    if isinstance(value, dict):
        # The declaration identifies the boundary, even for a factory returning
        # a dict, a list or None. Never inspect or wrap a target's return value.
        if runtime is not _UNSELECTED and "_target_" in value:
            return runtime
        return ConfigView(value, _path=path, _selected=selected, _runtime=runtime)
    if isinstance(value, list):
        return tuple(
            _view_node(
                child,
                (*path, index),
                selected,
                runtime[index] if runtime is not _UNSELECTED else _UNSELECTED,
            )
            for index, child in enumerate(value)
        )
    return value
