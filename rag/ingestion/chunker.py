"""#7: split Document.text into retrievable chunks.

Public entry point: chunk_document(title, text) -> yields (heading, passage).
Same signature Kat's reload_knowledge_base() already calls on reload_chunker.py,
so switching her code over is a one-line import change.

Rules (from the locked chunking contract in CLAUDE.md):
  1. Split on headings first.
  2. Split long sections recursively (paragraph -> line -> sentence -> word)
     to ~300-400 words, with ~10-15% overlap. Bullet lists and tables are
     only broken up when they would not fit in a chunk on their own.
  3. Every passage starts with a "Doc title > Section heading:" breadcrumb
     (or "Doc title:" when the section has no heading).

Three text formats are understood, so nothing already in a database breaks:
  * Markdown-style text with "## Heading" lines (what the new cleaner writes).
  * The old seed_dev format: blank-line separated blocks that start with
    "Title > Heading: ...".
  * Plain text with no headings (e.g. pasted into the admin page).
"""

import re

MAX_WORDS = 350        # target size of a whole passage, breadcrumb included
OVERLAP_WORDS = 45     # ~13% of MAX_WORDS, carried from one chunk into the next
MAX_HEADING_LENGTH = 300  # Chunk.heading is CharField(max_length=300)

_MD_HEADING = re.compile(r"^#{1,6}\s+(\S.*?)\s*$")
_LEGACY_BREADCRUMB = re.compile(r"^([^\n:]+?) > ([^\n:]+):\s*")

# Split levels, coarsest first: (separator used to re-join, how to split).
_LEVELS = [
    ("\n\n", re.compile(r"\n\s*\n")),         # paragraphs (a bullet list is one paragraph)
    ("\n", re.compile(r"\n")),                # lines (one bullet per line)
    (" ", re.compile(r"(?<=[.!?])\s+")),      # sentences
]


def _count(text):
    return len(text.split())


# ---------------------------------------------------------------- sections

def _parse_sections(title, text):
    """Return a list of (breadcrumb_title, heading, body), one per section."""
    lines = text.strip().splitlines()
    if any(_MD_HEADING.match(line) for line in lines):
        return _parse_markdown(title, lines)
    return _parse_plain(title, text)


def _parse_markdown(title, lines):
    sections, heading, body = [], "", []
    for line in lines:
        match = _MD_HEADING.match(line)
        if match:
            sections.append((title, heading, "\n".join(body)))
            heading, body = match.group(1), []
        else:
            body.append(line)
    sections.append((title, heading, "\n".join(body)))
    return sections


def _parse_plain(title, text):
    """Old seed_dev blocks keep their own breadcrumb; everything else is one headingless section."""
    sections, plain = [], []

    def flush():
        if plain:
            sections.append((title, "", "\n\n".join(plain)))
            plain.clear()

    for block in re.split(r"\n\s*\n", text.strip()):
        block = block.strip()
        if not block:
            continue
        match = _LEGACY_BREADCRUMB.match(block)
        if match:
            flush()
            sections.append((match.group(1).strip(), match.group(2).strip(), block[match.end():]))
            continue
        if block.startswith(title + ":"):  # seed_dev's "Title: body" (no heading)
            block = block[len(title) + 1:].lstrip()
        if block:
            plain.append(block)
    flush()
    return sections


# ------------------------------------------------------------------ splitting

def _atoms(text, budget, level=0):
    """Break text into (separator, piece) atoms of at most `budget` words.

    Tries the coarsest split first and only goes finer for pieces that are still too big.
    """
    text = text.strip()
    if _count(text) <= budget:
        return [("", text)]
    if level == len(_LEVELS):  # last resort: hard split on words
        words = text.split()
        return [("" if i == 0 else " ", " ".join(words[i:i + budget]))
                for i in range(0, len(words), budget)]
    separator, pattern = _LEVELS[level]
    parts = [p.strip() for p in pattern.split(text) if p.strip()]
    if len(parts) == 1:  # nothing to split at this level, try the next
        return _atoms(parts[0], budget, level + 1)
    atoms = []
    for i, part in enumerate(parts):
        sub = _atoms(part, budget, level + 1)
        sub[0] = (separator if i else "", sub[0][1])
        atoms.extend(sub)
    return atoms


def _overlap_tail(text, overlap):
    """The last whole sentences/lines of `text`, up to `overlap` words (never the whole text)."""
    pieces = [p for p in re.split(r"(?<=[.!?])\s+|\n+", text) if p.strip()]
    tail, words = [], 0
    for piece in reversed(pieces):
        n = _count(piece)
        if words + n > overlap:
            break
        tail.insert(0, piece)
        words += n
    return "" if len(tail) == len(pieces) else " ".join(tail)


def _pack(atoms, budget, overlap):
    """Greedily fill chunks up to `budget` words; each new chunk starts with the previous chunk's tail."""
    chunks, current, size = [], "", 0
    for separator, piece in atoms:
        n = _count(piece)
        if current and size + n > budget:
            chunks.append(current)
            tail = _overlap_tail(current, overlap)
            if _count(tail) + n > budget:
                tail = ""
            current, size = tail, _count(tail)
            separator = "\n" if tail else ""
        current = current + separator + piece if current else piece
        size += n
    if current:
        chunks.append(current)
    return chunks


# --------------------------------------------------------------------- public

def chunk_document(title, text):
    """Yield (heading, passage) for every chunk of a document, in order."""
    for breadcrumb_title, heading, body in _parse_sections(title, text):
        body = body.strip()
        if not body:  # a heading with nothing under it
            continue
        heading = heading[:MAX_HEADING_LENGTH]
        prefix = f"{breadcrumb_title} > {heading}:" if heading else f"{breadcrumb_title}:"
        budget = max(1, MAX_WORDS - _count(prefix))
        for piece in _pack(_atoms(body, budget), budget, OVERLAP_WORDS):
            yield heading, f"{prefix} {piece}"
