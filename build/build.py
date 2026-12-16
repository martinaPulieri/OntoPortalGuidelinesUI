#!/usr/bin/env python3
"""Build docs/index.html (the OntoPortal Metadata Cheat Sheet) from the guideline PDF.

    python build/build.py [guidelines/OntoPortal_Metadata_guidelines.pdf]

Needs poppler-utils (pdftotext, pdfimages) and Pillow.
Writes: docs/index.html, build/snapshot.json (data of this build) and CHANGES.md
(what differs from the previous snapshot, plus warnings).
Exits with code 1 when the PDF no longer has the structure this script expects.
"""
import base64, datetime, hashlib, html, io, json, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PDF = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "guidelines" / "OntoPortal_Metadata_guidelines.pdf"
USAGE = {"Mandatory", "Recommended", "Optional"}
EXTRACTION = {
    "Not extracted": "not extracted at all",
    "Extracted": "extracted from the source file with previous submission as fallback",
    "Extracted once": "extracted from the source file only for first submission and with previous submission as fallback",
}
ERRORS, WARNINGS = [], []


def err(msg):
    ERRORS.append(msg)


def warn(msg):
    WARNINGS.append(msg)


# ---------------------------------------------------------------- PDF text
def pdf_text(pdf):
    return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True, text=True).stdout


def clean(raw):
    t = raw.replace("​", "").replace("\f", "\n")
    t = t.replace("●", "- ")
    return t


def cover_meta(t):
    g = lambda pat: (re.search(pat, t) or [None, "unknown"])[1].strip()
    return {"version": g(r"Version:\s*(\S+)"), "created": g(r"Created on\s+(.+)"), "status": g(r"Document status:\s*(.+)")}


def split_attributes(t):
    start = t.find("Metadata guidelines\n1.")
    if start < 0:
        err("Could not find the start of the guideline body ('Metadata guidelines' followed by section 1).")
        return [], []
    t = t[start:]
    t = re.sub(r"\n\s*OntoPortal Metadata Guidelines v[\d.]+\n", "\n", t)  # page header
    t = re.sub(r"\n[ \t]*\d{1,2}[ \t]*\n", "\n", t)  # page numbers
    sections = [(int(m[1]), m[2].strip()) for m in re.finditer(r"^\s*(\d{1,2})\.\s+([A-Z][A-Za-z ]+?)\s*$", t, re.M)]
    heads = list(re.finditer(r"^\s*(\d{1,2})\.(\d{1,2})\.\s+(.*?)\n(?:(?!Usage).*\n){0,3}?Usage:[ \t]*(\w*)", t, re.M))
    attrs = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(t)
        attrs.append({"n": f"{m[1]}.{m[2]}", "sec": int(m[1]), "name": " ".join(m[3].split()), "usage": m[4], "body": t[m.end():end]})
    return attrs, sections


HEADS = (r"(?:Definition|Recommendations?|Tips|Examples?|Property|Propriety|Associated FAIR Principles|"
         r"Alternative propert(?:y|ies)|Associated propert(?:y|ies)|Automatic extraction)")
KEY = {"associated fair": "fair", "alternative": "alternative", "associated": "alternative", "automatic": "automatic",
       "propriety": "property"}


def fields(body):
    body = re.split(r"\n\s*\d{1,2}\.\s*\d{1,2}\.\s+\S|\n\s*\d{1,2}\.\s+[A-Z][A-Za-z ]+\n", body)[0]
    ms = list(re.finditer(r"^(" + HEADS + r")[ \t]*:?[ \t]*(?:\n|(?=\S))", body, re.M))
    out = {}
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(body)
        k = m[1].lower()
        k = "fair" if k.startswith("associated fair") else k.split()[0].rstrip("s") if k.startswith("example") or k.startswith("recommendation") else k.split()[0]
        k = KEY.get(k, k)
        out.setdefault(k, body[m.end():end])
    return out


# ---------------------------------------------------------------- text helpers
def plain(raw):
    """Join wrapped lines; a '- ' line starts a new bullet shown as '• '."""
    out = []
    for l in raw.split("\n"):
        l = l.strip()
        if not l or l == "-":
            continue
        bl = re.match(r"-\s+", l)
        if bl or not out:
            out.append(("• " if bl else "") + l[bl.end() if bl else 0:])
        else:
            out[-1] += " " + l
    return out


