# Basic Config Composition

This example demonstrates the public `compose_config` API without recipes,
includes, target instantiation, or pipeline execution:

- base YAML plus overlay YAML
- ordinary update and add overrides
- dot access to settings, list elements and read-only sections
- `resolved`, `unresolved`, and `redacted` data

## Public Python Surface

Bind `cfg = composed.cfg` after calling `weave.compose_config`. The script
reads the first tag with `cfg.pipeline.tags[0]` and passes just
`cfg.pipeline.checks` to `describe_checks`. The function reads `checks.enabled`
from the base file and `checks.threshold` from the overlay.

Run from the repository root:

```sh
uv run python examples/config-composition/basic/compose_basic.py
```
