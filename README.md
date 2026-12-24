# Open Modern Awards

Open-source tools for reading Australian modern awards and testing pay rules, with every result traced to its clause.

> **Experimental. Not pay advice.** No person with payroll or legal training has signed off the labels or the pay results. Do not use this to decide what anyone is owed. For that, contact the [Fair Work Ombudsman](https://www.fairwork.gov.au/).

## What it covers

| Part | Coverage |
|---|---|
| Passage labels | Ten of the modern awards, 17,456 passages, plus one earlier Clerks edition |
| Pay tests | Overtime only, for adult full-time employees, under four awards: Clerks, Fast Food, Hospitality and General Retail |
| Rates | The July 2026 rates for all four awards, and the July 2025 rates for Clerks |

The pay tests leave out casual, part-time and junior employees, shiftwork, public holidays, penalty rates for ordinary hours, and allowances other than a confirmed all-purpose allowance under Hospitality. When a fact is missing or out of scope, the engine gives a reason and no amount.

The name describes the aim. The project does not cover every award.

## How it works

There are two separate paths. Reading an award does not create pay rules. Those were prepared separately for each of the four awards, and tests compare the stored rates with the award pages.

```mermaid
flowchart TB
    subgraph reading["Reading awards"]
        direction LR
        site["Fair Work Ombudsman's<br/>award pages"] -->|download_pinned.py<br/>download_awards.py| pages["Your copies<br/>awards/"]
        pages -->|direct_ingest.py| passages["Labelled passages"]
        passages --> book["Readable rulebook<br/>rulebook.md"]
        passages --> ruleset["Labelled ruleset<br/>ruleset.json"]
        passages --> database["Search database<br/>awards.sqlite"]
    end
    subgraph pay["Testing pay"]
        direction LR
        rules["Overtime rules and rates<br/>SQL files in pilots/"] --> engine["Pay calculation<br/>run.py and calculate.sql"]
        facts["Facts about<br/>one shift"] --> engine
        engine --> result["Amount and<br/>clause links"]
        engine --> reason["Reason, if no<br/>amount is given"]
    end
    reading -.->|tests compare the stored rates| pay
```

## Try a pay test

You need Python 3.10 or later and nothing else. This works straight after download.

```powershell
py pilots/shared_overtime/run.py
```

On Linux or macOS, use `python3` in place of `py`. The command prices one worked example per award. Each line gives the minutes, the rate, the amount in cents, and a link to each clause used. [How the pay tests work](pilots/shared_overtime/README.md) · [What each table means](docs/tables.md)

## Get the award text

This repository holds no award text. The [notice](NOTICE.md) explains why. Fetch your own copies from the Fair Work Ombudsman's sites.

| Command | What it does |
|---|---|
| `py download_pinned.py` | Fetches the exact editions that the labels and pay tests use. It saves a page only if every passage matches its published hash. |
| `py download_awards.py` | Fetches every current award. These may be newer than the pinned editions. |
| `py award_labels.py` | Checks the copies you have against the published hashes. |

**If a download stops with "The site may be offline":** the Ombudsman's sites close at times, and the scripts cannot fetch pages until they reopen. Open the [award list](https://awards.fairwork.gov.au/sitemap.xml) in a browser. If you see an offline notice, try again later. Pages you already have are kept. The pay tests above work without any downloads.

## Label the passages

```powershell
py direct_ingest.py
```

This reads each page in `awards/` and writes three things to `rulesets/direct/`:

- `rulebook.md`, the readable award, one per page
- `ruleset.json`, the same passages with their labels, one per page
- `awards.sqlite`, every passage from every award in one searchable database.

It uses no AI model and no network, and takes a few seconds for ten awards. Labels come from the page's paragraph styles, printed numbers and order. Passages that the rules cannot settle carry a reason in `review`.

To search all your awards at once, change the words at the top of `search_awards.py` and run it. You can also open `awards.sqlite` in any SQLite program. This query lists every overtime rule:

```sql
SELECT a.title, p.clause, p.text
FROM passage p JOIN award a USING (document)
WHERE p.kind = 'rule' AND p.text LIKE '%overtime%'
ORDER BY a.document, p.position;
```

The database is for finding and reading passages. It does not calculate pay, and the pay tests do not use it. If you have two editions of one award, results come from both. All three outputs hold award text, so keep them on your own computer.

The published results are in [labels/](labels/). Each passage has an ID, a type, a clause, any review reason, and a SHA-256 hash of its words. You can check your copy against the hashes, and the files contain no award text.

The labels were compared with separate runs of two AI models, Tencent HY4 Flash and Meta Muse Ember 1.1. Their labels for the same ten awards are in [labels/ai/](labels/ai/), also without award text. `py compare_labels.py` reproduces this table from the published files.

| Measure | Five awards used to tune the rules | Five held back until the end |
|---|---:|---:|
| Type, against HY4 Flash | 96.3% | 91.1% |
| Type, against Muse Ember | 97.5% | 96.7% |
| Type, one AI model against the other | 96.7% | 93.8% |
| Type, where both models agree | 98.5% | 96.8% |
| Numbered clause, where both models agree | 98.6% | 97.4% |
| Any clause label, where both models agree | 94.7% | 95.0% |

These figures measure agreement and not accuracy. An empty `review` field does not mean that a label is correct. The page styles of all ten awards were surveyed before the rules were written, so the held-back awards are not a fully independent test.

`ingest.py` is the optional AI route, for pages without usable paragraph styles. It needs [OpenCode](https://opencode.ai/) and a paid model account, and it sends award text to that provider. Its results are not added to `awards.sqlite`.

## Run the tests

```powershell
py -m unittest
py -m unittest discover -s pilots/clerks_overtime
py -m unittest discover -s pilots/fast_food_overtime
py -m unittest discover -s pilots/hospitality_overtime
py -m unittest discover -s pilots/shared_overtime
py -m unittest discover -s pilots/shared_overtime/v2
py pilots/shared_overtime/validation/retail-v1/check.py
```

GitHub runs these after every change, on Windows and Linux.

Four tests compare the stored rates with the award pages. They are skipped until you run `download_pinned.py`.

## How the pay results were checked

Twelve Retail cases have answers written from the award before the checker was run. A separate AI reviewer, shown the cases and the award but not the answers, reached the same amount wherever the engine gave one. It also found a gap in one case, which version 2 fixes. [Cases, answers and review](pilots/shared_overtime/validation/retail-v1/README.md)

Review by a payroll or workplace-law specialist is the most useful contribution anyone could make. The [contributor guide](CONTRIBUTING.md) explains how to report a wrong result.

## Cite this project

> Wagner, L. (2026). *Open Modern Awards* (Version 1.0.0) [Computer software]. https://github.com/ldw77/Open-Modern-Awards

```bibtex
@software{wagner_open_modern_awards_2026,
  author  = {Wagner, Liam},
  title   = {{Open Modern Awards}},
  year    = {2026},
  version = {1.0.0},
  url     = {https://github.com/ldw77/Open-Modern-Awards}
}
```

Author ORCID: [0000-0003-1297-5801](https://orcid.org/0000-0003-1297-5801). The same details are in [CITATION.cff](CITATION.cff). If you use the award text itself, cite the award separately.

## Licence

Code is under the [Apache License 2.0](LICENSE). The project's own documents, labels and test cases are under [CC BY 4.0](LICENSE-CC-BY-4.0.txt). Neither covers award text. See the [notice](NOTICE.md).
