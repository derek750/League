"""Scenes the coach has saved. One JSON file each, next to the other derived data."""

import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from ghostline import config
from ghostline.api.schemas import Scene, SceneDraft, SceneSummary
from ghostline.sketch import Sketch, parse


class UnknownScene(KeyError):
    """No scene has this id."""


class SceneStore:
    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or config.artifacts("viewer", "scenes")

    def all(self) -> list[SceneSummary]:
        """Last saved first."""
        scenes = [Scene.model_validate_json(p.read_text()) for p in self.folder.glob("*.json")]
        scenes.sort(key=lambda s: s.saved_at, reverse=True)
        return [SceneSummary(id=s.id, name=s.name, saved_at=s.saved_at) for s in scenes]

    def get(self, scene_id: str) -> Scene:
        return Scene.model_validate_json(self._existing(scene_id).read_text())

    def create(self, draft: SceneDraft) -> Scene:
        return self._write(uuid.uuid4().hex, draft)

    def replace(self, scene_id: str, draft: SceneDraft) -> Scene:
        self._existing(scene_id)
        return self._write(scene_id, draft)

    def delete(self, scene_id: str) -> None:
        self._existing(scene_id).unlink()

    def _existing(self, scene_id: str) -> Path:
        path = self.folder / f"{scene_id}.json"
        if not re.fullmatch(r"[0-9a-f]{32}", scene_id) or not path.exists():  # an id is never a path
            raise UnknownScene(scene_id)
        return path

    def _write(self, scene_id: str, draft: SceneDraft) -> Scene:
        fields = {name: getattr(draft, name) for name in SceneDraft.model_fields}
        scene = Scene(**fields, id=scene_id, saved_at=datetime.now(UTC).isoformat())
        new = self.folder / f"{scene_id}.new"  # so a crash never leaves half a scene
        new.write_text(scene.model_dump_json(indent=1))
        new.replace(self.folder / f"{scene_id}.json")
        return scene


def to_sketch(scene: SceneDraft) -> Sketch:
    """The part of a scene that search understands: visible players' paths, and the filters."""
    raw = {"name": scene.name, "seconds": scene.seconds, "contains": scene.contains, "us": [], "them": []}
    for p in scene.players:
        if p.hidden:
            continue
        path = sorted((k for k in p.path if k.t <= scene.seconds), key=lambda k: k.t) or p.path[:1]
        raw[p.team].append({"role": p.role, "path": [[k.u, k.v] for k in path], "times": [k.t for k in path]})
    sketch = parse(raw)
    sketch.clock = scene.clock
    return sketch
