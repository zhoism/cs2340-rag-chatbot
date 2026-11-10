"""Offline tests for rag/ingestion/chunker.py (#7). No database, network, or embedding model needed."""

import unittest

from rag.ingestion.chunker import MAX_HEADING_LENGTH, MAX_WORDS, chunk_document


def sentences(n, prefix="Sentence"):
    return " ".join(f"{prefix} {i} says to stay safe and prepared during the storm." for i in range(n))


class SectionSplittingTests(unittest.TestCase):
    def test_markdown_headings_become_sections_with_breadcrumbs(self):
        text = "## Before\n\nPack a kit.\n\n## During\n\nMove to higher ground."
        self.assertEqual(
            list(chunk_document("Floods", text)),
            [("Before", "Floods > Before: Pack a kit."),
             ("During", "Floods > During: Move to higher ground.")],
        )

    def test_text_before_first_heading_has_no_heading(self):
        text = "Intro line.\n\n## Water\n\nOne gallon a day."
        self.assertEqual(
            list(chunk_document("Kit", text)),
            [("", "Kit: Intro line."), ("Water", "Kit > Water: One gallon a day.")],
        )

    def test_plain_text_without_headings_uses_title_prefix(self):
        chunks = list(chunk_document("Kit", "Just pasted text.\n\nAnother paragraph."))
        self.assertEqual(chunks, [("", "Kit: Just pasted text.\n\nAnother paragraph.")])

    def test_heading_with_no_body_is_skipped(self):
        text = "## Empty\n\n## Full\n\nContent here."
        self.assertEqual(list(chunk_document("T", text)), [("Full", "T > Full: Content here.")])

    def test_empty_and_whitespace_text_yield_nothing(self):
        self.assertEqual(list(chunk_document("T", "")), [])
        self.assertEqual(list(chunk_document("T", "  \n\n  ")), [])

    def test_hash_without_space_is_not_a_heading(self):
        chunks = list(chunk_document("T", "#1 priority is safety."))
        self.assertEqual(chunks, [("", "T: #1 priority is safety.")])

    def test_very_long_heading_is_truncated_for_the_model_field(self):
        chunks = list(chunk_document("T", "## " + "x" * 400 + "\n\nBody."))
        self.assertEqual(len(chunks[0][0]), MAX_HEADING_LENGTH)


class LegacySeedFormatTests(unittest.TestCase):
    """Documents already in a database were written by seed_dev; reload must keep working."""

    def test_old_breadcrumb_blocks_keep_their_own_title_and_heading(self):
        text = "Hurricane Safety > Before: do x.\n\nHurricane Safety > After: do y."
        self.assertEqual(
            list(chunk_document("Different Title", text)),
            [("Before", "Hurricane Safety > Before: do x."),
             ("After", "Hurricane Safety > After: do y.")],
        )

    def test_old_title_only_prefix_is_not_doubled(self):
        chunks = list(chunk_document("Flood Safety", "Flood Safety: stay out of floodwater."))
        self.assertEqual(chunks, [("", "Flood Safety: stay out of floodwater.")])


class SizeAndOverlapTests(unittest.TestCase):
    def test_no_passage_exceeds_max_words(self):
        for _, passage in chunk_document("Doc", "## Long\n\n" + sentences(150)):
            self.assertLessEqual(len(passage.split()), MAX_WORDS)

    def test_long_section_is_split_into_several_chunks(self):
        chunks = list(chunk_document("Doc", "## Long\n\n" + sentences(150)))
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(heading == "Long" for heading, _ in chunks))

    def test_every_chunk_keeps_the_breadcrumb(self):
        for _, passage in chunk_document("Doc", "## Long\n\n" + sentences(150)):
            self.assertTrue(passage.startswith("Doc > Long: "))

    def test_consecutive_chunks_overlap_by_whole_sentences(self):
        chunks = [p for _, p in chunk_document("Doc", "## Long\n\n" + sentences(150))]
        for earlier, later in zip(chunks, chunks[1:]):
            last_sentence = earlier.split(". ")[-1].rstrip(".")
            self.assertIn(last_sentence, later)

    def test_overlap_is_roughly_ten_to_fifteen_percent(self):
        chunks = [p for _, p in chunk_document("Doc", "## Long\n\n" + sentences(150))]
        body = lambda passage: passage[len("Doc > Long: "):]
        shared = 0
        for earlier, later in zip(chunks, chunks[1:]):
            tail = body(later).split(". ")[0]
            shared = len(tail.split())
            self.assertGreater(shared, 0)
            self.assertLessEqual(shared, int(MAX_WORDS * 0.15))

    def test_no_content_is_lost(self):
        text = "## Long\n\n" + sentences(150)
        joined = " ".join(p for _, p in chunk_document("Doc", text))
        for i in range(150):
            self.assertIn(f"Sentence {i} says", joined)

    def test_chunks_do_not_overlap_across_headings(self):
        text = "## A\n\n" + sentences(5, "Alpha") + "\n\n## B\n\n" + sentences(5, "Beta")
        chunks = list(chunk_document("Doc", text))
        self.assertEqual([h for h, _ in chunks], ["A", "B"])
        self.assertNotIn("Alpha", chunks[1][1])

    def test_short_section_is_a_single_chunk_with_no_overlap(self):
        self.assertEqual(len(list(chunk_document("Doc", "## A\n\n" + sentences(3)))), 1)

    def test_text_with_no_punctuation_is_hard_split_on_words(self):
        chunks = [p for _, p in chunk_document("T", " ".join(["w"] * 1000))]
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(len(p.split()) <= MAX_WORDS for p in chunks))


class ListAndTableTests(unittest.TestCase):
    def test_bullet_list_stays_together_when_it_fits(self):
        items = "\n".join(f"- item {i}" for i in range(20))
        text = "## Kit\n\n" + sentences(30) + "\n\n" + items
        chunks = [p for _, p in chunk_document("Doc", text)]
        holder = [p for p in chunks if "- item 0" in p]
        self.assertEqual(len(holder), 1)
        self.assertIn("- item 19", holder[0])

    def test_huge_list_is_split_between_bullets_not_inside_them(self):
        items = "\n".join(f"- bullet {i} has a few words in it" for i in range(200))
        chunks = [p for _, p in chunk_document("Doc", "## Kit\n\n" + items)]
        self.assertGreater(len(chunks), 1)
        for passage in chunks:
            for line in passage.split(": ", 1)[1].split("\n"):
                self.assertTrue(line.startswith("- bullet"), line)

    def test_table_rows_stay_together_when_they_fit(self):
        table = "Item | Qty\nWater | 3 days\nFood | 3 days"
        chunks = list(chunk_document("Doc", "## Supplies\n\n" + table))
        self.assertEqual(chunks, [("Supplies", "Doc > Supplies: " + table)])


if __name__ == "__main__":
    unittest.main()
