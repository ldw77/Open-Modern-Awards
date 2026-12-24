"""Build award rulesets and rulebooks without a model. Run from any directory.

Labels and clause locators come from the viewer's paragraph styles, printed
numbers and document order. Passages these cannot settle carry a review reason.
"""

import os
from pathlib import Path
import re
import tempfile
import time

from award_database import save
from award_labels import edition_id
from award_text import extract, rulebook
from ingest import digest, save_json, validate


ROOT = Path(__file__).resolve().parent
OUTPUT = Path("rulesets") / "direct"
DATABASE = "awards.sqlite"
METHOD = "direct/1"
MINIMUM_STYLED = 0.5
INPUTS = ("direct_ingest.py", "award_text.py")

NUMBER = re.compile(r"(\d+[A-Z]*(?:\.\d+[A-Z]*)*|[A-Z](?:\.\d+[A-Z]*)+)\.?(?=[\s—–-]|$)")
DOUBLED = re.compile(r"\d+[A-Z]*\.\d+[A-Z]*\s+(\d+[A-Z]+\.\d+[A-Z]*)(?=\s)")
LETTER = re.compile(r"\(([A-Za-z]{1,5}|\d{1,2})\)")
SECTION = re.compile(r"((?:Part|Schedule|Appendix|Division)\s+(?:\d+[A-Z]*|[A-Z]\d*))\b", re.I)
AMENDED = re.compile(r"\[(?:New\s+)?(\d+[A-Z]*(?:\.\d+[A-Z]*)*|[A-Z](?:\.\d+[A-Z]*)+)((?:\([A-Za-z]+\))*)"
                     r"(?=[\s,;:]|$)")
NOTE = re.compile(r"notes?\b\s*(?:\d+\s*)?[:.—–-]|notes?$", re.I)
EXAMPLE = re.compile(r"examples?\b\s*(?:\d+\s*)?(?:[:.—–-]|$)", re.I)
MEANING = re.compile(r"(?<!by )(?<!no )(?<!other )(?<!regular )\bmeans\b(?! of\b| to\b)|\b(?:has|have) the (?:same )?meaning\b")
OPENING = re.compile(r"\S+\s+In (?:this|clauses?|schedule|part)\b[^:]*(?::|\bmeans\b|\bincludes\b)", re.I)
WHOLE_CLAUSE = re.compile(r"note:\s*in addition to clause (\d+[A-Z]*),", re.I)
CAPTION = re.compile(r"table\s+\w+\s*[—–-]", re.I)
FOOTNOTE = re.compile(r"(?:\d{1,2}|\*+|[†‡])\s*[A-Z]")
OPERATIVE = re.compile(r"\b(?:must|will be (?:paid|entitled)|is entitled|are entitled|may not|is payable)\b")
FORM = re.compile(r"\b(?:agreement (?:to|for)|time off instead)\b", re.I)
BLANK = re.compile(r"_{3,}")
# Viewer styles. Rank of each numbered style: 1 clause, 2 subclause, 3 paragraph, 4 subparagraph, 5 item.
CONTENTS = re.compile(r"(?:Mso)?TOC", re.I)
RANKED = re.compile(r"(?:Sub)?Level([1-9])")
DEPENDENT = re.compile(r"(?:Block|BlockLevel|Bullet)([1-9])")


