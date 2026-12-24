"""Rebuild the Hospitality SQLite seed from the pinned award edition."""
from decimal import Decimal
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PILOTS = HERE.parent
CLERKS = PILOTS / "clerks_overtime"
sys.path.append(str(CLERKS))
from build_evidence import extract, insert, verified  # noqa: E402

AWARD = "MA000009"
EDITION = "9267c0dd-21ef-f111-84e7-000d3a6ac987"
SOURCE_HASH = "d669c1d0432aa71754429235eb44e2cbd744153280504a4c7116075dc4c68fb9"
LIBRARY = f"https://library.fairwork.gov.au/award/?krn={AWARD}&awardid={EDITION}"

REVIEW = (
    ("ordinary_trigger", "28.2(a)", "P000874", "P000874", "_Ref503436033", "in excess of their ordinary hours"),
    ("day_off_trigger", "28.2(d)", "P000877", "P000877", "_Ref503436033", "rostered day off or an accrued day off"),
    ("day_off_floor", "28.2(e)–(f)", "P000878", "P000879", "_Ref503436033", "minimum of 4 hours"),
    ("daily_reset", "28.3", "P000880", "P000880", "_Toc243897726", "stands alone"),
    ("basis", "28.4 and Definitions", "P000882", "P000882", "_Ref495571016", "employee’s ordinary hourly rate"),
    ("allowances", "Clause 2 / ordinary hourly rate", "P000144", "P000144", "_Toc243897695", "plus any all-purpose allowances"),
    ("weekday_1", "28.4 / Table 13 / first 2 hours", "P000885", "P000885", "_Ref495571016", "Monday to Friday"),
    ("weekday_2", "28.4 / Table 13 / after 2 hours", "P000886", "P000886", "_Ref495571016", "Monday to Friday"),
    ("weekend", "28.4 / Table 13 / weekend and rostered day off", "P000887", "P000888", "_Ref495571016", "Midnight Friday"),
    ("holiday", "28.4 note 1 / clause 29 / Schedule B.2.2", "P000889", "P000889", "_Toc243897727", "public holiday"),
    ("rate", "Schedule B.2.2 / Level 1", "P001557", "P001557", "sched_b", "Level 1"),
    ("time_off", "28.5(d)", "P000900", "P000900", "_Ref486863024", "the same as the number of overtime hours worked"),
)


def reviewed_source():
    raw = verified(AWARD, EDITION)
    source = raw.decode("utf-8-sig")
    blocks = {b["id"]: b for b in extract(raw, AWARD)}
    references = {}
    for key, clause, first, last, anchor, phrase in REVIEW:
        if first not in blocks or last not in blocks:
            raise ValueError(f"Missing source blocks for {clause}")
        b = blocks[first]
        content = b.get("text") or " ".join(c["text"] for c in b["cells"])
        if phrase not in content or not re.search(r"""(?:name|id)=["']""" + re.escape(anchor) + r"""["']""", source):
            raise ValueError(f"Unverified source evidence for {clause}")
        references[key] = {"clause": clause, "first": first, "last": last, "url": LIBRARY + "#" + anchor}
    if ("continuous from the previous day" not in blocks["P000879"]["text"]
            or "normal roster that began on the day before" not in blocks["P000879"]["text"]):
        raise ValueError("Unverified minimum-payment exceptions")
    return blocks, references


def build_seed():
    blocks, refs = reviewed_source()
    rows = ["-- Generated from the pinned Hospitality Award by build_hospitality.py.", "BEGIN;",
            insert("rate_schedule", EDITION, AWARD, SOURCE_HASH, LIBRARY, "2026-07-01", None)]

    def cite(key, locator, first, last, anchor):
        rows.append(insert("evidence", EDITION, key, locator, first, last, anchor))

    for key, ref in refs.items():
        cite(key, ref["clause"], ref["first"], ref["last"], "#" + ref["url"].split("#", 1)[1])
    cite("floor", "28.2(e)", "P000878", "P000878", "#_Ref503436033")
    cite("floor-exceptions", "28.2(f)", "P000879", "P000879", "#_Ref503436033")
    if ("all-purpose allowances" not in blocks["P001529"]["text"]
            or "must be added to the minimum hourly rate" not in blocks["P001530"]["text"]):
        raise ValueError("Unexpected Schedule B.1 allowance basis")
    cite("basis-formula", "Schedule B.1.1–B.1.2", "P001529", "P001531", "#sched_b")

    for roster, trigger, key in (
        ("ordinary", "excess_ordinary", "ordinary_trigger"),
        ("rostered_day_off", "required_day_off", "day_off_trigger"),
        ("accrued_day_off", "required_day_off", "day_off_trigger"),
    ):
        rows.append(insert("overtime_eligibility_context", EDITION, roster, trigger, key))
        if roster != "ordinary":
            rows.append(insert("overtime_engagement_minimum", EDITION, roster, 240, "floor", "floor-exceptions"))

    band_specs = (
        (1, 0, 120, 150, "weekday", "weekday_1", "P000885"),
        (2, 120, None, 200, "weekday", "weekday_2", "P000886"),
        (3, 0, None, 200, "weekend", "table-weekend", "P000887"),
        (4, 0, None, 200, "rostered_day_off", "table-rostered-off", "P000888"),
    )
    cite("table-weekend", "28.4 / Table 13 / weekend", "P000887", "P000887", "#_Ref495571016")
    cite("table-rostered-off", "28.4 / Table 13 / rostered day off", "P000888", "P000888", "#_Ref495571016")
    for band, start, stop, percent, context, key, blockid in band_specs:
        if blocks[blockid]["cells"][1]["text"] != f"{percent}%":
            raise ValueError("The Table 13 percentages differ from the reviewed profile")
        rows.append(insert("daily_overtime_band", EDITION, band, start, stop, percent, key))
        rows.append(insert("overtime_context_band", EDITION, band, context))

    if any("ppc 01Jul26" not in blocks[block]["text"] for block in ("P001535", "P001550")):
        raise ValueError("The table version does not support the selected pay-period date")
    for index in range(7):
        ordinary_id = f"P{1540 + index:06d}"
        overtime_id = f"P{1556 + index:06d}"
        label, minimum, *_ = [cell["text"] for cell in blocks[ordinary_id]["cells"]]
        rate_label, first, later, flat, _ = [cell["text"] for cell in blocks[overtime_id]["cells"]]
        if label != rate_label:
            raise ValueError("Schedule B classifications do not align")
        base_key, rate_key = f"base-{index}", f"rate-{index}"
        cite(base_key, f"Schedule B.2.1 / {label} / ordinary hours", ordinary_id, ordinary_id, "#sched_b")
        cite(rate_key, f"Schedule B.2.2 / {label}", overtime_id, overtime_id, "#sched_b")
        rows.append(insert("classification_rate_basis", EDITION, label, int(Decimal(minimum)*100),
                           base_key, "basis-formula"))
        for band, rate in enumerate((first, later, flat, flat), 1):
            rows.append(insert("classification_overtime_rate", EDITION, label, band,
                               int(Decimal(rate)*100), rate_key))
    return "\n".join(rows + ["COMMIT;"]) + "\n"


def main():
    (HERE / "hospitality_seed.sql").write_text(build_seed(), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