def link(x):
    return "".join(
        f'<a href="{html.escape(t)}" target="_blank" rel="noopener">{html.escape(t, quote=False)}</a>' if i % 2 else html.escape(t, quote=False)
        for i, t in enumerate(re.split(r"(https?://[^\s<]*[^\s<;,.)])", x)))


def items(raw):
    """Examples -> [[text, [sub-items]]]; rejoin URLs that the PDF wraps across lines."""
    out = []
    for l in raw.split("\n"):
        l = l.strip()
        if not l or l == "-":
            continue
        sub, top = re.match(r"○\s*(.*)", l), re.match(r"-\s+(.*)", l)
        if sub and out:
            out[-1][1].append(sub[1]); continue
        if top:
            out.append([top[1], []]); continue
        if not out:
            out.append([l, []]); continue
        subs = out[-1][1]
        cur = subs[-1] if subs else out[-1][0]
        last = cur.split()[-1] if cur.split() else ""
        if cur.endswith(":"):
            cur += " " + l
        elif re.match(r"(https?://|ttps://)", last) and " " not in l:
            cur += l
        else:
            cur += " " + l
        if subs: subs[-1] = cur
        else: out[-1][0] = cur
    return out


def label_split(t):
    m = None if re.match(r"https?:", t) else re.match(r"(.+?):\s+(.*)$", t)
    if m and not re.match(r"\S+://", m[1]):
        return m[1].strip(), m[2]
    if t.endswith(":"):
        return t[:-1].strip(), ""
    return None, t


def item_html(it):
    t, subs = it
    lab, val = label_split(t)
    if subs and lab is None:
        lab, val = t, ""
    h = (f"<b>{html.escape(lab)}:</b> " if lab else "") + link(val)
    if subs:
        li = lambda x: f"<li>{link(x)}</li>"
        if len(subs) > 3:
            h += "<ul>" + "".join(map(li, subs[:3])) + f"</ul><details><summary>Show all {len(subs)}</summary><ul>" + "".join(map(li, subs[3:])) + "</ul></details>"
        else:
            h += "<ul>" + "".join(map(li, subs)) + "</ul>"
    return h


def examples_html(raw):
    its = items(raw)
    f = lambda x: f'<div class="v">{item_html(x)}</div>'
    if len(its) > 3:
        return "".join(map(f, its[:3])) + f"<details><summary>Show all {len(its)}</summary>" + "".join(map(f, its[3:])) + "</details>"
    return "".join(map(f, its))


def manual_examples_html(blocks):
    out = ""
    for b in blocks:
        keep, its = b.get("keep"), b["items"]
        body = "<br>".join(its) if not keep or len(its) <= keep else "<br>".join(its[:keep]) + f"<details><summary>Show all {len(its)}</summary>" + "<br>".join(its[keep:]) + "</details>"
        out += f'<div class="v"><b>{html.escape(b["title"])}:</b><br>{body}</div>'
    return out


# ---------------------------------------------------------------- screenshots
def screenshots(pdf):
    """Images of the PDF except the cover, as (sha256 of pixels, png bytes), in document order."""
    from PIL import Image
    imgs = []
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdfimages", "-png", "-f", "2", str(pdf), f"{d}/i"], check=True)
        for p in sorted(Path(d).glob("i-*.png")):
            im = Image.open(p).convert("RGB")
            if im.width < 300:  # soft masks and icons
                continue
            imgs.append((hashlib.sha256(im.tobytes()).hexdigest(), p.read_bytes()))
    return imgs


def figure_html(png, cap):
    data = base64.b64encode(png).decode()
    return (f'<figure><button class="zoom" aria-label="Enlarge {cap}"><img alt="{cap}" src="data:image/png;base64,{data}"></button></figure>')


