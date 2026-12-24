# Contributing

Thank you for helping. The most useful contribution is a check of the labels or pay results by someone who knows payroll or workplace law.

## Before you post

Everything here is public. Please do not post:

- **personal details**, such as payslips, names, employers or real rosters. Use an invented example with the same hours and dates.
- **award text**. It belongs to the Commonwealth and is not covered by this project's licences. Give the award code, clause number and passage ID instead.

This project cannot tell you what you are owed. For help with your own pay, contact the [Fair Work Ombudsman](https://www.fairwork.gov.au/).

## Report a wrong pay result

Open an issue with:

1. the award code and the work date
2. the facts you entered, using an invented example
3. the result you got, and the result you expected
4. the clause that supports your answer.

## Report a wrong label

Open an issue with the award code, the passage ID (such as `P000123`), the current type or clause, and what it should be. Passage IDs are in the files in [labels/](labels/).

## Change the code

1. Keep to Python's standard library. The project has no other dependencies.
2. Add a test that uses invented text, not text from an award.
3. Run the tests listed in the [README](README.md#run-the-tests). GitHub runs them again on your pull request.
4. If you change a rate or a pay rule, name the clause and edition it comes from.

Do not commit anything from `awards/` or `rulesets/`. Git ignores both folders because they hold award text.

Contributions are accepted under the project's licences: [Apache 2.0](LICENSE) for code, and [CC BY 4.0](LICENSE-CC-BY-4.0.txt) for documents, labels and test cases.
