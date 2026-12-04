"""Offline tests for rag/ingestion/cleaning.py (#7). No database, network, or embedding model needed."""

import unittest

from rag.ingestion.chunker import chunk_document
from rag.ingestion.cleaning import clean_html, clean_text


def page(body, head="<title>Build A Kit | Ready.gov</title>", body_attrs=""):
    return f"<html><head>{head}</head><body {body_attrs}>{body}</body></html>"


class TitleTests(unittest.TestCase):
    def test_title_keeps_only_the_part_before_the_pipe(self):
        title, _ = clean_html(page("<main><p>Some content for the page here.</p></main>"))
        self.assertEqual(title, "Build A Kit")

    def test_title_falls_back_to_h1(self):
        title, _ = clean_html(page("<main><h1>Flood Safety</h1><p>Body text.</p></main>", head=""))
        self.assertEqual(title, "Flood Safety")

    def test_no_title_at_all_gives_empty_string(self):
        title, _ = clean_html(page("<main><p>Body text.</p></main>", head=""))
        self.assertEqual(title, "")


class BoilerplateRemovalTests(unittest.TestCase):
    def clean(self, body, **kw):
        return clean_html(page(body, **kw))[1]

    def test_scripts_and_styles_are_dropped(self):
        text = clean_html(page("<main><p>Keep me.</p><script>var secret=1;</script><style>.a{}</style></main>",
                               head="<title>T</title><script>head_script()</script>"))[1]
        self.assertEqual(text, "Keep me.")

    def test_nav_footer_and_site_header_are_dropped(self):
        body = ("<header><p>Site logo</p></header><nav><ul><li>Home</li></ul></nav>"
                "<main><p>Real content.</p></main><footer><p>Copyright</p></footer>")
        self.assertEqual(self.clean(body), "Real content.")

    def test_header_inside_an_article_is_kept(self):
        body = "<main><article><header><p>Article intro line.</p></header><p>Article body.</p></article></main>"
        self.assertEqual(self.clean(body), "Article intro line.\n\nArticle body.")

    def test_forms_buttons_and_asides_are_dropped(self):
        body = "<main><p>Content.</p><form><p>Sign up</p></form><button>Click</button><aside>Ad</aside></main>"
        self.assertEqual(self.clean(body), "Content.")

    def test_hidden_elements_comments_and_aria_hidden_are_dropped(self):
        body = ('<main><p>Visible.</p><div hidden>secret</div><div aria-hidden="true">icon</div>'
                "<!-- a comment --></main>")
        self.assertEqual(self.clean(body), "Visible.")

    def test_role_based_furniture_is_dropped(self):
        body = '<div role="navigation">Menu stuff</div><div role="search">Search box</div><main><p>Content.</p></main>'
        self.assertEqual(self.clean(body), "Content.")

    def test_junk_class_names_are_dropped(self):
        body = '<div class="breadcrumbs">Home / Kit</div><div id="cookie-banner">Accept</div><main><p>Content.</p></main>'
        self.assertEqual(self.clean(body), "Content.")

    def test_language_picker_is_dropped(self):
        body = ('<main><div class="translations-available"><ul><li><a href="/es/kit">Español</a></li>'
                "<li><a href=\"/kit\">English</a></li></ul></div><p>Real content.</p></main>")
        self.assertEqual(self.clean(body), "Real content.")

    def test_topnav_menu_is_dropped(self):
        body = ('<div class="topnav"><ul id="topnav"><li><a href="/">HOME</a></li><li>FORECAST Local Graphical</li></ul></div>'
                "<main><p>Real content.</p></main>")
        self.assertEqual(self.clean(body), "Real content.")

    def test_small_widget_column_is_dropped_but_a_big_one_is_kept(self):
        widget = '<div class="one-third-last"><a href="/wrn"><img src="x.png"></a><div><span>Flooding Resources</span></div></div>'
        self.assertEqual(self.clean(f"<main>{widget}<p>Real content.</p></main>"), "Real content.")
        big = '<div class="one-third-last"><p>' + "Important safety words. " * 10 + "</p></div>"
        self.assertIn("Important safety words.", self.clean(f"<main>{big}</main>"))

    def test_callout_banner_and_call_to_action_panels_are_dropped(self):
        # Ready.gov's "If you are a disaster survivor..." banner; Red Cross "Sign Up" / "Donate" panels
        body = ('<main><div class="fema-callout alert"><p>If you are a disaster survivor, visit FEMA.gov.</p></div>'
                '<p>Real content.</p><div class="generic-cta-panel"><p>Sign Up for Email</p></div></main>')
        self.assertEqual(self.clean(body), "Real content.")

    def test_in_page_jump_links_are_dropped_but_inline_links_kept(self):
        body = ('<main><a class="fema-link" href="#before"><p>Before an Earthquake</p></a>'
                '<p>Read the <a href="https://www.ready.gov/plan">plan page</a> first.</p></main>')
        self.assertEqual(self.clean(body), "Read the plan page first.")

    def test_title_only_link_tiles_are_dropped_but_cards_with_content_kept(self):
        body = ('<main><div class="content-card-main"><p>Older Adults</p></div>'
                '<div class="content-card-main"><p>When a flood occurs, the Red Cross provides shelter, '
                'food and comfort.</p></div></main>')
        self.assertEqual(self.clean(body), "When a flood occurs, the Red Cross provides shelter, food and comfort.")

    def test_menu_class_on_body_does_not_delete_the_page(self):
        text = self.clean("<main><p>Content survives.</p></main>", body_attrs='class="has-menu"')
        self.assertEqual(text, "Content survives.")

    def test_wrapper_with_junk_name_that_holds_main_is_kept(self):
        text = self.clean('<div class="page-menu-wrapper"><main><p>Content survives.</p></main></div>')
        self.assertEqual(text, "Content survives.")

    def test_leftover_ui_labels_are_dropped(self):
        text = self.clean("<main><p>Skip to main content</p><p>Real content.</p><p>Back to top</p><p>Return to top</p></main>")
        self.assertEqual(text, "Real content.")


