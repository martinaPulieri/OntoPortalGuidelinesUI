# OntoPortal Guidelines UI

A web page that lets users filter the OntoPortal Federation Metadata Guidelines by Usage
(Mandatory, Recommended, Optional). The page is generated from the guideline PDF, so it
never has to be edited by hand.

## How to update the page

1. Replace `guidelines/OntoPortal_Metadata_guidelines.pdf` with the new version (keep the file name) and commit to `main`.
2. A GitHub Action rebuilds `docs/index.html` and opens a pull request named *Update page from the guideline PDF*.
3. Open the pull request. Its description lists what changed (added or removed attributes, Usage, Property, FAIR, definitions, examples) and **points to check in the guidelines** such as broken links.
4. Merge it. A second Action publishes the page with GitHub Pages.

If the build fails, the Action log and `CHANGES.md` say why. It fails only when the PDF no longer has the structure the script expects, for example a missing "Usage:" line or attribute numbers out of order.

## One-time setup

- **Settings → Pages → Build and deployment → Source: GitHub Actions.**
- **Settings → Actions → General → Workflow permissions:** allow *Read and write permissions* and tick *Allow GitHub Actions to create and approve pull requests*.
- Pages sites are public, even if the repository is private, unless your GitHub plan offers private Pages. The guidelines are marked "Under review", so decide this before publishing.

## What the PDF must keep

For every attribute, in this order inside a numbered heading such as `1.1. Acronym`:

```
Usage: Mandatory | Recommended | Optional
Definition: ...
Recommendations: ...      (optional)
Tips: ...                 (optional)
Associated FAIR Principles: F1, F2
Examples: ...             (optional; list items start with a bullet, sub-items with ○)
Property: prefix:name
Alternative properties: ...
Automatic extraction: Extracted | Extracted once | Not extracted
```

Section headings are numbered lines such as `1. General`. The cover page must contain `Version:` and `Created on`.

## Things done by hand

| What | Where |
| --- | --- |
| Column tooltips, layout, colours, footer | `build/template.html` |
| Groups and Categories: their examples are screenshots, so the ticked values are typed in | `build/manual.json` |

If a screenshot in the PDF changes, the pull request says so. Update the matching entry in `build/manual.json`, commit, and the page is rebuilt.

## Running it on your computer

```
sudo apt-get install poppler-utils      # or: brew install poppler
pip install pillow
python build/build.py
```

Open `docs/index.html` in a browser. `CHANGES.md` is the report.

## Files

- `guidelines/` the source PDF
- `build/build.py` the generator, `build/template.html` the page, `build/snapshot.json` the data of the last build (used to list changes)
- `docs/index.html` the generated page, published by GitHub Pages
- `.github/workflows/` the two Actions

Guidelines licence: CC BY 4.0.

