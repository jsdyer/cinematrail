"""Validate a manually reviewed edition before writing its public directory."""
from datetime import date
from html import escape
import json
import re
from urllib.parse import urlsplit


def catalogue(web, tool):
    data = json.loads((web / "venues.json").read_text(encoding="utf-8"))
    reviewed = date.fromisoformat(data["reviewed"])
    ids, provinces, entries, links, years = set(), set(), [], [], []
    required = ("name", "city", "site", "source", "note")
    for row in data["venues"]:
        slug = row["id"]
        if not re.fullmatch("[a-z][a-z0-9-]*", slug) or slug in ids:
            raise ValueError(f"Invalid or duplicate venue ID {slug}")
        ids.add(slug)
        if not all(isinstance(row.get(key), str) and row[key].strip() for key in required):
            raise ValueError(f"{slug} needs a name, city, site, source and note")
        if row["province"] not in "BC AB SK MB ON QC NB PE NS NL YT NT NU".split():
            raise ValueError(f"{slug} needs a province or territory")
        provinces.add(row["province"])
        if row["kind"] not in ("Drive-in", "Indoor") or row["status"] not in ("former", "programme", "seasonal"):
            raise ValueError(f"Invalid category for {slug}")
        if ("schedule" in row) == (row["status"] == "former"):
            raise ValueError(f"Check schedule and status for {slug}")
        if not row["history"]:
            raise ValueError(f"Empty history for {slug}")
        last = 0
        for year, event in row["history"]:
            if type(year) is not int or not 1880 <= year <= reviewed.year or year < last or not event.strip():
                raise ValueError(f"Check years and entries for {slug}")
            years.append(year)
            last = year
        if "related" in row:
            rel = row["related"]
            if (len(rel) not in (2, 3) or not rel[0].strip() or not re.fullmatch("[a-z-]+", rel[1])
                    or (len(rel) == 3 and not re.fullmatch(r"Q\d+@Q\d+", rel[2]))):
                raise ValueError(f"Check Screen Places link for {slug}")
        directory = []
        for key, label in (("record", row["source"]), ("schedule", "Venue calendar")):
            if key == "schedule" and key not in row:
                continue
            address = row[key]
            url = urlsplit(address)
            if url.scheme != "https" or not url.hostname or url.username is not None or re.search(r"[\s\\]", address):
                raise ValueError(f"Invalid link for {slug}")
            links.append(address)
            directory.append(f'<a href="{escape(address)}">{escape(label)}</a>')
        if row["status"] == "former":
            directory.append("Former cinema")
        entries.append(f'<li>{escape(row["name"])} ({escape(row["city"])}, {row["province"]}) · '
                       + " · ".join(directory) + "</li>")
    if not data["pairs"]:
        raise ValueError("At least one example pair is needed")
    for label, first, second in data["pairs"]:
        if not label.strip() or first == second or not {first, second} <= ids:
            raise ValueError(f"Invalid pair {label}")
    coverage = (f"This selection covers {len(ids)} venues in {len(provinces)} provinces, "
                f"reviewed on {reviewed.day} {reviewed:%B %Y}.")
    url = "https://coolcode.ca" + tool["url"]
    metadata = {
        "@type": "Dataset", "@id": url + "#sources",
        "name": "Selected Canadian cinema histories and programme links",
        "description": coverage + f" Individual milestones span {min(years)} to {max(years)}.",
        "dateModified": reviewed.isoformat(),
        "spatialCoverage": "Canada",
        "creator": {"@type": "Person", "name": "Jeffrey Dyer"},
        "isBasedOn": links,
        "distribution": {"@type": "DataDownload", "contentUrl": url + "venues.json",
                         "encodingFormat": "application/json"},
    }
    return coverage, "<ul>" + "\n".join(entries) + "</ul>", metadata