# ---------------------------------------------------------------- build rows
def build():
    text = clean(pdf_text(PDF))
    meta = cover_meta(text)
    attrs, sections = split_attributes(text)
    manual = json.loads((ROOT / "build" / "manual.json").read_text())
    if not attrs:
        return [], [], meta

    secs = {}
    for n, name in sections:
        secs.setdefault(n, name)
    nums = sorted({a["sec"] for a in attrs})
    if nums != list(range(1, len(nums) + 1)) or set(nums) - set(secs):
        err(f"Section numbering or names look wrong: attribute sections {nums}, section titles {sorted(secs)}")
    seen = set()
    per = {}
    for a in attrs:
        per.setdefault(a["sec"], []).append(int(a["n"].split(".")[1]))
        if a["n"] in seen: err(f"Attribute number {a['n']} appears twice.")
        seen.add(a["n"])
    for s_, ks in per.items():
        if ks != list(range(1, len(ks) + 1)):
            err(f"Attribute numbers in section {s_} are not 1..{len(ks)} in order: {ks}")

    shots = screenshots(PDF)
    shot_attrs = [a["n"] for a in attrs if re.search(r"^Examples?:", a["body"], re.M) and not fields(a["body"]).get("example", "").strip()]
    expected = [n for n in manual if not n.startswith("_")]
    if shot_attrs != expected:
        warn(f"Attributes with screenshot examples are now {shot_attrs}, but build/manual.json has {expected}. Update build/manual.json.")
    need = sum(manual[n]["figures"] for n in expected)
    if len(shots) != need:
        warn(f"The PDF has {len(shots)} screenshots, build/manual.json expects {need}. Check which attributes they belong to.")
    saved = manual.get("_sha256", {})

    rows, k = [], 0
    for a in attrs:
        n, f = a["n"], fields(a["body"])
        if a["usage"] not in USAGE:
            err(f"{n} {a['name']}: Usage is '{a['usage']}', expected one of {sorted(USAGE)}.")
        desc = " ".join(plain(f.get("definition", "")))
        if not desc: err(f"{n} {a['name']}: no Definition found.")
        rec = plain(f.get("recommendation", ""))
        if n == "1.7" and rec: rec[-1:] = re.split(r" (?=When submitting)", rec[-1])
        tip = plain(f.get("tips", ""))
        alt = " ".join(plain(f.get("alternative", "")))
        au = re.split(r" (?:Tips|\d)", " ".join(plain(f.get("automatic", ""))))[0]
        if au and au not in EXTRACTION: warn(f"{n} {a['name']}: unknown Automatic extraction value '{au}'.")
        fair = ", ".join(x.strip().upper() for x in " ".join(plain(f.get("fair", ""))).split(",") if x.strip()) or "–"
        prop = " ".join(plain(f.get("property", ""))).rstrip(".")
        if not prop and n not in manual.get("_no_property", []): warn(f"{n} {a['name']}: the PDF lists no Property.")
        ex = examples_html(f.get("example", "")) if f.get("example", "").strip() else ""
        details = ""
        for label, L in (("Recommendations", rec), ("Tips", tip)):
            if L: details += f"<h3>{label}</h3>" + "".join(f"<p>{link(x)}</p>" for x in L)
        details += "<h3>Alternative properties</h3><p>" + (f"<code>{html.escape(alt)}</code>" if alt else "None listed in the guidelines.") + "</p>"
        details += "<h3>Automatic extraction</h3><p>" + (f"<b>{au}</b>: {EXTRACTION[au]}." if au in EXTRACTION else "Not stated in the guidelines.") + "</p>"
        if n in manual and not n.startswith("_"):
            m = manual[n]
            ex = manual_examples_html(m["examples"])
            figs = shots[k:k + m["figures"]]; k += m["figures"]
            for i, (h, _) in enumerate(figs):
                if n in saved and i < len(saved[n]) and saved[n][i] != h:
                    warn(f"{n} {a['name']}: screenshot {i + 1} changed. Recheck the transcription in build/manual.json.")
            if figs:
                details += "<h3>How it looks in the form</h3>" + "".join(figure_html(p, f"{a['name']} example {i + 1}") for i, (_, p) in enumerate(figs))
            manual.setdefault("_sha256", {})[n] = [h for h, _ in figs]
        # checks on the source text
        for u in re.findall(r"(?<![h\w])ttps?://\S+", f.get("example", "")): warn(f"{n} {a['name']}: broken link '{u}' (missing 'h').")
        for _t, _subs in items(f.get("example", "")):
            dup = sorted({x for x in _subs if _subs.count(x) > 1})
            if dup: warn(f"{n} {a['name']}: repeated example values {dup}.")
        if re.search(r"\w :\s", f.get("example", "")): warn(f"{n} {a['name']}: space before ':' in an example.")
        rows.append([n, a["name"], html.escape(desc, quote=False).replace(" • ", "<br>• "), a["usage"][:1], fair, f"`{prop}`" if prop else "–",
                     ex or "–", a["sec"], details, int(bool(rec or tip)), " ".join(rec + tip + [alt])])
    (ROOT / "build" / "manual.json").write_text(json.dumps(manual, indent=1, ensure_ascii=False) + "\n")
    return rows, [f"{n}. {secs[n]}" for n in sorted(secs) if n in nums], meta


