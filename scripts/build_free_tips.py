#!/usr/bin/env python3
"""Rebuild the WisePunt /free-tips archive and the Bet Tracker meta descriptions.

/free-tips is a Cloudflare Pages pretty URL for free-tips.html, which sits beside
the free-tips/ directory of dated pages. The live file is served with HTTP 200 and
a 0-byte body, so the archive is a blank page while /free-tips/YYYY-MM-DD still
works. The daily publisher is still rewriting that file (the sitemap lastmod moves)
and is willing to replace it with nothing.

This script builds the archive from the dated pages, which are the record, and
refuses to write an empty or incomplete file. It also will not write a file named
`free-tips` with no extension: that name is the directory of dated pages, and a
file with the same name cannot exist next to it.

The Bet Tracker meta descriptions are a separate one-line fix. The page body says
the first 50 logged bets are free, then £10/month. The description, Open Graph
and Twitter tags still ended with "7-day free trial", which is the Full plan.
"""

from __future__ import annotations

import argparse
import html
import os
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

TRACKER_META_OLD = (
    "Send a photo of your bet slip, check the details, and it lands in your own "
    "Google Sheet. Track stakes, results and profit without the admin. 7-day free trial."
)
TRACKER_META_NEW = (
    "Send a photo of your bet slip, check the details, and it lands in your own "
    "Google Sheet. Track stakes, results and profit without the admin. "
    "First 50 bets free, then £10/month."
)

DATE_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.html$")
MIN_ARCHIVE_BYTES = 800


class PublishError(Exception):
    """The output would be empty, incomplete, or written to a clashing path."""


@dataclass(frozen=True)
class Tip:
    iso: str
    label: str
    horse: str
    race: str
    book: str
    odds: str
    units: str
    silk: str | None

    @property
    def href(self) -> str:
        return f"/free-tips/{self.iso}"


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def _field(page: str, pattern: str) -> str | None:
    match = re.search(pattern, page, flags=re.S)
    if not match:
        return None
    return _text(match.group(1))


def parse_tip_page(page: str, iso: str) -> Tip | None:
    """Return one archive row, or None for a 'not posted yet' placeholder."""
    badge = _field(page, r'class="slip-card__badge[^"]*">(.*?)</span>') or ""
    horse = _field(page, r'class="slip-card__sel">(.*?)</p>') or ""
    if "not posted" in badge.lower() or "hasn" in horse.lower() and "posted" in horse.lower():
        return None
    if not horse:
        raise PublishError(f"{iso}: dated page has no horse")
    meta = _field(page, r'class="slip-card__meta">(.*?)</p>') or ""
    parts = [part.strip() for part in meta.split("·")]
    race = parts[0] if parts else ""
    label = parts[-1] if len(parts) >= 3 else _label(iso)
    book = _field(page, r'class="slip-card__brand">(.*?)</span>') or ""
    odds = _field(page, r">Odds</span><strong>(.*?)</strong>") or ""
    if not odds or not book or not race:
        raise PublishError(f"{iso}: dated page is missing odds, book or race")
    units_raw = _field(page, r"P&amp;L \(1pt EW\)</span><strong>(.*?)</strong>")
    if units_raw is None:
        units_raw = _field(page, r"P&L \(1pt EW\)</span><strong>(.*?)</strong>")
    if units_raw:
        units = units_raw.removesuffix(" units").strip()
    else:
        units = "pending"
    silk_match = re.search(r'class="slip-card__silk" src="([^"]+)"', page)
    silk = html.unescape(silk_match.group(1)) if silk_match else None
    return Tip(iso, label, horse, race, book, odds, units, silk)


def _label(iso: str) -> str:
    year, month, day = (int(part) for part in iso.split("-"))
    return date(year, month, day).strftime("%-d %b %Y")


