"""Write the ICCAD programme files from dblp (only this atlas has this tool).

ICCAD has hundreds of papers a year, so the papers are not copied by hand: they come from dblp
(https://dblp.org/db/conf/iccad/), which lists every paper of the proceedings with its authors,
and gives every author a *dblp person id* ("pid"). Two people with the same name have different
pids (dblp prints them "Gang Li 0015", "Gang Li 0001"), so the pid tells people apart better than
the name.

Input: a text file with one line per dblp record, fields separated by a TAB:
    year, dblp key, dblp type, title, authors, pages, doi [, crossref]
where authors are "Name#pid" joined by ";". It is made from the dblp XML dump
(https://dblp.org/xml/, records with crossref conf/iccad/<year>), the same form as the dblp search API gives.

Run:  python3 tools/import_dblp.py dblp-iccad.tsv 1983 1984 ... 2026
It writes data/programs/iccad<year>.txt for the years named, and the dblp ids of all people
at the end of data/people.yaml (after the line "# dblp ids, written by tools/import_dblp.py").

How a person is written in a programme file: "Gang Li {Gang Li Dblpgcxccffyfb}".
The page shows the name as dblp prints it, without the number ("Gang Li").
The part in braces is the person's id: the name plus the dblp pid written in letters
(digits 0-9 -> a-j, "/" -> x, "-" -> y). So every dblp person is exactly one circle:
two people with one name are never joined, and one person is never split.
Panels ("... (panel session)", "Panel: ...") are written as @panel and keynotes ("Keynote address: ...")
as @keynote: shown, but not counted as papers.
Records with no authors (front matter, the proceedings themselves) are left out.
"""
import collections
import html
import pathlib
import re
import sys
import unicodedata

from atlas_lib import DATA, PROGRAMS, name_key, title_key

MARK = "# dblp ids, written by tools/import_dblp.py (do not edit by hand below this line)"
KEYNOTE = re.compile(r"^keynote\b", re.I)                       # "Keynote address: ..."
PANEL = re.compile(r"\(panel[^)]*\)?\s*\.?$|^panel\b", re.I)   # "(panel session)", "(Panel Abstract)", "Panel: ..."
SUFFIX = re.compile(r"\s+\d{4}$")          # dblp homonym number: "Gang Li 0015"


def code(pid):
    out = []
    for c in pid.lower():
        if c.isdigit():
            out.append("abcdefghij"[int(c)])
        elif c.isalpha():
            out.append(c)
        elif c == "/":
            out.append("x")
        else:
            out.append("y")
    return "Dblp" + "".join(out)


def fold(s):
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def given_words(name):
    words = re.findall(r"[^\s.]+", fold(SUFFIX.sub("", name)).replace("-", " "))
    return words[:-1]


def compatible(printed, spelling):
    """First given names do not contradict: "H. Tian" fits "Huinan Tian", "Hongzheng Tian" does not
    (middle initials are often misprinted, so they are not compared)."""
    a, b = (given_words(printed) or [""])[0], (given_words(spelling) or [""])[0]
    return not a or not b or (a[0] == b[0] and (len(a) == 1 or len(b) == 1 or a == b))


def name_keys(name):
    """Keys to find a printed name among the dblp people: the full name, then surname + all initials,
    then surname + first initial ("L.T. Pillage" -> pillage|lt, pillage|l)."""
    name = SUFFIX.sub("", name).strip()
    words = re.findall(r"[^\s.]+", fold(name).replace("-", " - "))
    words = [w for w in words if w != "-"]
    if len(words) < 2:
        return [fold(name)]
    sur, given = words[-1], words[:-1]
    ini = "".join(w[0] for w in given)
    return [" ".join(words), f"{sur}|{ini}", f"{sur}|{ini[0]}"]


def clean_title(t):
    t = html.unescape(t).strip().replace("|", "/")
    t = re.sub(r"\s+", " ", t)
    if t.endswith(".") and not t.endswith(".."):
        t = t[:-1]
    if t[:1] in "@#":
        t = "​" + t     # a title may not start like a command or a comment
    return t


