from hashlib import sha256
from io import BytesIO

import pytest
from PIL import Image

from src.db import Database
from src.reference_images import MAX_REFERENCE_IMAGE_BYTES, validate_reference_image
from src.repository import ProjectReferenceRepository
from src.story_workflow import StoryWorkflow


def _png_bytes() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (4, 3), color=(20, 40, 60)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_reference_image_validation_and_project_library(tmp_path):
    database = Database(tmp_path / "cinema.db")
    project_id = StoryWorkflow(database).create_project("Film", "Source.")
    repository = ProjectReferenceRepository(database)
    image_data = _png_bytes()
    details = validate_reference_image(image_data)

    reference_id = repository.add_image(
        project_id,
        "lighting.png",
        str(details["media_type"]),
        str(details["sha256"]),
        "lighting",
        "Soft window light",
        image_data,
    )

    assert reference_id is not None
    assert details["width"] == 4
    assert details["height"] == 3
    assert repository.list_images(project_id, "window")[0]["image_data"] == image_data
    assert (
        repository.add_image(
            project_id,
            "renamed.png",
            str(details["media_type"]),
            str(details["sha256"]),
            "lighting",
            "",
            image_data,
        )
        is None
    )


def test_reference_image_rejects_invalid_bytes_and_mismatched_hash(tmp_path):
    with pytest.raises(ValueError, match="not a valid supported image"):
        validate_reference_image(b"not an image")

    database = Database(tmp_path / "cinema.db")
    project_id = StoryWorkflow(database).create_project("Film", "Source.")
    with pytest.raises(ValueError, match="checksum"):
        ProjectReferenceRepository(database).add_image(
            project_id,
            "lighting.png",
            "image/png",
            sha256(b"wrong").hexdigest(),
            "lighting",
            "",
            _png_bytes(),
        )


def test_reference_image_enforces_upload_size_limit():
    with pytest.raises(ValueError, match="10 MB or smaller"):
        validate_reference_image(b"x" * (MAX_REFERENCE_IMAGE_BYTES + 1))
