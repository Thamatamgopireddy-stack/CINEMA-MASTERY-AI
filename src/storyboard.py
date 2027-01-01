import base64
import re
from dataclasses import dataclass
from pathlib import Path

import httpx
from PIL import Image


@dataclass(frozen=True)
class ScreenplayShot:
    scene_number: int
    scene_heading: str
    shot_number: str
    scene_text: str
    shot_text: str
    shot_heading: str


@dataclass(frozen=True)
class ScreenplayScene:
    scene_number: int
    heading: str
    complete_text: str
    shots: tuple[ScreenplayShot, ...]


@dataclass(frozen=True)
class StoryboardFrame:
    scene_number: int
    shot_number: str
    visual_description: str
    camera_framing: str
    camera_movement: str
    character_positions: str
    background_details: str
    lighting: str
    continuity_notes: str
    image_prompt: str
    panel_number: int = 1
    camera_angle: str = ""
    camera_position: str = ""
    lens_suggestion: str = ""
    body_language: str = ""
    composition: str = ""
    screen_direction: str = ""
    emotional_purpose: str = ""
    scene_heading: str = ""
    source_shot_text: str = ""
    character_design_reference: str = ""
    scene_emotional_purpose: str = ""
    scene_visual_information: str = ""
    screenplay_stage_id: int | None = None
    screenplay_revision: int = 0


SCENE_HEADING_RE = re.compile(
    r"^\s*(?:(?:#{1,4}\s*)?scene\s+(\d+)\b[^\n]*|"
    r"(INT\.|EXT\.|INT/EXT\.|EXT/INT\.|I/E\.)\s*.+)$",
    re.IGNORECASE,
)
SHOT_HEADING_RE = re.compile(
    r"^\s*(?:(?:#{1,6}\s*)|(?:\*\*)?)shot\s+([A-Z]?\d+[A-Z]?)"
    r"(?:\s*[-:.)]\s*|\s+)?(.*?)(?:\*\*)?\s*$",
    re.IGNORECASE,
)


def parse_approved_screenplay(text: str) -> list[ScreenplayScene]:
    """Parse explicit scene headings and shot labels; never synthesize shots."""
    lines = text.splitlines()
    raw_scenes: list[tuple[str, list[str]]] = []
    current_heading: str | None = None
    current_lines: list[str] = []

    for line in lines:
        match = SCENE_HEADING_RE.match(line)
        if match:
            if current_heading is not None:
                raw_scenes.append((current_heading, current_lines))
            current_heading = line.strip().lstrip("#").strip()
            current_lines = []
        elif current_heading is not None:
            current_lines.append(line)

    if current_heading is not None:
        raw_scenes.append((current_heading, current_lines))

    scenes: list[ScreenplayScene] = []
    seen_scene_numbers: set[int] = set()
    for scene_index, (heading, scene_lines) in enumerate(raw_scenes, start=1):
        explicit_scene = re.match(r"^scene\s+(\d+)\b", heading, re.IGNORECASE)
        scene_number = int(explicit_scene.group(1)) if explicit_scene else scene_index
        if scene_number in seen_scene_numbers:
            raise ValueError(
                f"Duplicate screenplay scene number {scene_number}; resolve it in the "
                "screenplay before storyboarding."
            )
        seen_scene_numbers.add(scene_number)
        complete_text = "\n".join([heading, *scene_lines]).strip()
        shot_markers: list[tuple[int, str, str, str]] = []
        for line_index, line in enumerate(scene_lines):
            shot_match = SHOT_HEADING_RE.match(line)
            if shot_match:
                shot_markers.append(
                    (
                        line_index,
                        shot_match.group(1).upper(),
                        shot_match.group(2).strip(),
                        line.strip(),
                    )
                )
        shot_numbers = [marker[1] for marker in shot_markers]
        if len(shot_numbers) != len(set(shot_numbers)):
            duplicate = next(
                number
                for number in shot_numbers
                if shot_numbers.count(number) > 1
            )
            raise ValueError(
                f"Duplicate shot number {duplicate} in scene {scene_number}; resolve it "
                "in the screenplay before storyboarding."
            )

        shots: list[ScreenplayShot] = []
        for marker_index, (line_index, shot_number, label, shot_heading) in enumerate(
            shot_markers
        ):
            end = (
                shot_markers[marker_index + 1][0]
                if marker_index + 1 < len(shot_markers)
                else len(scene_lines)
            )
            shot_text = "\n".join(scene_lines[line_index + 1 : end]).strip()
            if label:
                shot_text = f"{label}\n{shot_text}".strip()
            shots.append(
                ScreenplayShot(
                    scene_number=scene_number,
                    scene_heading=heading,
                    shot_number=shot_number,
                    scene_text=complete_text,
                    shot_text=shot_text,
                    shot_heading=shot_heading,
                )
            )

        scenes.append(
            ScreenplayScene(
                scene_number=scene_number,
                heading=heading,
                complete_text=complete_text,
                shots=tuple(shots),
            )
        )
    return scenes