def load_tips(pages_dir: Path) -> list[Tip]:
    if not pages_dir.is_dir():
        raise PublishError(f"{pages_dir} is not a directory of dated tip pages")
    tips: list[Tip] = []
    files = sorted(path for path in pages_dir.iterdir() if DATE_FILE.match(path.name))
    if not files:
        raise PublishError(f"{pages_dir} has no YYYY-MM-DD.html tip pages")
    for path in files:
        iso = DATE_FILE.match(path.name).group(1)
        page = path.read_text(encoding="utf-8")
        if not page.strip():
            raise PublishError(f"{path.name} is empty; refusing to build an archive from it")
        tip = parse_tip_page(page, iso)
        if tip is not None:
            tips.append(tip)
    if not tips:
        raise PublishError("no published free tips to list; refusing to write an empty archive")
    tips.sort(key=lambda tip: tip.iso, reverse=True)
    return tips


def _units_class(units: str) -> str:
    if units.startswith("+") and units not in {"+0", "+0.0"}:
        return "ev ev--pos"
    if units.startswith("-"):
        return "ev ev--neg"
    return ""


def render_main(tips: list[Tip]) -> str:
    rows = []
    for tip in tips:
        silk = ""
        if tip.silk:
            silk = (
                f'<img class="tip-silk" src="{html.escape(tip.silk, quote=True)}" '
                f'alt="" width="28" height="28" loading="lazy" /> '
            )
        unit_class = _units_class(tip.units)
        class_attr = f' class="{unit_class}"' if unit_class else ""
        rows.append(
            "<tr>"
            f'<td><a href="{tip.href}">{html.escape(tip.label)}</a></td>'
            f'<td><span class="tip-horse">{silk}'
            f'<a href="{tip.href}">{html.escape(tip.horse)}</a></span></td>'
            f"<td>{html.escape(tip.race)}</td>"
            f"<td>{html.escape(tip.odds)} {html.escape(tip.book)}</td>"
            f"<td{class_attr}>{html.escape(tip.units)}</td>"
            "</tr>"
        )
    body = "\n".join(rows)
    return f"""    <div class="container legal__wrap">
      <nav class="breadcrumb" aria-label="Breadcrumb" style="font-size:.85rem;opacity:.75;margin-bottom:.5rem"><a href="/">Home</a> › Free tips</nav>
      <h1>Free each-way tips archive</h1>
      <p class="legal__lede">One public free alert a day from WisePunt (wisepunt.co.uk), when there’s value. Results counted at 1 point each-way level stakes (units). <a href="/each-way-tips-today">Today’s tip</a>.</p>
      <div class="compare-wrap">
        <table class="free-tips-table compare">
          <thead>
            <tr><th>Date</th><th>Horse</th><th>Race</th><th>Price</th><th>Units</th></tr>
          </thead>
          <tbody>
{body}
          </tbody>
        </table>
      </div>
    </div>"""


