from __future__ import annotations

from typing import Protocol


class PassageSearch(Protocol):
    def keyword_search(self, query: str, limit: int = 10) -> list[dict]: ...


APPROACHES = (
    {
        "id": "emotion_driven",
        "name": "Emotion-Driven Cinematic Screenplay",
        "description": (
            "Prioritise relationships, emotional change, performance and meaningful silence."
        ),
        "presentation": "Organise existing events around character reactions and emotional turns.",
        "strengths": "Can deepen audience connection without adding plot events.",
        "weaknesses": "May feel slow if emotional beats repeat without changing the situation.",
        "audience_experience": "Intimate and character-focused.",
        "character_treatment": "Track only source-supported relationships and choices.",
        "emotional_scenes": "Use behaviour, pauses and reactions before explanatory dialogue.",
        "suspense_treatment": (
            "Preserve source suspense, but let character response carry the beat."
        ),
        "visual_style": "Observational framings, expressive close shots and motivated stillness.",
        "dialogue_style": (
            "Natural, character-specific dialogue; retain source wording where supplied."
        ),
        "pacing": "Allow emotional beats to breathe while removing repeated information.",
        "cinematography": "Use framing distance and movement to reflect approved emotional shifts.",
        "preservation": "No new relationship, motivation, plot event or ending is assumed.",
    },
    {
        "id": "mystery_driven",
        "name": "Mystery-Driven Screenplay",
        "description": (
            "Emphasise source-supported questions, clues, reveals and audience curiosity."
        ),
        "presentation": (
            "Arrange existing information to control when the audience learns each fact."
        ),
        "strengths": "Can make confirmed unknowns and reveals feel purposeful.",
        "weaknesses": "Does not work if the source has no mystery; withholding facts can confuse.",
        "audience_experience": "Curious and alert to changes in the available evidence.",
        "character_treatment": (
            "Keep actions and knowledge consistent with what the source establishes."
        ),
        "emotional_scenes": "Use emotional reactions as consequences of verified reveals.",
        "suspense_treatment": (
            "Plant only clues already present in the source; flag additions for approval."
        ),
        "visual_style": (
            "Selective framing and information-bearing details, without invented clues."
        ),
        "dialogue_style": (
            "Restrained exposition; do not make characters conceal facts without source support."
        ),
        "pacing": "Build questions and payoffs from existing incidents only.",
        "cinematography": "Use point of view and frame information to support approved reveals.",
        "preservation": "No mystery, clue, reveal or twist is added unless explicitly approved.",
    },
    {
        "id": "visual_storytelling",
        "name": "Visual Storytelling Screenplay",
        "description": (
            "Prioritise visible action, composition, atmosphere and economical dialogue."
        ),
        "presentation": "Translate source-supported actions into clear, shootable visual beats.",
        "strengths": "Encourages image-led scenes and reduces unnecessary explanation.",
        "weaknesses": (
            "Can obscure meaning if essential context exists only in the source dialogue."
        ),
        "audience_experience": "Immersive, image-led and attentive to visual details.",
        "character_treatment": (
            "Show established choices through blocking and behaviour, not invented backstory."
        ),
        "emotional_scenes": (
            "Use gesture, distance, objects and silence only when the source supports them."
        ),
        "suspense_treatment": (
            "Use composition to present existing uncertainty, not manufacture it."
        ),
        "visual_style": "Purposeful composition, motivated light and consistent screen geography.",
        "dialogue_style": "Keep essential source dialogue; reduce only after user approval.",
        "pacing": "Let images carry meaning, but keep each beat connected to the story.",
        "cinematography": (
            "Use shot size, angle, movement, light and focus for a stated story purpose."
        ),
        "preservation": "Visual proposals remain suggestions and cannot change source events.",
    },
    {
        "id": "balanced_cinematic",
        "name": "Balanced Commercial Cinematic Screenplay",
        "description": (
            "Balance pace, emotion, suspense and entertainment using elements "
            "present in the source."
        ),
        "presentation": "Give each confirmed story beat a clear setup, progression and payoff.",
        "strengths": "Offers tonal variety while keeping scene purpose visible.",
        "weaknesses": "Can become unfocused if every possible element receives equal weight.",
        "audience_experience": "Accessible, engaging and varied in rhythm.",
        "character_treatment": "Keep each character's identity and motivation source-grounded.",
        "emotional_scenes": "Place emotional beats where confirmed events create them.",
        "suspense_treatment": (
            "Use suspense only where supported by source events or approved suggestions."
        ),
        "visual_style": "Mix clear establishing images, expressive close shots and legible action.",
        "dialogue_style": "Natural, concise dialogue in the selected output language.",
        "pacing": "Alternate scene energy only when the story's event order supports it.",
        "cinematography": "Choose coverage and movement to serve each approved scene objective.",
        "preservation": (
            "Romance, friendship, action and comedy are not inserted unless present or approved."
        ),
    },
)

KNOWLEDGE_TOPICS = (
    ("Story structure", "story structure sequence act"),
    ("Scene construction", "scene objective conflict turning point"),
    ("Character development", "character motivation arc"),
    ("Dialogue and subtext", "dialogue subtext screenplay"),
    ("Visual storytelling", "visual storytelling image action"),
    ("Screenplay craft", "screenplay format scene transition"),
)


def screenplay_approaches() -> list[dict[str, str]]:
    return [dict(approach) for approach in APPROACHES]


def retrieve_screenplay_references(
    repository: PassageSearch,
    limit_per_topic: int = 2,
) -> list[dict[str, str | int | None]]:
    if limit_per_topic < 1:
        raise ValueError("limit_per_topic must be positive")

    references: list[dict[str, str | int | None]] = []
    seen: set[tuple[int | None, int | None]] = set()
    for topic, query in KNOWLEDGE_TOPICS:
        for match in repository.keyword_search(query, limit=limit_per_topic):
            key = (match.get("document_id"), match.get("passage_number"))
            if key in seen:
                continue
            seen.add(key)
            page_start = match.get("page_start")
            page_end = match.get("page_end")
            if page_start and page_end and page_start != page_end:
                location = f"Pages {page_start}-{page_end}"
            elif page_start:
                location = f"Page {page_start}"
            else:
                location = match.get("section_title") or "Location unavailable"
            references.append(
                {
                    "title": str(match.get("title") or "Untitled"),
                    "author": match.get("author") or "Author not recorded",
                    "concept": topic,
                    "location": str(location),
                    "passage": str(match.get("text") or ""),
                    "application": (
                        f"Retrieved as a reference for {topic.lower()}. "
                        "A story-specific application still requires human review."
                    ),
                    "document_id": match.get("document_id"),
                    "passage_number": match.get("passage_number"),
                }
            )
    return references
