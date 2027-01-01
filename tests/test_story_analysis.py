from src.story_analysis import analyse_story, detect_language


def test_language_detection():
    assert detect_language("This is an English sentence.") == "English"
    assert detect_language("This కథ Telugu") == "Telugu-English"
    assert detect_language("రాముడు అడవిలోకి వెళ్ళాడు.") == "Telugu"


def test_empty_story_is_unresolved():
    findings = analyse_story("")
    assert len(findings) == 1
    assert findings[0].status == "UNRESOLVED"