# ---------------------------------------------------------------- change report
strip = lambda x: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(str(x)))).strip()


def snapshot(rows):
    return {r[1]: {"n": r[0], "usage": r[3], "desc": strip(r[2]), "fair": r[4], "prop": r[5], "example": strip(r[6]), "guidance": strip(r[8].split("<h3>How it looks")[0])} for r in rows}


def report(new, old):
    if not old:
        return ["First build: no previous snapshot to compare with."]
    L = []
    added, removed = sorted(set(new) - set(old)), sorted(set(old) - set(new))
    # a removed + an added attribute with the same number is a rename
    ren = [(o, a) for o in removed for a in added if old[o]["n"] == new[a]["n"] and old[o]["prop"] == new[a]["prop"]]
    for o, a in ren: L.append(f"- **Renamed** {old[o]['n']}: {o} → {a}"); removed.remove(o); added.remove(a)
    L += [f"- **Added** {new[a]['n']} {a} ({new[a]['usage']})" for a in added]
    L += [f"- **Removed** {old[o]['n']} {o}" for o in removed]
    names = {"usage": "Usage", "prop": "Property", "fair": "FAIR", "desc": "Description", "example": "Examples", "guidance": "Recommendations/tips/details"}
    for k, label in names.items():
        for nm in sorted(set(new) & set(old), key=lambda x: tuple(int(i) for i in new[x]["n"].split("."))):
            if new[nm][k] != old[nm][k]:
                if k in ("usage", "prop", "fair"):
                    L.append(f"- **{label} changed** for {new[nm]['n']} {nm}: {old[nm][k]} → {new[nm][k]}")
                else:
                    L.append(f"- {label} text changed for {new[nm]['n']} {nm}")
    for nm in set(new) & set(old):
        if new[nm]["n"] != old[nm]["n"]: L.append(f"- **Renumbered** {nm}: {old[nm]['n']} → {new[nm]['n']}")
    return L or ["No differences from the previous build."]


def main():
    rows, secs, meta = build()
    snap_path = ROOT / "build" / "snapshot.json"
    old = json.loads(snap_path.read_text()) if snap_path.exists() else None
    new = snapshot(rows) if rows else {}
    by = {u: sum(1 for r in rows if r[3] == u) for u in "MRO"}
    lines = [f"# Guideline build: {PDF.name}", "",
             f"Version {meta['version']}, created {meta['created']}, status: {meta['status']}.",
             f"{len(rows)} attributes: {by['M']} Mandatory, {by['R']} Recommended, {by['O']} Optional.", "", "## Changes since the previous build", ""]
    lines += report(new, old)
    if WARNINGS:
        lines += ["", "## Points to check in the guidelines", ""] + [f"- {w}" for w in WARNINGS]
    if ERRORS:
        lines += ["", "## Errors (the page was not rebuilt)", ""] + [f"- {e}" for e in ERRORS]
    (ROOT / "CHANGES.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    if ERRORS or not rows:
        sys.exit(1)
    tpl = (ROOT / "build" / "template.html").read_text()
    built = datetime.date.today().isoformat()
    import base64
    ff = ""
    for f, fam, w in [("ibm-plex-sans-latin-400-normal.woff2", "IBM Plex Sans", 400),
                      ("ibm-plex-sans-latin-600-normal.woff2", "IBM Plex Sans", 600),
                      ("ibm-plex-mono-latin-400-normal.woff2", "IBM Plex Mono", 400)]:
        b = base64.b64encode((ROOT / "build" / "fonts" / f).read_bytes()).decode()
        ff += ("@font-face{font-family:'%s';font-weight:%d;font-display:swap;"
               "src:url(data:font/woff2;base64,%s) format('woff2')}\n" % (fam, w, b))
    page = (tpl.replace("__FONTS__", ff).replace("__DATA__", json.dumps(rows).replace("</", "<\\/")).replace("__SECTIONS__", json.dumps(secs))
            .replace("__PDF__", html.escape(PDF.name)).replace("__VERSION__", html.escape(meta["version"]))
            .replace("__CREATED__", html.escape(meta["created"])).replace("__BUILT__", built))
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "index.html").write_text(page)
    snap_path.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
