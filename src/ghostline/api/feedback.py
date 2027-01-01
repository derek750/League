"""What coaches think of the results. One JSON file each, kept as data: no search or model reads them."""

import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from ghostline import config
from ghostline.api.schemas import Feedback, FeedbackDraft


class UnknownFeedback(KeyError):
    """Nothing was saved under this id."""


class FeedbackStore:
    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or config.artifacts("viewer", "feedback")

    def add(self, draft: FeedbackDraft, version: str) -> Feedback:
        saved = Feedback(**dict(draft), id=uuid.uuid4().hex, saved_at=datetime.now(UTC).isoformat(), version=version)
        (self.folder / f"{saved.id}.json").write_text(saved.model_dump_json(indent=1))
        return saved

    def delete(self, feedback_id: str) -> None:
        path = self.folder / f"{feedback_id}.json"
        if not re.fullmatch(r"[0-9a-f]{32}", feedback_id) or not path.exists():  # an id is never a path
            raise UnknownFeedback(feedback_id)
        path.unlink()
