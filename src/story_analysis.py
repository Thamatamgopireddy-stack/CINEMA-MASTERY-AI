import re
from dataclasses import dataclass


@dataclass(frozen=True)
class StoryFinding:
    status: str
    fact_type: str
    content: str


LANGUAGE_PATTERNS = {
    "Telugu": re.compile(r"[\u0c00-\u0c7f]"),
    "English": re.compile(r"[A-Za-z]{3,}"),
}

_WORD_PATTERN = re.compile(r"[A-Za-z]+")
_TELUGU_LATIN_WORDS = {
    "aagu",
    "avuthundi",
    "avutundi",
    "cheppu",
    "cheyyi",
    "chey",
    "enduku",
    "ela",
    "em",
    "enti",
    "ee",
    "ga",
    "gurinchi",
    "kani",
    "kuda",
    "laga",
    "ledu",
    "lo",
    "marchu",
    "meeru",
    "mana",
    "manam",
    "na",
    "nee",
    "nenu",
    "ni",
    "tho",
    "undali",
    "undhi",
    "undi",
    "undadu",
    "vadu",
    "vaadu",
    "vastundi",
    "velladu",
    "vellu",
}
_STRONG_TELUGU_LATIN_WORDS = {
    "avuthundi",
    "avutundi",
    "cheppu",
    "cheyyi",
    "chey",
    "marchu",
    "undali",
    "undhi",
    "undadu",
    "velladu",
    "vellu",
}


def detect_language(text: str) -> str:
    has_telugu = bool(LANGUAGE_PATTERNS["Telugu"].search(text))
    words = [word.lower() for word in _WORD_PATTERN.findall(text)]
    has_english = any(len(word) >= 3 for word in words)
    if has_telugu:
        return "Telugu-English" if has_english else "Telugu"
    transliterated = [word for word in words if word in _TELUGU_LATIN_WORDS]
    has_tenglish = bool(transliterated) and (
        len(transliterated) >= 2
        or any(word in _STRONG_TELUGU_LATIN_WORDS for word in transliterated)
    )
    if has_tenglish:
        return "Tenglish"
    return "English"


def analyse_story(text: str) -> list[StoryFinding]:
    clean = text.strip()
    findings: list[StoryFinding] = []
    if not clean:
        findings.append(StoryFinding("UNRESOLVED", "Source", "No story text was supplied."))
        return findings

    normalized = " ".join(clean.split())
    findings.append(
        StoryFinding(
            "ORIGINAL FACT",
            "Source",
            f"The supplied source contains {len(clean)} characters. "
            "The original text is preserved separately and is not rewritten.",
        )
    )

    sentences = [item.strip() for item in re.split(r"(?<=[.!?।])\s+", normalized) if item.strip()]
    findings.append(
        StoryFinding(
            "ORIGINAL FACT",
            "Structure",
            f"The source contains {len(sentences)} complete sentence(s).",
        )
    )

    findings.append(
        StoryFinding(
            "ORIGINAL FACT",
            "Language",
            f"Language pattern detected as {detect_language(clean)}. "
            "This is a script/word-pattern estimate, not a translation.",
        )
    )

    dialogue_lines = re.findall(r"[\"“].+?[\"”]", normalized)
    if dialogue_lines:
        findings.append(
            StoryFinding(
                "ORIGINAL FACT",
                "Dialogue",
                f"The source visibly contains {len(dialogue_lines)} quoted line(s).",
            )
        )
    else:
        findings.append(
            StoryFinding(
                "UNRESOLVED",
                "Dialogue",
                "No clearly quoted dialogue was found. It is not known whether dialogue "
                "exists in the source.",
            )
        )

    unresolved_sections = {
        "Concept": "A story concept cannot be reliably inferred without semantic analysis.",
        "Genre": "Genre is unresolved; no genre is inferred from keywords alone.",
        "Theme": "Theme requires interpretation and has not been inferred.",
        "Main characters": "Main characters and their source-supported traits need review.",
        "Supporting characters": "Supporting characters have not been identified.",
        "Relationships": "Character relationships need confirmation from the source.",
        "Motivations": "Character motivations have not been confirmed.",
        "Timeline": "Event chronology has not been semantically extracted.",
        "Main incidents": "Main incidents need a human or generative-model review.",
        "Conflicts": "The central and secondary conflicts are unresolved.",
        "Turning points": "Turning points have not been semantically identified.",
        "Emotional progression": "Emotional progression needs story-specific review.",
        "Suspense": "Suspense elements have not been semantically identified.",
        "Romance": "Romantic elements are unresolved; none are assumed.",
        "Friendship": "Friendship elements are unresolved; none are assumed.",
        "Scientific or technical elements": (
            "Scientific and technical elements are unresolved; none are assumed."
        ),
        "Contradictions": "Contradictions have not been checked against source passages.",
        "Continuity": "Continuity needs a scene-by-scene timeline and character review.",
        "Cinematic opportunities": (
            "Cinematic opportunities are suggestions and need an approved story analysis."
        ),
        "Ending": "The ending and whether it is approved for adaptation are unresolved.",
    }
    findings.extend(
        StoryFinding("UNRESOLVED", category, description)
        for category, description in unresolved_sections.items()
    )
    return findings
