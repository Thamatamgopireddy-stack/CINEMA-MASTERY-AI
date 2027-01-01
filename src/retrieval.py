import os
from pathlib import Path

import chromadb
from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2


class PassageRetriever:
    def __init__(
        self,
        chroma_path: Path,
        embedding_model: str,
        collection_name: str = "filmmaking_passages",
    ) -> None:
        self.client = chromadb.PersistentClient(path=str(chroma_path))
        if embedding_model in {
            "chroma-default",
            "all-MiniLM-L6-v2",
            "sentence-transformers/all-MiniLM-L6-v2",
        }:

            class ProjectLocalONNXEmbedding(ONNXMiniLM_L6_V2):
                DOWNLOAD_PATH = (
                    chroma_path / "embedding_models" / "all-MiniLM-L6-v2"
                )

            self.embedding_function = ProjectLocalONNXEmbedding()
        else:
            from chromadb.utils import embedding_functions

            cache_path = chroma_path / "embedding_models" / "sentence_transformers"
            previous_hf_home = os.environ.get("HF_HOME")
            previous_sentence_home = os.environ.get("SENTENCE_TRANSFORMERS_HOME")
            previous_transformers_cache = os.environ.get("TRANSFORMERS_CACHE")
            os.environ["HF_HOME"] = str(cache_path)
            os.environ["SENTENCE_TRANSFORMERS_HOME"] = str(cache_path)
            os.environ["TRANSFORMERS_CACHE"] = str(cache_path)
            try:
                self.embedding_function = (
                    embedding_functions.SentenceTransformerEmbeddingFunction(
                        model_name=embedding_model
                    )
                )
            finally:
                _restore_environment("HF_HOME", previous_hf_home)
                _restore_environment("SENTENCE_TRANSFORMERS_HOME", previous_sentence_home)
                _restore_environment("TRANSFORMERS_CACHE", previous_transformers_cache)
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            embedding_function=self.embedding_function,
            metadata={"hnsw:space": "cosine"},
        )

    def add(
        self,
        ids: list[str],
        texts: list[str],
        metadatas: list[dict],
    ) -> None:
        if not ids:
            return
        self.collection.upsert(
            ids=ids,
            documents=texts,
            metadatas=metadatas,
        )

    def query(self, text: str, limit: int = 5) -> dict:
        if limit < 1:
            raise ValueError("limit must be positive")
        count = self.collection.count()
        if count == 0:
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}
        return self.collection.query(
            query_texts=[text],
            n_results=min(limit, count),
            include=["documents", "metadatas", "distances"],
        )


def _restore_environment(name: str, previous_value: str | None) -> None:
    if previous_value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = previous_value
