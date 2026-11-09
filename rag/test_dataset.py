from django.test import SimpleTestCase

from .dataset import DATASET_SOURCES, get_dataset_sources


class DatasetTests(SimpleTestCase):

    def test_sources_have_required_fields(self):
        for source in get_dataset_sources():
            self.assertIn("title", source)
            self.assertIn("source", source)
            self.assertIn("url", source)

            self.assertTrue(source["title"])
            self.assertTrue(source["source"])
            self.assertTrue(source["url"])

    def test_source_urls_are_unique(self):
        urls = [source["url"] for source in get_dataset_sources()]

        self.assertEqual(len(urls), len(set(urls)))

    def test_get_sources_returns_copies(self):
        sources = get_dataset_sources()
        original_title = DATASET_SOURCES[0]["title"]

        sources[0]["title"] = "Changed Title"

        self.assertEqual(DATASET_SOURCES[0]["title"], original_title)