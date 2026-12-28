"""Output invariants for GitHub-safe, deterministic ReadmeOS assets.

All statistics below are deliberately small test fixtures, not profile data.
"""
from copy import deepcopy
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET

from readmeos import render
from readmeos.cli import normalise_config
from readmeos.stats import summarise_contributions

NS = {"s": "http://www.w3.org/2000/svg"}


def config_fixture():
    return normalise_config({
        "username": "octocat", "name": "Example Developer", "role": "Research & Engineering",
        "bio": ["A small profile used only by tests."], "status": "Ready",
        "links": [{"label": "GitHub", "url": "https://github.com/octocat"}],
        "projects": [
            {"name": "One", "description": "First test project", "url": "https://github.com/octocat/one"},
            {"name": "Two", "description": "Second test project", "url": "https://github.com/octocat/two"}],
        "stack": [{"name": "Languages", "items": ["Python", "Go"]},
                  {"name": "Data", "items": ["SQL"]},
                  {"name": "Systems", "items": ["Linux"]},
                  {"name": "Tools", "items": ["Git"]}],
    })


def stats_fixture():
    start = date(2026, 12, 24)
    days = [{"date": (start + timedelta(days=i)).isoformat(), "count": count,
             "level": 1 if count else 0} for i, count in enumerate([0, 2, 0, 1, 3])]
    return {
        "username": "octocat", "fetched_at": "2026-12-28T12:00:00Z", "source": "github",
        "contributions": summarise_contributions(days, date(2026, 12, 28), "test_fixture"),
        "totals": {"public_repos": 2, "stars_received": 10, "followers": 11, "following": 0},
        "repositories": [{"name": "One", "language": "Python", "fork": False, "archived": False},
                         {"name": "Two", "language": "Go", "fork": False, "archived": False}],
        "languages": [], "warnings": [],
    }


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)


class RendererTests(unittest.TestCase):
    def test_generated_assets_are_valid_passive_svg_and_readme_references_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            render.render_profile(config_fixture(), stats_fixture(), output)
            assets = list((output / "assets").glob("*.svg"))
            self.assertGreater(len(assets), 10)
            for path in assets:
                with self.subTest(asset=path.name):
                    root = ET.parse(path).getroot()
                    for node in root.iter():
                        name = node.tag.rsplit("}", 1)[-1]
                        self.assertNotIn(name, {"script", "foreignObject", "a", "image", "iframe"})
                        for key, value in node.attrib.items():
                            name = key.rsplit("}", 1)[-1]
                            self.assertFalse(name.lower().startswith("on"), key)
                            self.assertNotIn(name, {"href", "src"})
                            if "url(" in value:
                                self.assertRegex(value, r"^url\(#[A-Za-z][A-Za-z0-9-]*\)$")
            readme = (output / "README.md").read_text()
            references = re.findall(r'(?:src|srcset)="(assets/[^"]+)"', readme)
            self.assertGreater(len(references), 10)
            for reference in references:
                self.assertTrue((output / reference).is_file(), reference)
            parser = _Tags()
            parser.feed(readme)
            self.assertFalse(set(parser.tags) & {"script", "style", "iframe", "svg", "object"})

    def test_input_counts_are_preserved_in_text_and_calendar(self):
        config, stats = config_fixture(), stats_fixture()
        readme = render.readme(config, stats)
        self.assertIn("| GitHub contributions | 6 |", readme)
        self.assertIn("| Stars received | 10 |", readme)
        self.assertIn("| Public repositories | 2 |", readme)
        self.assertIn("| Current streak | 2 |", readme)
        root = ET.fromstring(render.calendar(stats))
        titles = {node.text for node in root.findall(".//s:g/s:title", NS)}
        for day in stats["contributions"]["days"]:
            self.assertIn(f'{day["date"]}: {day["count"]} contributions', titles)

    def test_build_is_deterministic_and_removes_only_obsolete_owned_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            config, stats = config_fixture(), stats_fixture()
            files = render.render_profile(config, stats, output)
            before = {path.relative_to(output): path.read_bytes() for path in files}
            again = render.render_profile(config, stats, output)
            self.assertEqual(before, {path.relative_to(output): path.read_bytes() for path in again})
            unrelated = output / "assets" / "my-own-icon.svg"
            unrelated.write_text("keep this unrelated asset")
            config["projects"] = config["projects"][:1]
            render.render_profile(config, stats, output)
            self.assertFalse((output / "assets" / "project-02.svg").exists())
            self.assertFalse((output / "assets" / "project-02-mobile.svg").exists())
            self.assertEqual(unrelated.read_text(), "keep this unrelated asset")

    def test_config_text_cannot_inject_raw_html_into_svg_or_readme(self):
        config = config_fixture()
        config.update(name='R&D <script>alert(1)</script>', role='<iframe src="https://example.invalid">',
                      bio=['<img src="https://example.invalid/x" onerror="bad()">'])
        ET.fromstring(render.hero(config))
        parser = _Tags()
        parser.feed(render.readme(config, stats_fixture()))
        self.assertNotIn("script", parser.tags)
        self.assertNotIn("iframe", parser.tags)
        self.assertNotIn('onerror="bad()"', render.readme(config, stats_fixture()))

    def test_components_panels_do_not_cover_the_window_status_bar(self):
        for mobile in (False, True):
            with self.subTest(mobile=mobile):
                root = ET.fromstring(render.components(config_fixture(), stats_fixture(), mobile))
                status = [node for node in root.findall("s:rect", NS)
                          if float(node.get("height", 0)) == 22 and float(node.get("width", 0)) > 300]
                self.assertEqual(len(status), 1)
                status_y = float(status[0].get("y"))
                panels = [node for node in root.findall("s:rect", NS)
                          if node.get("fill") == render.WHITE and float(node.get("height", 0)) > 100]
                self.assertEqual(len(panels), 2)
                for panel in panels:
                    self.assertLess(float(panel.get("y")) + float(panel.get("height")), status_y)

    def test_fifty_four_week_calendar_fits_within_its_white_panel(self):
        stats = stats_fixture()
        start = date(2025, 1, 4)  # Saturday plus 366 days spans 54 calendar columns.
        days = [{"date": (start + timedelta(days=i)).isoformat(), "count": 1, "level": 1}
                for i in range(366)]
        stats["contributions"] = summarise_contributions(days, start + timedelta(days=365), "test_fixture")
        root = ET.fromstring(render.calendar(stats))
        panel = [node for node in root.findall("s:rect", NS)
                 if node.get("fill") == render.WHITE and float(node.get("height", 0)) > 100][0]
        right = float(panel.get("x")) + float(panel.get("width"))
        for group in root.findall("s:g", NS):
            if group.find("s:title", NS) is not None:
                block = group.find("s:rect", NS)
                self.assertLess(float(block.get("x")) + float(block.get("width")), right)

    def test_stale_data_has_a_visible_warning_and_preserves_collection_date(self):
        stats = stats_fixture()
        stats["stale"] = True
        stats["source"] = "cache"
        self.assertIn("refresh unavailable", render.readme(config_fixture(), stats))
        self.assertEqual(render.timestamp(stats), "28 Dec 2026")
        self.assertIn("refresh unavailable", render.monitor(stats, mobile=True))

    def test_missing_language_bytes_use_repo_counts_with_an_explicit_label(self):
        title, rows, note = render.language_data(stats_fixture())
        self.assertEqual(title, "Projects by main language")
        self.assertEqual([row[2] for row in rows], ["1 repo", "1 repo"])
        self.assertNotIn("bytes", note)


if __name__ == "__main__":
    unittest.main()