class ImageProvider:
    """Unconfigured provider: prompts can be saved but no image is claimed."""

    def generate(self, prompt: str, output_path: str | None = None) -> str:
        return "PROMPT_ONLY"


class ConfiguredImageProvider(ImageProvider):
    """Generic provider adapter expecting image_base64 or image_url JSON output."""

    def __init__(self, api_url: str, api_key: str, provider_name: str) -> None:
        if not api_url.strip() or not api_key.strip():
            raise ValueError("Image provider URL and API key are both required.")
        self.api_url = api_url
        self.api_key = api_key
        self.provider_name = provider_name

    def generate(self, prompt: str, output_path: str | None = None) -> str:
        if output_path is None:
            raise ValueError("An output path is required for image generation.")
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            response = httpx.post(
                self.api_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"prompt": prompt},
                timeout=(10.0, 120.0),
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise RuntimeError(
                f"Image provider '{self.provider_name}' request failed: {error}"
            ) from error

        image_data = payload.get("image_base64") if isinstance(payload, dict) else None
        image_url = payload.get("image_url") if isinstance(payload, dict) else None
        if image_data:
            try:
                destination.write_bytes(base64.b64decode(image_data, validate=True))
            except (ValueError, OSError) as error:
                raise RuntimeError("Image provider returned invalid base64 image data.") from error
        elif image_url:
            try:
                image_response = httpx.get(str(image_url), timeout=(10.0, 60.0))
                image_response.raise_for_status()
                content_type = image_response.headers.get("content-type", "")
                if not content_type.startswith("image/"):
                    raise RuntimeError("Image URL did not return an image content type.")
                destination.write_bytes(image_response.content)
            except (httpx.HTTPError, OSError) as error:
                raise RuntimeError(f"Could not download generated image: {error}") from error
        else:
            raise RuntimeError(
                "Image provider response must contain image_base64 or image_url."
            )

        if not destination.is_file() or destination.stat().st_size == 0:
            raise RuntimeError("Image provider returned an empty image.")
        try:
            with Image.open(destination) as image:
                image.verify()
        except (OSError, ValueError) as error:
            destination.unlink(missing_ok=True)
            raise RuntimeError("Image provider response is not a valid image file.") from error
        return "GENERATED"


def build_graphite_prompt(
    frame: StoryboardFrame,
    character_design_reference: str = "",
) -> str:
    character_reference = (
        character_design_reference
        or frame.character_design_reference
        or (
            "Use only approved character references; unknown appearance is "
            "intentionally unspecified."
        )
    )
    return (
        "Professional black-and-white graphite pencil storyboard panel. "
        "Visible hand-drawn pencil strokes, realistic human anatomy, cinematic "
        "composition, accurate perspective, production storyboard sketch. "
        "Not cartoon, not anime, no colour, no coloured illustration, not a "
        "photorealistic finished movie frame. One separate panel only; do not combine "
        "unrelated shots. "
        f"Panel {frame.panel_number}, scene {frame.scene_number}, shot {frame.shot_number}. "
        f"Scene heading: {frame.scene_heading}. "
        f"Complete-scene emotional purpose: {frame.scene_emotional_purpose}. "
        f"Complete-scene essential visual information: {frame.scene_visual_information}. "
        f"Visual information/action: {frame.visual_description}. "
        f"Shot size: {frame.camera_framing}. Camera angle: {frame.camera_angle}. "
        f"Camera position: {frame.camera_position}. Lens suggestion: {frame.lens_suggestion}. "
        f"Character positions: {frame.character_positions}. "
        f"Body language: {frame.body_language}. "
        f"Background: {frame.background_details}. Lighting: {frame.lighting}. "
        f"Composition: {frame.composition}. Screen direction: {frame.screen_direction}. "
        f"Camera movement: {frame.camera_movement}. "
        f"Emotional purpose: {frame.emotional_purpose}. "
        f"Continuity: {frame.continuity_notes}. "
        f"Consistent character design reference: {character_reference} "
        f"Source screenplay shot: {frame.source_shot_text}"
    )