def render_head(tips: list[Tip]) -> str:
    description = (
        "Every public free each-way tip from WisePunt, with the horse, price and "
        "units result at 1 point each-way level stakes."
    )
    items = []
    for index, tip in enumerate(tips, start=1):
        items.append(
            '{"@type":"ListItem","position":%d,"name":%s,"url":"https://www.wisepunt.co.uk%s"}'
            % (index, _json_str(f"{tip.label} — {tip.horse}"), tip.href)
        )
    graph = (
        '{"@context":"https://schema.org","@graph":['
        '{"@type":"Organization","@id":"https://www.wisepunt.co.uk/#org","name":"WisePunt",'
        '"url":"https://www.wisepunt.co.uk/","sameAs":["https://x.com/WisePuntUK",'
        '"https://t.me/wisepuntfree","https://t.me/WisePuntBot"]},'
        '{"@type":"CollectionPage","name":"Free each-way tips archive",'
        '"url":"https://www.wisepunt.co.uk/free-tips","isPartOf":{"@id":"https://www.wisepunt.co.uk/#org"},'
        f'"description":{_json_str(description)},'
        '"mainEntity":{"@type":"ItemList","itemListElement":[' + ",".join(items) + "]}},"
        '{"@type":"BreadcrumbList","itemListElement":['
        '{"@type":"ListItem","position":1,"name":"Home","item":"https://www.wisepunt.co.uk/"},'
        '{"@type":"ListItem","position":2,"name":"Free tips","item":"https://www.wisepunt.co.uk/free-tips"}]}'
        "]}"
    )
    desc = html.escape(description, quote=True)
    return f"""<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Free each-way tips archive | WisePunt</title>
  <meta name="description" content="{desc}" />
  <meta name="theme-color" content="#0B1410" />
  <link rel="canonical" href="https://www.wisepunt.co.uk/free-tips" />
  <meta property="og:type" content="website" />
  <meta property="og:site_name" content="WisePunt" />
  <meta property="og:url" content="https://www.wisepunt.co.uk/free-tips" />
  <meta property="og:title" content="Free each-way tips archive | WisePunt" />
  <meta property="og:description" content="{desc}" />
  <meta property="og:image" content="https://www.wisepunt.co.uk/og.png?v=20260930" />
  <meta property="og:locale" content="en_GB" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:site" content="@WisePuntUK" />
  <meta name="twitter:title" content="Free each-way tips archive | WisePunt" />
  <meta name="twitter:description" content="{desc}" />
  <meta name="twitter:image" content="https://www.wisepunt.co.uk/og.png?v=20260930" />
  <link rel="icon" href="/favicon.ico" sizes="any" />
  <link rel="stylesheet" href="/fonts/fonts.css" />
  <link rel="stylesheet" href="/styles.css?v=20261121xfollow" />
  <script type="application/ld+json">
{graph}
  </script>
</head>"""


def _json_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_archive(tips: list[Tip], template: str | None = None) -> str:
    if not tips:
        raise PublishError("refusing to render an archive with no tips")
    main = render_main(tips)
    head = render_head(tips)
    if template:
        page = re.sub(r"<head>.*?</head>", head, template, count=1, flags=re.S)
        page, count = re.subn(
            r"<main\b[^>]*>.*?</main>",
            '<main id="main" class="legal page-answer">\n' + main + "\n  </main>",
            page,
            count=1,
            flags=re.S,
        )
        if count != 1 or "<head>" not in page:
            raise PublishError("tip page template has no head or main to reuse")
        return page
    return (
        "<!DOCTYPE html>\n<html lang=\"en-GB\">\n"
        + head
        + "\n<body>\n<main id=\"main\" class=\"legal page-answer\">\n"
        + main
        + "\n</main>\n</body>\n</html>\n"
    )


def archive_problems(page: str, tips: list[Tip]) -> str | None:
    if not page.strip():
        return "archive HTML is empty"
    if len(page.encode("utf-8")) < MIN_ARCHIVE_BYTES:
        return "archive HTML is too small to be the index page"
    if "<table" not in page or "free-tips-table" not in page:
        return "archive HTML has no free-tips table"
    missing = [tip.iso for tip in tips if f'href="/free-tips/{tip.iso}"' not in page]
    if missing:
        return "archive is missing links for " + ", ".join(missing[:5])
    if page.count("<tr>") < len(tips) + 1:
        return "archive table has fewer rows than published tips"
    return None


def assert_output_path(dest: Path) -> None:
    """Pages serves free-tips.html at /free-tips. A file named free-tips clashes with the directory."""
    if dest.exists() and dest.is_dir():
        raise PublishError(
            f"{dest} is a directory. Write free-tips.html beside the free-tips/ folder."
        )
    if dest.name == "free-tips":
        raise PublishError(
            "refusing to write a file named free-tips (no extension). "
            "That name is the dated-pages directory, so the write cannot succeed "
            "and an empty free-tips.html is what /free-tips then serves."
        )