class Reader:
    """Carry section, clause and note context through one document in order."""

    def __init__(self):
        self.started = False
        self.section = None
        self.number = None
        self.letters = {}
        self.definitions = 0
        self.classifications = False
        self.form = False
        self.aside = None
        self.defined = None
        self.after_table = False

    def locator(self, rank=9):
        if self.number is None:
            return self.section
        return self.number + "".join(self.letters[key] for key in sorted(self.letters) if key <= rank)

    def enter(self, rank, text):
        """Record a printed number and return whether one was present."""
        self.aside = None
        self.letters = {key: value for key, value in self.letters.items() if key < rank}
        number = NUMBER.match(text)
        if number:
            # A renumbered heading can print both numbers, such as "37.11 37A.9". The second is current.
            number = DOUBLED.match(text) or number
            self.number = number[1]
            self.letters = {}
            rest = LETTER.match(text[number.end():].lstrip())
            if rest and rank >= 3:
                self.letters[rank] = rest[0]
            return True
        letter = LETTER.match(text)
        if letter and rank >= 3:
            self.letters[rank] = letter[0]
            return True
        return False

    def read(self, block):
        """Return kind, clause and review reason for the next source block."""
        if "cells" in block:
            self.after_table = True
            return "table", self.locator(), None
        text = block["text"]
        after_table, self.after_table = self.after_table, False
        style = (block.get("style") or "").split()
        style = style[0] if style else ""
        plain = re.sub(r"[^A-Za-z0-9]", "", style)
        if CONTENTS.match(plain):
            self.started = True
            return "contents", self.printed(text), None
        if plain in ("h1", "h2", "h3"):
            return "heading", None, None
        if plain in ("Header", "Footer"):
            return "other", None, "Page header or footer repeated in the source"
        if plain.lower().startswith("hist") or text.startswith("[") and re.search(r"\bPR\d{5,}", text):
            return "history", self.amended(text), None
        if plain in ("Partheading", "Subdocument") or RANKED.match(plain):
            self.started = True
        if not self.started:
            return "history", None, None
        if plain == "Partheading" or plain == "Subdocument":
            return self.open_section(text)
        ranked = RANKED.match(plain)
        if ranked:
            return self.numbered(int(ranked[1]), "Bold" in plain, plain.startswith("Sub"), text)
        if after_table and FOOTNOTE.match(text):
            self.after_table = True
            return "note", self.locator(), None
        return self.unnumbered(plain, text)

    @staticmethod
    def printed(text):
        found = SECTION.match(text) or NUMBER.match(text)
        return found[1] if found else None

    def amended(self, text):
        found = AMENDED.match(text)
        if found:
            return found[1] + found[2]
        return self.locator(2) if self.started else None

    def open_section(self, text):
        found = SECTION.match(text)
        self.section = found[1] if found else None
        self.number, self.letters, self.aside, self.defined = None, {}, None, None
        self.definitions = 0
        # Parts such as "Types of Employment and Classifications" hold ordinary rules.
        self.classifications = bool(re.match(r"(?:schedule|appendix)\b.*classification", text, re.I))
        self.form = bool(FORM.search(text)) and not self.classifications
        return "heading", self.section, None if found else "Section heading has no printed number"

    def numbered(self, rank, bold, schedule, text):
        aside = self.aside
        letter = LETTER.match(text)
        if aside and letter and (rank == 5 or rank == 4 and not re.fullmatch("[ivxl]+", letter[1])):
            return aside, self.locator(), None
        found = self.enter(rank, text)
        if self.defined and rank <= self.defined:
            self.defined = None
        title = rank == 1 and (not schedule or len(text) < 120 and text[-1] not in ".;:,")
        if title or bold:
            if self.definitions >= rank:
                self.definitions = 0
            if re.search(r"\bdefinitions?\b", text, re.I) and not self.classifications:
                self.definitions = rank
            review = None if found else "Heading has no printed number"
            return "heading", self.locator(), review
        kind, review = self.meaning(text, rank)
        if not found:
            review = review or "Numbered style without a printed number"
        return kind, self.locator(), review

    def unnumbered(self, plain, text):
        rank = DEPENDENT.match(plain)
        clause = self.locator(int(rank[1]) + 1 if rank else 9)
        if NOTE.match(text) or plain == "note":
            whole = WHOLE_CLAUSE.match(text)
            if whole and self.number and self.number.split(".")[0] == whole[1]:
                self.number, self.letters = whole[1], {}
                clause = self.number
            self.aside = "note"
            return "note", clause, None
        if EXAMPLE.match(text):
            self.aside = "example"
            return "example", clause, None
        if CAPTION.match(text) and not MEANING.search(text):
            return "heading", clause, None
        if self.aside and (LETTER.match(text) or plain.startswith("Bullet")):
            return self.aside, clause, None
        if self.aside == "example":
            return "example", clause, "Follows an example without its own label"
        self.aside = None
        if BLANK.search(text):
            return "other", clause, "Form field"
        if self.form:
            return "rule", clause, "Form wording"
        if not rank:
            if re.match(r"\d+\s", text) or re.match("see ", text, re.I):
                return "note", clause, None
            kind, review = self.meaning(text)
            return kind, clause, review or f"Unnumbered paragraph with style {plain or 'none'}"
        kind, review = self.meaning(text)
        return kind, clause, review

    def meaning(self, text, rank=None):
        """Separate definitions from rules using the enclosing clause, then the words."""
        if self.definitions:
            return "definition", None
        if self.classifications:
            if OPERATIVE.search(text):
                return "rule", "Operative wording inside a classification schedule"
            return "definition", None
        if self.defined and (rank is None or rank > self.defined):
            return "definition", None
        if rank and OPENING.match(text):
            self.defined = rank
            return "definition", "Definition wording outside a definitions clause"
        if MEANING.search(text[:200]):
            if rank and text.endswith((":", "—", "of the following")):
                self.defined = rank
            return "definition", "Definition wording outside a definitions clause"
        return "rule", None


