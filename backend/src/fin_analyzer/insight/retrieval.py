"""10-K Qualitative text chunking, indexing, and semantic retrieval (RAG).

Per Section 4.2 and Task 17 of Financial AI Analyzer Design Document:
- Excerpt representation with Item 1A / 7 provenance and stable identifiers.
- Paragraph-preserving chunker with max_words boundary enforcement.
- ExcerptIndex using normalized TF-IDF cosine similarity via NumPy.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re
from typing import Any, Literal

import numpy as np


@dataclass(frozen=True)
class Excerpt:
    """Qualitative text excerpt from a 10-K filing item (e.g. Item 1A Risk Factors or Item 7 MD&A)."""

    id: str
    item: str  # "1A" | "7"
    text: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize excerpt to dictionary representation."""
        return {"id": self.id, "item": self.item, "text": self.text}


def chunk(
    text: str,
    item: str,
    max_words: int = 180,
    *,
    id_prefix: str = "E",
    start_index: int = 1,
) -> list[Excerpt]:
    """Chunk qualitative text by splitting on paragraph boundaries and sub-chunking long paragraphs.

    Parameters
    ----------
    text:
        Raw section text (e.g. from 10-K Item 1A or Item 7).
    item:
        Filing item identifier ("1A" or "7").
    max_words:
        Maximum word count threshold for any single chunk.
    id_prefix:
        Prefix for chunk identifiers (default "E").
    start_index:
        Starting integer for chunk numbering (default 1).

    Returns
    -------
    list[Excerpt]:
        List of structured Excerpt objects with stable IDs (e.g. E1, E2, ...).
    """
    if not text or not text.strip():
        return []

    # Split on paragraph boundaries (double newlines / empty lines)
    raw_paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not raw_paragraphs:
        return []

    excerpts: list[Excerpt] = []
    current_idx = start_index

    for para in raw_paragraphs:
        words = para.split()
        if not words:
            continue

        if len(words) <= max_words:
            excerpts.append(
                Excerpt(
                    id=f"{id_prefix}{current_idx}",
                    item=item,
                    text=para,
                )
            )
            current_idx += 1
        else:
            # Sub-chunk paragraph exceeding max_words
            for i in range(0, len(words), max_words):
                sub_words = words[i : i + max_words]
                sub_text = " ".join(sub_words)
                excerpts.append(
                    Excerpt(
                        id=f"{id_prefix}{current_idx}",
                        item=item,
                        text=sub_text,
                    )
                )
                current_idx += 1

    return excerpts


class ExcerptIndex:
    """Vectorized index for 10-K text excerpts supporting cosine similarity retrieval."""

    def __init__(
        self,
        excerpts: list[Excerpt],
        vocab: dict[str, int],
        idf: np.ndarray,
        matrix: np.ndarray,
    ) -> None:
        self.excerpts = excerpts
        self.vocab = vocab
        self.idf = idf
        self.matrix = matrix  # shape (N, V), L2-normalized rows

    @classmethod
    def build(cls, excerpts: list[Excerpt]) -> ExcerptIndex:
        """Build normalized term-frequency / TF-IDF index across excerpts using NumPy."""
        if not excerpts:
            return cls(
                excerpts=[],
                vocab={},
                idf=np.empty(0, dtype=np.float32),
                matrix=np.empty((0, 0), dtype=np.float32),
            )

        # 1. Tokenize each document
        tokenized_docs: list[list[str]] = []
        doc_freq: dict[str, int] = defaultdict(int)

        for exc in excerpts:
            tokens = re.findall(r"\b\w+\b", exc.text.lower())
            tokenized_docs.append(tokens)
            unique_tokens = set(tokens)
            for t in unique_tokens:
                doc_freq[t] += 1

        # 2. Build sorted vocabulary for determinism
        vocab = {term: i for i, term in enumerate(sorted(doc_freq.keys()))}
        num_docs = len(excerpts)
        vocab_size = len(vocab)

        if vocab_size == 0:
            return cls(
                excerpts=excerpts,
                vocab={},
                idf=np.empty(0, dtype=np.float32),
                matrix=np.empty((num_docs, 0), dtype=np.float32),
            )

        # 3. Compute smooth IDF: log((1 + N) / (1 + DF)) + 1.0
        idf = np.zeros(vocab_size, dtype=np.float32)
        for term, idx in vocab.items():
            df = doc_freq[term]
            idf[idx] = np.log((1.0 + float(num_docs)) / (1.0 + float(df))) + 1.0

        # 4. Compute TF-IDF matrix (num_docs, vocab_size) with L2 row normalization
        matrix = np.zeros((num_docs, vocab_size), dtype=np.float32)
        for doc_i, tokens in enumerate(tokenized_docs):
            if not tokens:
                continue
            tf_counts: dict[int, float] = defaultdict(float)
            for t in tokens:
                if t in vocab:
                    tf_counts[vocab[t]] += 1.0

            doc_len = float(len(tokens))
            for term_idx, count in tf_counts.items():
                matrix[doc_i, term_idx] = (count / doc_len) * idf[term_idx]

            # L2 normalization for cosine similarity
            row_norm = np.linalg.norm(matrix[doc_i])
            if row_norm > 0:
                matrix[doc_i] /= row_norm

        return cls(excerpts=excerpts, vocab=vocab, idf=idf, matrix=matrix)

    def search(self, query: str, k: int = 4) -> list[Excerpt]:
        """Compute cosine similarity against query vector; return top-k excerpts in descending order.

        Empty index or query returns [].
        """
        if (
            not self.excerpts
            or self.matrix.size == 0
            or self.matrix.shape[0] == 0
            or self.matrix.shape[1] == 0
            or k <= 0
        ):
            return []

        query_tokens = re.findall(r"\b\w+\b", query.lower())
        if not query_tokens:
            return []

        # Build query vector
        q_vec = np.zeros(len(self.vocab), dtype=np.float32)
        q_counts: dict[int, float] = defaultdict(float)
        for t in query_tokens:
            if t in self.vocab:
                q_counts[self.vocab[t]] += 1.0

        if not q_counts:
            return []

        q_len = float(len(query_tokens))
        for term_idx, count in q_counts.items():
            q_vec[term_idx] = (count / q_len) * self.idf[term_idx]

        q_norm = np.linalg.norm(q_vec)
        if q_norm == 0:
            return []
        q_vec /= q_norm

        # Matrix-vector multiplication for cosine similarities across all documents
        scores = self.matrix @ q_vec

        # Rank indices in descending order of similarity
        ranked_indices = np.argsort(-scores)
        results: list[Excerpt] = []
        for idx in ranked_indices:
            if scores[idx] > 0.0:
                results.append(self.excerpts[int(idx)])
                if len(results) >= k:
                    break

        return results
