"""Temporary saved-text chunker; replace with #6/#7's shared chunker later.

Blank lines delimit sections. Only explicit development breadcrumbs are treated
as headings: guessing headings from prose could mislabel safety instructions.
"""

import re

MAX_WORDS = 350


def chunk_document(title, text):
    """Yield (heading, passage), preserving sections and development breadcrumbs."""
    for section in re.split(r"\n\s*\n", text.strip()):
        section = section.strip()
        if not section:
            continue

        heading = ""
        breadcrumb_title = title
        # seed_dev uses the page title, which may differ from Document.title.
        match = re.match(r"^([^\n:]+?) > ([^\n:]+):\s*", section)
        if match:
            breadcrumb_title, heading = match.group(1).strip(), match.group(2).strip()
            section = section[match.end():]
        elif section.startswith(title + ":"):
            section = section[len(title) + 1:].lstrip()

        prefix = f"{breadcrumb_title} > {heading}:" if heading else f"{title}:"
        budget = max(1, MAX_WORDS - len(prefix.split()))
        current = []
        # Sentence boundaries are heuristic; oversized sentences use a word fallback.
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", section):
            words = sentence.split()
            if current and len(current) + len(words) > budget:
                yield heading, prefix + " " + " ".join(current)
                current = []
            while len(words) > budget:
                yield heading, prefix + " " + " ".join(words[:budget])
                words = words[budget:]
            current.extend(words)
        if current:
            yield heading, prefix + " " + " ".join(current)