def styled(block):
    plain = re.sub(r"[^A-Za-z0-9]", "", block.get("style") or "")
    return bool(RANKED.match(plain) or DEPENDENT.match(plain) or plain in ("Partheading", "Subdocument", "History")
                or CONTENTS.match(plain))


def classify(blocks):
    """Label every block, or refuse a page whose styles do not show its structure."""
    paragraphs = [block for block in blocks if "text" in block]
    share = sum(map(styled, paragraphs)) / max(len(paragraphs), 1)
    if share < MINIMUM_STYLED:
        raise ValueError(f"only {share:.0%} of paragraphs have clause styles. Use ingest.py for this version")
    reader = Reader()
    return [[block["id"], *reader.read(block)] for block in blocks]


def prepare(source, configuration):
    code = source.stem[:8]  # Pinned files are named <code>-<edition>.html.
    raw = source.read_bytes()
    blocks = extract(raw, code)
    labels = classify(blocks)
    validate(labels, blocks)
    for block, (_, kind, clause, review) in zip(blocks, labels):
        block.update(kind=kind, clause=clause, review=review)
    sha = digest(raw)
    document = {
        "award": code,
        "title": next(block["text"] for block in blocks if block.get("style") == "h1"),
        "source": source.relative_to(ROOT).as_posix(), "source_sha256": sha, "model": METHOD,
        "run_id": digest((sha + configuration).encode()),
        "review_ids": [block["id"] for block in blocks if block["review"]],
        "blocks": blocks,
    }
    destination = ROOT / OUTPUT / source.stem
    destination.mkdir(parents=True, exist_ok=True)
    save_json(destination / "ruleset.json", document)
    book = rulebook(document).replace(f"](../../awards/{code}.html)", f"](../../../{document['source']})")
    with tempfile.NamedTemporaryFile(mode="w", dir=destination, encoding="utf-8",
                                     newline="\n", delete=False) as handle:
        handle.write(book)
    os.replace(handle.name, destination / "rulebook.md")
    return document


def main():
    code = "MA[0-9][0-9][0-9][0-9][0-9][0-9]"
    sources = sorted([*(ROOT / "awards").glob(f"{code}.html"), *(ROOT / "awards" / "pinned").glob(f"{code}-*.html")])
    if not sources:
        raise SystemExit("No award snapshots found. Run download_pinned.py or download_awards.py first.")
    configuration = METHOD + "".join(digest((ROOT / name).read_text(encoding="utf-8").encode()) for name in INPUTS)
    started = time.perf_counter()
    total = flagged = 0
    failures = []
    documents = []
    for source in sources:
        try:
            document = prepare(source, configuration)
        except (ValueError, UnicodeDecodeError) as exc:
            failures.append(source.stem)
            print(f"{source.stem} failed: {exc}")
            continue
        blocks, reviews = len(document["blocks"]), len(document["review_ids"])
        total += blocks
        flagged += reviews
        documents.append((source.stem, edition_id(source.read_bytes()), document))
        print(f"{source.stem} {blocks} passages, {reviews} to review")
    if documents:
        save(ROOT / OUTPUT / DATABASE, documents)
        print(f"Saved {(OUTPUT / DATABASE).as_posix()} for searching across awards")
    print(f"{len(sources) - len(failures)} of {len(sources)} awards, {total} passages, {flagged} to review, "
          f"{time.perf_counter() - started:.1f} seconds")
    if failures:
        raise SystemExit("Failed: " + ", ".join(failures))


if __name__ == "__main__":
    main()
