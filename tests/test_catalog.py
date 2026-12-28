"""Checks for data.json, the build script and the generated files.

Run: python -m unittest discover -s tests
Standard library only. Never writes into the repository.
"""
import collections
import json
import re
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build_views as bv  # noqa: E402
import check_links as cl  # noqa: E402

DATA = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
ITEMS = DATA["items"]


def view(**item):
    """Enrich one made-up item the way the build does."""
    base = {"id": "x", "name": "X", "url": "https://x.test/", "cat": "dev", "sub": "remote", "tags": []}
    data = {"cats": DATA["cats"], "items": [{**base, **item}]}
    return bv.enrich(data, bv.build_cats(data)[0])[0]


class DataTests(unittest.TestCase):
    def test_required_fields_and_types(self):
        for it in ITEMS:
            for key in ("id", "name", "url", "cat"):
                self.assertTrue(isinstance(it.get(key), str) and it[key].strip(), (key, it))
            self.assertIsInstance(it.get("tags"), list, it)

    def test_ids_unique(self):
        dup = [k for k, n in collections.Counter(i["id"] for i in ITEMS).items() if n > 1]
        self.assertEqual(dup, [])

    def test_urls_unique_and_http(self):
        seen = collections.defaultdict(list)
        for it in ITEMS:
            u = urlsplit(it["url"])
            self.assertIn(u.scheme, ("http", "https"), it)
            self.assertTrue(u.hostname, it)
            seen[(u.hostname.lower().removeprefix("www."), u.path.rstrip("/").lower(), u.query)].append(it["id"])
        self.assertEqual([v for v in seen.values() if len(v) > 1], [])

    def test_categories_exist(self):
        subs = {c["id"]: {s[0] for s in c.get("subs", [])} for c in DATA["cats"]}
        for it in ITEMS:
            self.assertIn(it["cat"], subs, it)
            if it.get("sub"):
                self.assertIn(it["sub"], subs[it["cat"]], it)

    def test_every_tag_is_known(self):
        self.assertEqual(bv.unknown_tags(DATA), [])


class EnrichTests(unittest.TestCase):
    def test_topic_tag_is_not_a_country(self):
        got = view(tags=["AI"])
        self.assertEqual(got["countries"], [])
        self.assertEqual(got["display_name"], "X")

    def test_country_aliases(self):
        self.assertEqual(view(tags=["UA", "UK"])["countries"], ["Ukraine", "United Kingdom"])

    def test_every_country_has_a_region(self):
        for tag in {t for i in ITEMS for t in i["tags"]}:
            if bv.country_of(tag):
                self.assertNotIn("No region tag", view(tags=[tag])["regions"], tag)

    def test_ukraine_is_in_europe(self):
        self.assertIn("Europe", view(tags=["UA"])["regions"])

    def test_eu_tag_is_europe(self):
        self.assertIn("Europe", view(tags=["EU"])["regions"])

    def test_view_subcategories_point_to_real_items(self):
        self.assertEqual(sorted(set(bv.VIEW_SUB_BY_ID) - {i["id"] for i in ITEMS}), [])


class GeneratedFilesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = (ROOT / "catalog.html").read_text(encoding="utf-8")
        cls.index = json.loads((ROOT / "index.json").read_text(encoding="utf-8"))
        cls.lines = [json.loads(x) for x in (ROOT / "index.jsonl").read_text(encoding="utf-8").splitlines()]
        cls.readme = (ROOT / "README.md").read_text(encoding="utf-8")

    def test_generated_from_current_data(self):
        self.assertEqual(self.index["source"]["sha256"], bv.sha256(ROOT / "data.json"))

    def test_all_items_present(self):
        self.assertEqual({r["id"] for r in self.lines}, {i["id"] for i in ITEMS})
        self.assertEqual(self.index["counts"]["items"], len(ITEMS))

    def test_hidden_items_are_really_hidden(self):
        # ".item{display:flex}" beats the hidden attribute without this rule.
        self.assertRegex(self.page, r"\.item\[hidden\]\{display:none\}")

    def test_search_splits_words(self):
        self.assertIn("terms.every(", self.page)

    def test_page_accessibility_basics(self):
        self.assertIn('aria-live="polite"', self.page)
        self.assertIn('rel="icon"', self.page)
        self.assertIn("el('h2'", self.page)

    def test_mindmap_uses_strict_mode(self):
        self.assertIn("securityLevel:'strict'", (ROOT / "mindmap.html").read_text(encoding="utf-8"))

    def test_readme_counts_match(self):
        n = len(ITEMS)
        self.assertIn(f"**{n} curated job-search sources", self.readme)
        for c in self.index["categories"]:
            self.assertRegex(self.readme, rf"\[{re.escape(c['name'])}\]\([^)]*\) \| {c['count']} \|")

    def test_readme_names_real_fields(self):
        for field in re.findall(r"`([a-z_]+)`", self.readme.split("Use `index.jsonl`")[1].split("- Use")[0]):
            self.assertIn(field, self.lines[0])


class LinkCheckTests(unittest.TestCase):
    def test_gambling_redirect_is_hijacked(self):
        self.assertEqual(cl.classify("https://a.com/", "https://b.org/", "<title>Best Casino Online</title>"), "hijacked")

    def test_betting_industry_job_board_is_fine(self):
        self.assertEqual(cl.classify("https://a.com/", "https://a.com/", "<title>Sports Betting Jobs</title>"), "ok")

    def test_parked_moved_and_ok(self):
        self.assertEqual(cl.classify("https://a.com/", "https://a.com/", 'window.location.href="/lander"'), "parked")
        self.assertEqual(cl.classify("https://a.com/", "https://b.com/", "<title>Jobs</title>"), "moved")
        self.assertEqual(cl.classify("https://a.com/x", "https://www.a.com/", "<title>Jobs</title>"), "ok")


if __name__ == "__main__":
    unittest.main()