def write_archive(dest: Path, page: str, tips: list[Tip]) -> None:
    assert_output_path(dest)
    problem = archive_problems(page, tips)
    if problem:
        raise PublishError(f"refusing to write {dest.name}: {problem}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(dest.name + ".tmp")
    temporary.write_text(page, encoding="utf-8")
    if temporary.stat().st_size == 0:
        temporary.unlink(missing_ok=True)
        raise PublishError(f"refusing to replace {dest.name} with a 0-byte file")
    os.replace(temporary, dest)


def build_archive(pages_dir: Path, dest: Path, template: Path | None = None) -> list[Tip]:
    tips = load_tips(pages_dir)
    chrome = None
    if template is not None:
        chrome = template.read_text(encoding="utf-8")
    elif tips:
        newest = pages_dir / f"{tips[0].iso}.html"
        if newest.is_file():
            chrome = newest.read_text(encoding="utf-8")
    page = render_archive(tips, chrome)
    write_archive(dest, page, tips)
    return tips


def fix_tracker_meta(page: str) -> str:
    """Replace the three Bet Tracker meta descriptions. Leave every other string alone."""
    old_count = page.count(TRACKER_META_OLD)
    new_count = page.count(TRACKER_META_NEW)
    if old_count == 0 and new_count == 3:
        return page
    if old_count != 3:
        raise PublishError(
            f"expected the old Bet Tracker meta sentence 3 times, found {old_count}. "
            "Refusing to edit the page."
        )
    updated = page.replace(TRACKER_META_OLD, TRACKER_META_NEW)
    if updated.count(TRACKER_META_NEW) != 3 or TRACKER_META_OLD in updated:
        raise PublishError("Bet Tracker meta rewrite did not land on exactly three tags")
    # The Full plan on the same page still has a trial. Do not touch that copy.
    if "Start 7-day free trial" not in updated or "<strong>7-day free trial.</strong>" not in updated:
        raise PublishError("rewrite would have changed the Full plan trial copy")
    if "£25" not in updated or "£10/month" not in updated:
        raise PublishError("rewrite would have dropped a price")
    for attr in ("name=\"description\"", "property=\"og:description\"", "name=\"twitter:description\""):
        match = re.search(attr + r" content=\"([^\"]*)\"", updated)
        if not match or "7-day free trial" in match.group(1) or "First 50 bets free, then £10/month." not in match.group(1):
            raise PublishError(f"{attr} was not updated")
    return updated


def write_tracker_meta(path: Path) -> None:
    original = path.read_text(encoding="utf-8")
    updated = fix_tracker_meta(original)
    if updated == original:
        return
    if not updated.strip():
        raise PublishError("refusing to write an empty log-bets page")
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(updated, encoding="utf-8")
    if temporary.stat().st_size == 0:
        temporary.unlink(missing_ok=True)
        raise PublishError("refusing to write a 0-byte log-bets page")
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=Path, help="Directory of free-tips/YYYY-MM-DD.html pages")
    parser.add_argument("--out", type=Path, help="Destination free-tips.html (not the free-tips/ directory)")
    parser.add_argument("--template", type=Path, help="Optional full tip page whose header and footer to reuse")
    parser.add_argument("--log-bets", type=Path, help="log-bets.html whose meta descriptions should be corrected")
    args = parser.parse_args(argv)
    try:
        if args.pages or args.out:
            if not args.pages or not args.out:
                raise PublishError("pass both --pages and --out")
            tips = build_archive(args.pages, args.out, args.template)
            print(f"wrote {args.out} ({args.out.stat().st_size} bytes, {len(tips)} tips)")
        if args.log_bets:
            before = args.log_bets.stat().st_size
            write_tracker_meta(args.log_bets)
            print(f"updated {args.log_bets} ({before} -> {args.log_bets.stat().st_size} bytes)")
        if not args.pages and not args.log_bets:
            raise PublishError("nothing to do")
    except PublishError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
