"""Measure preparation and projected variants independently. Run with uv run python tools/benchmark_prepared.py."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from weave import prepare_config


def benchmark(path: Path, size: int, mode: str) -> None:
    job = {"i": 0, "candidates": list(range(size))}
    report: dict[str, object] = {"n": size}
    if mode == "local":
        job["mirror"] = "${job.i}"
    if mode == "unrelated":
        report["label"] = "${report.n}"
    if mode == "embedded":
        report["label"] = "run-${report.n}"
    path.write_text(json.dumps({"job": job, "report": report}))
    start = perf_counter()
    prepared = prepare_config(path)
    ready = perf_counter()
    for i in range(size):
        item = prepared.resolve(
            select="job", exclude=("candidates",), overrides=[f"job.i={i}"]
        )
        assert item == ({"i": i, "mirror": i} if mode == "local" else {"i": i})
    prepared.verify_unchanged()
    print(
        json.dumps(
            dict(
                mode=mode,
                size=size,
                prepare=ready - start,
                resolve=perf_counter() - ready,
            )
        )
    )


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        for count in (12, 64, 128, 512):
            for kind in ("literal", "unrelated", "embedded", "local"):
                benchmark(Path(folder) / "test.yaml", count, kind)