class StructureTests(unittest.TestCase):
    def clean(self, body):
        return clean_html(page(body))[1]

    def test_headings_become_markdown_headings(self):
        text = self.clean("<main><h2>Water</h2><p>One gallon.</p><h3>Food</h3><p>Three days.</p></main>")
        self.assertEqual(text, "## Water\n\nOne gallon.\n\n## Food\n\nThree days.")

    def test_heading_equal_to_page_title_is_dropped(self):
        text = self.clean("<main><h1>Build A Kit</h1><p>Intro.</p></main>")
        self.assertEqual(text, "Intro.")

    def test_bullet_list_is_one_block(self):
        text = self.clean("<main><ul><li>Water</li><li>Food</li><li>Radio</li></ul></main>")
        self.assertEqual(text, "- Water\n- Food\n- Radio")

    def test_ordered_list_also_becomes_bullets(self):
        self.assertEqual(self.clean("<main><ol><li>First</li><li>Second</li></ol></main>"), "- First\n- Second")

    def test_nested_list_is_indented(self):
        text = self.clean("<main><ul><li>Food<ul><li>Canned</li></ul></li><li>Water</li></ul></main>")
        self.assertEqual(text, "- Food\n  - Canned\n- Water")

    def test_table_rows_become_pipe_separated_lines(self):
        text = self.clean("<main><table><tr><th>Item</th><th>Qty</th></tr><tr><td>Water</td><td>3 days</td></tr></table></main>")
        self.assertEqual(text, "Item | Qty\nWater | 3 days")

    def test_layout_table_with_headings_is_walked_not_flattened(self):
        text = self.clean("<main><table><tr><td><h2>Plan</h2><p>Make a plan.</p></td></tr></table></main>")
        self.assertEqual(text, "## Plan\n\nMake a plan.")

    def test_inline_tags_do_not_split_a_paragraph(self):
        text = self.clean('<main><div>Stay <b>safe</b> and read <a href="x">this link</a> today.</div></main>')
        self.assertEqual(text, "Stay safe and read this link today.")

    def test_line_breaks_become_spaces(self):
        self.assertEqual(self.clean("<main><p>Line one.<br>Line two.</p></main>"), "Line one. Line two.")

    def test_falls_back_to_body_when_main_is_empty(self):
        body = "<main></main><div><p>" + "Useful words here. " * 10 + "</p></div>"
        self.assertIn("Useful words here.", self.clean(body))

    def test_page_with_no_main_uses_the_body(self):
        self.assertIn("Body text only.", self.clean("<div><p>Body text only.</p></div>"))

    def test_html_fragment_without_body_tag_is_still_cleaned(self):
        self.assertEqual(clean_html("<h2>Water</h2><p>One gallon.</p>")[1], "## Water\n\nOne gallon.")

    def test_empty_page_returns_empty_text(self):
        self.assertEqual(clean_html("<html><body></body></html>")[1], "")


class CleanTextTests(unittest.TestCase):
    def test_normalizes_line_endings_and_blank_lines(self):
        self.assertEqual(clean_text("a\r\nb\r\n\r\n\r\n\r\nc"), "a\nb\n\nc")

    def test_non_breaking_and_zero_width_characters_are_removed(self):
        self.assertEqual(clean_text("water\xa0supply\u200b here"), "water supply here")

    def test_extra_spaces_collapse_but_bullet_indent_stays(self):
        self.assertEqual(clean_text("a    b\n  - nested"), "a b\n  - nested")

    def test_trailing_whitespace_is_stripped(self):
        self.assertEqual(clean_text("line one   \nline two\t"), "line one\nline two")

    def test_repeated_blocks_are_collapsed(self):
        self.assertEqual(clean_text("Same.\n\nSame.\n\nDifferent."), "Same.\n\nDifferent.")

    def test_markdown_headings_pass_through_unchanged(self):
        text = "## Water\n\n- one gallon\n- per person"
        self.assertEqual(clean_text(text), text)

    def test_empty_input(self):
        self.assertEqual(clean_text("   \n\n "), "")


class CleanerFeedsChunkerTests(unittest.TestCase):
    """The cleaner's output format is what the chunker reads back."""

    def test_headings_survive_the_round_trip(self):
        html = page("<main><h2>Basic Supplies</h2><ul><li>Water</li><li>Food</li></ul>"
                    "<h2>Make A Plan</h2><p>Pick a meeting place.</p></main>")
        title, text = clean_html(html)
        chunks = list(chunk_document(title, text))
        self.assertEqual(chunks, [
            ("Basic Supplies", "Build A Kit > Basic Supplies: - Water\n- Food"),
            ("Make A Plan", "Build A Kit > Make A Plan: Pick a meeting place."),
        ])


if __name__ == "__main__":
    unittest.main()
