#!/usr/bin/env python3
"""Guards for the free-tips archive publisher and the Bet Tracker meta fix."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_free_tips as publisher


TIP = """<!DOCTYPE html>
<html><head><title>t</title></head><body>
<main id="main">
<div class="slip-card__top"><span class="slip-card__brand">{book}</span><span class="slip-card__badge slip-card__badge--won">{badge}</span></div>
<div class="slip-card__head"><img class="slip-card__silk" src="https://silks.example/silk?body=solid:black&amp;cap=solid:white" alt="silks" /><div>
<p class="slip-card__sel">{horse}</p>
<p class="slip-card__meta">{race} · Each-way · {label}</p>
</div></div>
<div class="slip-card__grid"><span>Odds</span><strong>{odds}</strong><span>Each-way</span><strong>1/5 odds, 3 places</strong><span>Result</span><strong>{result}</strong>{pnl}</div>
</main>
<footer class="footer"><a href="/free-tips">Free tips archive</a></footer>
</body></html>
"""

PLACEHOLDER = """<!DOCTYPE html><html><head><title>t</title></head><body><main id="main">
<div class="slip-card__top"><span class="slip-card__brand">WisePunt</span><span class="slip-card__badge slip-card__badge--pending">Not posted yet</span></div>
<p class="slip-card__sel">Today’s free tip hasn’t been posted yet</p>
<p class="slip-card__meta">15 Dec 2026 · Usually posted around 10:30 UK, only when there is value</p>
</main></body></html>
"""


def tip_html(horse, iso_label, race, book, odds, result, units=None):
    pnl = ""
    if units is not None:
        pnl = f"<span>P&amp;L (1pt EW)</span><strong>{units} units</strong>"
    return TIP.format(
        book=book,
        badge=result,
        horse=horse,
        race=race,
        label=iso_label,
        odds=odds,
        result=result,
        pnl=pnl,
    )


class ArchiveTests(unittest.TestCase):
    def write_pages(self, root: Path) -> Path:
        pages = root / "free-tips"
        pages.mkdir()
        (pages / "2026-10-28.html").write_text(
            tip_html("Oolong Poobong", "28 Oct 2026", "Nottingham 14:16", "BetVictor", "14/1", "Won", "+16.8"),
            encoding="utf-8",
        )
        (pages / "2026-12-14.html").write_text(
            tip_html("Staniel Cay", "14 Dec 2026", "Lingfield 14:12", "Bet365", "3/1", "Lost", "-2.0"),
            encoding="utf-8",
        )
        (pages / "2026-12-15.html").write_text(PLACEHOLDER, encoding="utf-8")
        (pages / "2026-12-16.html").write_text(
            tip_html("The Walk", "16 Dec 2026", "Newbury 13:35", "Bet365", "7/2", "Pending"),
            encoding="utf-8",
        )
        return pages

    def test_archive_lists_dated_pages_newest_first_and_skips_placeholders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pages = self.write_pages(root)
            dest = root / "free-tips.html"
            tips = publisher.build_archive(pages, dest)
            page = dest.read_text(encoding="utf-8")
            self.assertEqual([tip.iso for tip in tips], ["2026-12-16", "2026-12-14", "2026-10-28"])
            self.assertGreater(dest.stat().st_size, publisher.MIN_ARCHIVE_BYTES)
            self.assertIn("Free tips archive", page)
            self.assertIn('href="/free-tips/2026-12-16"', page)
            self.assertIn("The Walk", page)
            self.assertIn("Staniel Cay", page)
            self.assertIn("Oolong Poobong", page)
            self.assertIn("pending", page)
            self.assertIn("+16.8", page)
            self.assertIn("-2.0", page)
            self.assertIn("7/2 Bet365", page)
            self.assertNotIn("hasn’t been posted", page)
            self.assertLess(page.find("2026-12-16"), page.find("2026-10-28"))
            # Header chrome from the newest dated page is kept, including the footer link.
            self.assertIn("<footer", page)

    def test_refuses_empty_output_and_leaves_the_previous_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "free-tips.html"
            dest.write_text("previous good archive" + ("x" * 900), encoding="utf-8")
            before = dest.read_bytes()
            with self.assertRaises(publisher.PublishError):
                publisher.write_archive(dest, "", [])
            with self.assertRaises(publisher.PublishError):
                publisher.write_archive(dest, "<html></html>", [])
            self.assertEqual(dest.read_bytes(), before)
            self.assertFalse((root / "free-tips.html.tmp").exists())

    def test_refuses_a_file_named_free_tips_with_no_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pages = self.write_pages(root)
            clash = root / "free-tips-file"
            # The dated directory is already named free-tips. A sibling file of that
            # exact name is the clash; simulate it with the path check.
            with self.assertRaises(publisher.PublishError):
                publisher.assert_output_path(pages)
            with self.assertRaises(publisher.PublishError):
                publisher.build_archive(pages, root / "free-tips")
            self.assertTrue(pages.is_dir())
            self.assertFalse(clash.exists())

    def test_no_dated_pages_does_not_create_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pages = root / "free-tips"
            pages.mkdir()
            dest = root / "free-tips.html"
            with self.assertRaises(publisher.PublishError):
                publisher.build_archive(pages, dest)
            self.assertFalse(dest.exists())

    def test_broken_dated_page_does_not_publish_a_short_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pages = self.write_pages(root)
            (pages / "2026-11-01.html").write_text("<html>no tip here</html>", encoding="utf-8")
            dest = root / "free-tips.html"
            with self.assertRaises(publisher.PublishError):
                publisher.build_archive(pages, dest)
            self.assertFalse(dest.exists())


class TrackerMetaTests(unittest.TestCase):
    PAGE = """<!DOCTYPE html>
<head>
  <meta name="description" content="{old}" />
  <meta property="og:description" content="{old}" />
  <meta name="twitter:description" content="{old}" />
</head>
<body>
  <p class="price-card__amount">£25<span>/month</span></p>
  <p class="price-card__blurb"><strong>7-day free trial.</strong> Cancel before it ends and you pay nothing.</p>
  <a href="https://buy.stripe.com/example">Start 7-day free trial</a>
  <p class="price-card__amount">£10<span>/month</span></p>
  <p class="price-card__blurb"><strong>First 50 bets free.</strong> Then £10/month.</p>
</body>
""".format(old=publisher.TRACKER_META_OLD)

    def test_rewrites_only_the_three_meta_descriptions(self):
        updated = publisher.fix_tracker_meta(self.PAGE)
        self.assertEqual(updated.count(publisher.TRACKER_META_NEW), 3)
        self.assertNotIn(publisher.TRACKER_META_OLD, updated)
        self.assertIn("<strong>7-day free trial.</strong>", updated)
        self.assertIn("Start 7-day free trial", updated)
        self.assertIn("£25", updated)
        self.assertIn("£10/month", updated)
        self.assertIn("First 50 bets free.", updated)

    def test_is_idempotent(self):
        once = publisher.fix_tracker_meta(self.PAGE)
        twice = publisher.fix_tracker_meta(once)
        self.assertEqual(once, twice)

    def test_refuses_to_guess_when_the_meta_sentence_is_missing(self):
        with self.assertRaises(publisher.PublishError):
            publisher.fix_tracker_meta("<html><p>7-day free trial.</p></html>")


if __name__ == "__main__":
    unittest.main()
