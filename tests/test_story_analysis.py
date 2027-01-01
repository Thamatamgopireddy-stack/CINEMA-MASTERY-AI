from src.story_analysis import analyse_story, detect_language


def test_language_detection():
    assert detect_language("This is an English sentence.") == "English"
    assert detect_language("This కథ Telugu") == "Telugu-English"
    assert detect_language("రాముడు అడవిలోకి వెళ్ళాడు.") == "Telugu"


def test_empty_story_is_unresolved():
    findings = analyse_story("")
    assert len(findings) == 1
    assert findings[0].status == "UNRESOLVED"


def test_tenglish_and_mixed_language_detection():
    assert detect_language("Na story ni proper cinematic screenplay ga marchu.") == "Tenglish"
    assert (
        detect_language("Ee scene lo emotion strong ga undali kani overacting laga undakudadhu.")
        == "Tenglish"
    )
    assert detect_language("ఈ సీన్‌లో హీరో బాధను dialogue లేకుండా చూపించాలి.") == "Telugu-English"


def test_story_analysis_keeps_semantic_fields_unresolved_without_ai():
    findings = analyse_story("Asha enters the room. “I know,” she says.\nఆమె బయటకు వెళుతుంది.")

    assert any(item.fact_type == "Language" for item in findings)
    assert any(item.fact_type == "Dialogue" and item.status == "ORIGINAL FACT" for item in findings)
    assert any(item.fact_type == "Timeline" and item.status == "UNRESOLVED" for item in findings)
    assert any(item.fact_type == "Motivations" and item.status == "UNRESOLVED" for item in findings)
