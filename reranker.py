"""Cross-encoder reranker (bge-reranker-v2-m3).

The embedder scores question and passage separately (fast, approximate).
A cross-encoder reads the question and one passage TOGETHER, so it judges
relevance much more precisely, but is too slow to run over a whole KB.
Standard pattern: retrieve ~10 candidates cheaply, rerank them, keep the top 3.

Scores are passed through a sigmoid, so they fall in 0..1.
"""

import os

_MODEL_FILES = ["*.json", "model.safetensors", "sentencepiece.bpe.model"]


class Reranker:
    def __init__(self, model_name: str):
        self.model_name = model_name
        self._model = None

    def _load(self):
        if self._model is None:
            os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
            from FlagEmbedding import FlagReranker
            from huggingface_hub import snapshot_download

            path = snapshot_download(self.model_name, allow_patterns=_MODEL_FILES)
            self._model = FlagReranker(path, use_fp16=False, devices="cpu")
        return self._model

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        scores = self._load().compute_score(
            [(query, p) for p in passages], normalize=True, max_length=512
        )
        if isinstance(scores, float):  # single pair returns a bare float
            scores = [scores]
        return [float(s) for s in scores]
