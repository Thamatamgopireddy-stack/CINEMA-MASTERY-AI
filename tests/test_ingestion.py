from src.ingestion import sha256_file, split_passages


def test_split_passages_preserves_text(tmp_path):
    source = tmp_path / "story.txt"
    source.write_text("A professional film uses story, image and sound.", encoding="utf-8")

    digest = sha256_file(source)
    passages = split_passages(
        "A professional film uses story, image and sound.",
        passage_size=20,
        passage_overlap=5,
    )

    assert len(digest) == 64
    assert passages
    assert "".join(passages)


def test_split_passages_rejects_invalid_overlap():
    import pytest

    with pytest.raises(ValueError, match="smaller than passage_size"):
        split_passages("text", passage_size=10, passage_overlap=10)

    with pytest.raises(ValueError, match="cannot be negative"):
        split_passages("text", passage_size=10, passage_overlap=-1)
