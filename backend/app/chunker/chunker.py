"""
Paragraph-aware, character-based text chunker.

Strategy:
  1. Split text into paragraphs (double-newline boundaries)
  2. Merge adjacent paragraphs into a chunk until chunk_size is reached
  3. When full, flush the chunk and carry an overlap tail into the next one
  4. Single paragraphs that exceed chunk_size are split at sentence boundaries

Default settings are calibrated for BGE-M3 (max 8192 tokens):
  chunk_size = 1500 chars  ≈ 375 tokens — leaves plenty of headroom
  overlap    = 200  chars  — enough for cross-chunk context continuity
"""

import re
from dataclasses import dataclass


@dataclass
class ChunkData:
    content: str
    char_start: int
    char_end: int
    chunk_index: int
    token_count: int     # estimated: len(content) // 4


# ── Helpers ───────────────────────────────────────────────────────────────────

def _estimate_tokens(text: str) -> int:
    """Rough token estimate: 1 token ≈ 4 characters (works for English/code)."""
    return max(1, len(text) // 4)


def _split_paragraphs(text: str) -> list[tuple[str, int]]:
    """
    Split text into (paragraph_text, start_offset) pairs.
    Paragraphs are separated by one or more blank lines.
    """
    results: list[tuple[str, int]] = []
    pos = 0
    for segment in re.split(r"\n\s*\n", text):
        stripped = segment.strip()
        if stripped:
            # Find actual start offset in original string
            idx = text.find(stripped, pos)
            if idx == -1:
                idx = pos
            results.append((stripped, idx))
            pos = idx + len(stripped)
    return results


def _split_sentences(text: str) -> list[str]:
    """Split a long paragraph into sentences."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


# ── Public API ────────────────────────────────────────────────────────────────

def chunk_text(
    text: str,
    chunk_size: int = 1500,
    overlap: int = 200,
) -> list[ChunkData]:
    """
    Split extracted text into overlapping chunks ready for embedding.

    Returns an empty list for empty or whitespace-only input.
    """
    if not text or not text.strip():
        return []

    text = text.strip()
    paragraphs = _split_paragraphs(text)
    chunks: list[ChunkData] = []

    current: str = ""
    current_start: int = 0

    def flush(content: str, start: int) -> None:
        """Append a finalized chunk to the results list."""
        clean = content.strip()
        if not clean:
            return
        end = min(start + len(content), len(text))
        chunks.append(ChunkData(
            content=clean,
            char_start=start,
            char_end=end,
            chunk_index=len(chunks),
            token_count=_estimate_tokens(clean),
        ))

    def overlap_tail(content: str) -> str:
        """Return the last `overlap` characters to carry into the next chunk."""
        return content[-overlap:] if overlap and len(content) > overlap else ""

    for para, para_start in paragraphs:

        # ── Oversized paragraph: split by sentences ───────────────────────────
        if len(para) > chunk_size:
            if current:
                flush(current, current_start)
                tail = overlap_tail(current)
                current = tail
                current_start = para_start - len(tail)

            for sentence in _split_sentences(para):
                if len(current) + len(sentence) + 1 > chunk_size and current:
                    flush(current, current_start)
                    tail = overlap_tail(current)
                    current = (tail + " " + sentence).strip() if tail else sentence
                    current_start = para_start
                else:
                    current = (current + " " + sentence).strip() if current else sentence
                    if not current or current == sentence:
                        current_start = para_start
            continue

        # ── Normal paragraph: try to merge into current chunk ─────────────────
        candidate = (current + "\n\n" + para).strip() if current else para

        if len(candidate) > chunk_size and current:
            # Current chunk is full — flush and start fresh with overlap
            flush(current, current_start)
            tail = overlap_tail(current)
            current = (tail + "\n\n" + para).strip() if tail else para
            current_start = para_start - len(tail) - 2 if tail else para_start
        else:
            if not current:
                current_start = para_start
            current = candidate

    # Flush whatever remains
    flush(current, current_start)

    return chunks
