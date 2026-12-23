# weave

`weave` is a typed Python configuration authoring library for trusted projects.
It composes YAML, overlays, includes, recipes, interpolation, commandless config
args, and `_target_` object graphs into audited plain data and optional Python
objects. A separate call-scoped structural pass can replace explicit runtime
directives after composition and before object construction.

The package imports as `weave`:

```python
from weave import (
    ConfigEntrypoint,
    ConfigView,
    compose_config,
    compose_config_from_args,
    instantiate,
    resolve_structural,
)
```

## Read a configuration

Use `.cfg` to read settings after composition. Try this from the repository
root with the [example configuration](examples/project-cli-argv/configs/experiment.yaml).

```python
from weave import compose_config

result = compose_config("examples/project-cli-argv/configs/experiment.yaml")
cfg = result.cfg
analysis = cfg.analysis                 # Read-only section
assert analysis.tolerance == 0.05
assert analysis.groups[0].name == "baseline"
assert analysis["tolerance"] == cfg.analysis.tolerance
assert cfg.service._target_ == "services:AdapterService"
```

Reading a setting never constructs an object. When you explicitly select
`service` with `ConfigEntrypoint`, `result.cfg.service` returns the instance
and `result.composed_config.cfg.service` still shows the declaration.
See [dot access](docs/features/config-composition.md#dot-access) and the
[runnable adapter](examples/project-cli-argv/).

## Repeated configuration variants

When many variants change a small section, prepare the shared settings once.
Each call returns an independent dictionary. Selection uses a dotted mapping
path. Exclude large child mappings or lists that the caller does not need.

```python
from weave import prepare_config

prepared = prepare_config("examples/project-cli-argv/configs/experiment.yaml")
for tolerance in (0.01, 0.05):
    settings = prepared.resolve(
        select="analysis",
        exclude=("groups",),
        overrides=[f"analysis.tolerance={tolerance}"],
    )
    assert settings["tolerance"] == tolerance
prepared.verify_unchanged()
```

Literal updates within the selection copy only that section. Includes already
expanded into static values can be reused. Simple absolute references such as
`${analysis.tolerance}` and `run-${report.name}` are resolved within the section when no
references cross its boundary in either direction. Other expressions, recipes,
additions, include changes and external updates use full composition with
the original environment snapshot. Shared overrides precede each variant.
Keep a prepared configuration local to one operation. Call
`verify_unchanged()` before accepting the results to recheck the base,
overlay and included files. Use `compose_config` when you need each variant's
full provenance, redaction or artifact fingerprint.

## Features

- YAML loading with duplicate-key checks and plain-data validation.
- Base configs, overlay files, strict dot-path overrides, and explicit `+` adds.
- Recursive `_include_` composition and `_replace_: true` mapping replacement.
- OmegaConf interpolation with a narrow resolver policy.
- Trusted recipes, recipe catalogs, recipe manifests, and recipe plugin loading.
- Trusted `_target_` object graph instantiation with `_args_`, `_partial_`, and `_inject_`.
- Redaction, provenance, source maps, composition manifests, source artifacts,
  raw source snapshot records, and artifact-safe config fingerprints.
- Project-owned adapter helpers through `ConfigEntrypoint` and
  `compose_config_from_args(...)`; `weave` does not own project commands.
- Optional selected-object instantiation for explicitly selected trusted config
  paths.
- Call-scoped `_resolve_` replacement with immutable requests, exact resolver
  versions, safe ordered records, and no global resolver registry.
- Structured config errors with plain-data context payloads.

`weave` treats authored configs as trusted project code. It is not a workflow
engine, does not execute pipeline stages, and does not provide an untrusted
configuration sandbox.

## Development

```sh
uv sync --all-groups
make validate-pr
make test-summary
```

Useful focused targets:

```sh
make test
make test-examples
make lint
make typecheck
make build
```

Examples live in [`examples/`](examples/README.md). Tests live in [`tests/`](tests/).
Design and roadmap notes live in [`docs/`](docs/).