def main():
    src = pathlib.Path(sys.argv[1])
    years = {int(y) for y in sys.argv[2:]}
    rows = collections.defaultdict(list)
    skipped = collections.Counter()
    skipped_other = collections.Counter()
    pid_of = {}                                   # person id in the atlas -> dblp pid
    lines = src.read_text(encoding="utf-8").splitlines()
    # one id per dblp person, even when papers print the name in two ways:
    # the id is made from the spelling used most often
    spellings = collections.defaultdict(collections.Counter)
    years_of = collections.defaultdict(set)
    for line in lines:
        for a in html.unescape(line.split("\t")[4]).split(";"):
            if a:
                name, _, pid = a.rpartition("#")
                spellings[pid][SUFFIX.sub("", name).strip()] += 1
                years_of[pid].add(int(line.split("\t")[0]))
    main_name = {pid: sorted(c.items(), key=lambda x: (-x[1], x[0]))[0][0] for pid, c in spellings.items()}
    for line in lines:
        f = line.split("\t")
        if len(f) not in (7, 8):
            raise SystemExit(f"bad line: {line[:80]}")
        year, key, typ, title, authors, pages, doi = f[:7]
        crossref = f[7] if len(f) == 8 else ""
        year = int(year)
        if year not in years or typ == "Editorship":
            continue
        if crossref and not re.fullmatch(r"conf/iccad/\d{4}", crossref):
            skipped_other[crossref] += 1     # a co-located workshop, not the ICCAD proceedings
            continue
        people = []
        for a in html.unescape(authors).split(";"):
            if not a:
                continue
            name, _, pid = a.rpartition("#")
            shown = SUFFIX.sub("", name).strip()
            full = f"{main_name[pid]} {code(pid)}"
            people.append(f"{shown} {{{full}}}")
            pid_of[name_key(full)] = pid
        if not people:
            skipped[year] += 1
            continue
        m = re.match(r"\d+", pages or "")
        rows[year].append((int(m.group()) if m else 10 ** 6, key, clean_title(title), people, doi))
    # items that dblp does not list (data/additions.tsv): joined to a dblp person only when exactly one fits
    # (full name first, then surname + initials, then surname + first initial)
    index = collections.defaultdict(set)
    for pid, c in spellings.items():
        for nm in c:
            for k in name_keys(nm):
                index[k].add(pid)
    added = collections.defaultdict(list)
    add_path = DATA / "additions.tsv"
    for line in (add_path.read_text(encoding="utf-8").splitlines() if add_path.exists() else []):
        if not line.strip() or line.startswith("#"):
            continue
        year, kind, title, names, pages, doi, note = line.split("\t")
        year = int(year)
        if year not in years:
            continue
        people = []
        for nm in names.split(";"):
            # only people with an ICCAD paper within 6 years of this one, so that "S. Kong" of 2004
            # is not taken for a namesake of 2020
            # and only people whose given names do not contradict the printed ones
            near = lambda pids: {q for q in pids if any(abs(y - year) <= 6 for y in years_of[q])
                                 and any(compatible(nm, sp) for sp in spellings[q])}
            hits = next((near(index[k]) for k in name_keys(nm) if near(index.get(k, ()))), set())
            if len(hits) == 1:
                pid = next(iter(hits))
                full = f"{main_name[pid]} {code(pid)}"
                people.append(f"{nm} {{{full}}}")
                pid_of[name_key(full)] = pid
            else:
                people.append(nm)
        m = re.match(r"\d+", pages)
        kind = "" if kind == "paper" else f"@{kind} "
        rows[year].append((int(m.group()) if m else 0, "", kind + clean_title(title), people, doi))
        added[year].append(f"# added (not in dblp): {title} ({note})")
    for year in sorted(rows):
        lines = [f"# ICCAD {year}",
                 "# source: https://dblp.org/db/conf/iccad/ (dblp XML dump https://dblp.org/xml/, release of 2026-12-03, read 2026-12-07)",
                 "# All papers of the proceedings as dblp lists them, in the order of their first pages.",
                 "# GAP: no sessions or session chairs (dblp lists the papers only); panels and keynotes are marked @panel / @keynote.",
                 f"# Left out: {skipped[year]} records with no authors."] + added[year]
        seen, body = set(), []
        for art, key, title, people, doi in sorted(rows[year]):
            tk = title_key(title)
            if tk in seen:     # dblp lists a few papers twice (two records, one paper)
                lines.append(f"# dblp lists this paper twice, kept once: {title}")
                continue
            seen.add(tk)
            kind = "" if title.startswith("@") else "@panel " if PANEL.search(title) else "@keynote " if KEYNOTE.search(title) else ""
            body.append(f"{kind}{title} | {'; '.join(people)}")
        lines += body
        (PROGRAMS / f"iccad{year}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"iccad{year}.txt: {len(body)} items")
    # dblp ids of every person in every programme file (old years too)
    path = DATA / "people.yaml"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    head = text.split(MARK)[0].rstrip() + "\n\n"
    old = {}
    for m in re.finditer(r"- \{id: (name:[a-z0-9-]+), dblp: \"([^\"]+)\"\}", text.split(MARK)[1] if MARK in text else ""):
        old[m.group(1)] = m.group(2)
    old.update(pid_of)
    used = set()
    for p in PROGRAMS.glob("iccad*.txt"):
        for m in re.finditer(r"\{([^}]+)\}", p.read_text(encoding="utf-8")):
            used.add(name_key(m.group(1)))
    body = [f"  - {{id: {k}, dblp: \"{old[k]}\"}}" for k in sorted(used) if k in old]
    if "info:" not in head:
        head += "info:\n"
    path.write_text(head + MARK + "\n" + "\n".join(body) + "\n", encoding="utf-8")
    print(f"people.yaml: {len(body)} dblp ids")
    for c, n in sorted(skipped_other.items()):
        print(f"left out (not the ICCAD proceedings): {c}: {n}")


if __name__ == "__main__":
    main()
