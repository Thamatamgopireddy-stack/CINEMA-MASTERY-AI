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


def detect_language(text: str) -> str:
    has_telugu = bool(LANGUAGE_PATTERNS["Telugu"].search(text))
    has_english = bool(LANGUAGE_PATTERNS["English"].search(text))
    if has_telugu and has_english:
        return "Telugu-English"
    if has_telugu:
        return "Telugu"
    return "English"


def analyse_story(text: str) -> list[StoryFinding]:
    clean = " ".join(text.split())
    findings: list[StoryFinding] = []
    if not clean:
        findings.append(
            StoryFinding("UNRESOLVED", "Source", "No story text was supplied.")
        )
        return findings

    findings.append(
        StoryFinding(
            "ORIGINAL FACT",
            "Source",
            f"The supplied story contains {len(clean)} characters.",
        )
    )

    sentences = [item.strip() for item in re.split(r"(?<=[.!?])\s+", clean) if item.strip()]
    findings.append(
        StoryFinding(
            "ORIGINAL FACT",
            "Structure",
            f"The source contains {len(sentences)} complete sentence(s).",
        )
    )

    dialogue_lines = re.findall(r"[\"“].+?[\"”]", clean)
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

    findings.extend(
        [
            StoryFinding(
                "UNRESOLVED",
                "Characters",
                "Named characters and their relationships have not been confirmed.",
            ),
            StoryFinding(
                "UNRESOLVED",
                "Conflict",
                "The central dramatic conflict has not been confirmed.",
            ),
            StoryFinding(
                "UNRESOLVED",
                "Ending",
                "The ending and whether it is approved for adaptation are unresolved.",
            ),
        ]
    )
    return findings
