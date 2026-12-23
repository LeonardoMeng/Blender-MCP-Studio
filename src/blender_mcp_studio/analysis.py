"""Internal format registry. Adapters receive streams, never a path resolver."""

from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import BinaryIO, Callable, Protocol

from .glb_reader import GLBReader
from .scene_graph import build_graph
from .geometry import measure
from .animations import measure_animations
from .rig import measure_rig
from .materials import SUPPORTED_EXTENSIONS, measure_materials


@dataclass(frozen=True)
class Limits:
    file_bytes: int = 256 << 20
    json_bytes: int = 8 << 20
    decoded_bytes: int = 256 << 20
    depth: int = 256
    seconds: float = 10
    animation_values: int = 1_000_000
    image_bytes: int = 64 << 20
    rig_work: int = 4_000_000
    rig_items: int = 250_000
    geometry_work: int = 8_000_000
    graph_items: int = 50_000
    items: int = 250_000


@dataclass
class Report:
    format: str
    analyzer: str | None
    status: str = "valid"
    diagnostics: list[dict] = field(default_factory=list)
    dependencies: list[dict] = field(default_factory=list)
    facts: dict = field(default_factory=dict)

    def issue(self, status, location, reason):
        order = ("valid", "unknown", "unsupported", "skipped", "invalid")
        promoted = order.index(status) > order.index(self.status)
        if promoted:
            self.status = status
        if len(self.diagnostics) < 100:
            self.diagnostics.append(
                dict(status=status, location=location, reason=reason)
            )
        else:
            self.facts["diagnostics_truncated"] = True
            if promoted:
                self.diagnostics[-1] = dict(
                    status=status, location=location, reason=reason
                )


class Adapter(Protocol):
    version: str

    def __call__(
        self,
        stream: BinaryIO,
        report: Report,
        limits: Limits,
        checkpoint: Callable[[], None],
    ) -> None: ...


def analyze(
    name,
    stream,
    *,
    structure=False,
    geometry=False,
    rig=False,
    materials=False,
    animations=False,
    limits=Limits(),
    checkpoint=lambda: None,
):
    suffix = PurePosixPath(name).suffix.lower()
    adapter = registry(structure, geometry, rig, materials, animations).get(suffix)
    report = Report(suffix.lstrip("."), adapter.version if adapter else None)
    if not adapter:
        report.issue("unsupported", "format", "No registered reader")
    else:
        adapter(stream, report, limits, checkpoint)
    return vars(report)


def registry(structure, geometry, rig=False, materials=False, animations=False):
    modules = {}
    if geometry:
        modules["geometry"] = measure
    if rig:
        modules["rig"] = measure_rig
    if materials:
        modules["materials"] = measure_materials
    if animations:
        modules["animations"] = measure_animations
    supported = SUPPORTED_EXTENSIONS if materials else frozenset()
    return {
        ".glb": GLBReader(
            build_graph if structure or modules else None, modules, supported
        )
    }
