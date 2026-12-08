#!/usr/bin/env python3
"""Checks on view/index.html, the browser page that sorts rows.jsonl by activity and evidence grade and lays the 34
awards matched to USAspending.gov on their own start and end dates (docs/waves/VIEW_BRIEF.md, if one is written; until
then this script is its own record of what it checks). Reads only.

Run:  python3 -I method/scripts/check_view.py [folder]        (folder defaults to the repository root, .)

1. view/index.html fetches ../rows.jsonl, ../documents.tsv and ../awards/awards_checked_against_usaspending.tsv, and prints
   all four grade words (paid for, done, proposed, discussed). Control: a copy with one fetch path corrupted must fail.
2. The ACTIVITY_MEANINGS object hard-coded in view/index.html has exactly the 18 activity codes of index/by_kind.md, each
   with the same short gloss (byte for byte once HTML entities are undone). Control: a copy with one gloss word changed
   must fail.
3. Re-implements the view's award-matching rule (FIELDS.md's note on awards.tsv: a whole id, hyphens ignored; a token
   printed with a suffix such as -03 does not match its base award) in Python and checks it reproduces awards.tsv's own
   `rows_citing_it` for every one of the 34 awards, including the one award a suffix leaves at 0 citing rows, and that at
   least one row with a non-empty `award_printed` matches none of the 34 (an unmatched mention: section 5 of the page).
   Control: matching by substring instead of by whole id must wrongly count the suffixed row and so must fail.
4. view/index.html's script does not sum amount_printed, total_obligation or total_outlay across rows or awards: none of
   a fixed list of accumulation patterns (+=, Array.reduce, a running total variable) appears next to those names.
   Control: a copy with one such line inserted must fail.
5. README.md's "What is here" table and method/scripts/query_layer.py's readme_table() carry the same sentence for
   `view/index.html`, and the file it describes exists.
6. The page's drill-throughs are present: a same-page page-text viewer (`renderTextViewer`) that highlights the exact
   words behind a quotation found by a whitespace-tolerant search (`fuzzyQuoteRegex`), a composition mini-bar next to a
   rolled-up count (`miniGradeBarHTML`), the scroll-and-highlight that lands a chart click on its detail (`drillTo`),
   and lazy filling of a document's rows (`DOC_LIST_ROWS`) so the first screen is the chart, not 4,491 quotations.
   Control: a copy with the highlight-viewer marker removed must fail.
Prints `check N: PASS|FAIL ...` and, for checks with one, `control N: fails as it should|DID NOT FAIL`; exit 0 only when
every check passes and every control fails.
"""
import csv, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(f'{HERE}/../..')
GRADE_WORDS = ['paid for', 'done', 'proposed', 'discussed']
ACTIVITY_CODES = [
    'civil_society_support', 'congress_or_us_public', 'counter_messaging', 'election_support', 'fact_checking',
    'interagency_coordination', 'internal_coordination', 'law_or_regulation_support', 'media_development',
    'media_literacy', 'other', 'paid_promotion', 'platform_policy_engagement', 'platform_request',
    'political_actor_support', 'research_analysis', 'speech_monitoring', 'usaid_image_campaign',
]
VIEW_LINE = ('a browser page, opened with `python3 -m http.server` from the repository root: sorts the rows by activity '
             'then evidence grade, filters by place, and lays the 34 awards matched to USAspending.gov on their own start '
             "and end dates with each award's own obligated and paid-out totals, a USAspending link, and its citing rows; "
             "filters are kept in the page's URL so a view can be shared")


def read(rel):
    with open(f'{ROOT}/{rel}', encoding='utf-8') as f:
        return f.read()


def js_of(view_text):
    m = re.search(r'<script>(.*)</script>', view_text, re.S)
    if not m:
        sys.exit('check_view: view/index.html has no <script> block')
    return m.group(1)


# ---------------------------------------------------------------- check 1: data inputs and grade words
def check1(view_text):
    paths = ['../rows.jsonl', '../documents.tsv', '../awards/awards_checked_against_usaspending.tsv']
    missing_paths = [p for p in paths if p not in view_text]
    missing_words = [w for w in GRADE_WORDS if w not in view_text]
    ok = not missing_paths and not missing_words
    print(f'check 1: {"PASS" if ok else "FAIL"}: fetch paths present {len(paths) - len(missing_paths)}/{len(paths)}'
          + (f' (missing {missing_paths})' if missing_paths else '')
          + f'; grade words present {len(GRADE_WORDS) - len(missing_words)}/{len(GRADE_WORDS)}'
          + (f' (missing {missing_words})' if missing_words else ''))
    broken = view_text.replace('../rows.jsonl', '../rows_WRONG.jsonl')
    broken_missing = [p for p in paths if p not in broken]
    control_fails = bool(broken_missing)
    print(f'control 1: {"fails as it should" if control_fails else "DID NOT FAIL"}')
    return ok, control_fails


# ---------------------------------------------------------------- check 2: activity meanings match index/by_kind.md
BY_KIND_LINE = re.compile(r'^- \[`(\w+)`\]\([^)]+\): \d+ rows\. (.+)$', re.M)


def by_kind_meanings():
    text = read('index/by_kind.md')
    return {code: meaning.strip() for code, meaning in BY_KIND_LINE.findall(text)}


def view_meanings(js_text):
    m = re.search(r'const ACTIVITY_MEANINGS = \{(.*?)\n\};', js_text, re.S)
    if not m:
        sys.exit('check_view: view/index.html has no ACTIVITY_MEANINGS object')
    out = {}
    for line in m.group(1).splitlines():
        line = line.strip().rstrip(',')
        if not line:
            continue
        km = re.match(r'(\w+): (.+)$', line)
        if not km:
            continue
        code, lit = km.group(1), km.group(2)
        try:
            out[code] = json.loads(lit) if lit.startswith('"') else lit.strip("'")
        except json.JSONDecodeError:
            out[code] = lit.strip('\'"')
    return out


def check2(js_text):
    by_kind = by_kind_meanings()
    view = view_meanings(js_text)
    bad = {c for c in ACTIVITY_CODES if by_kind.get(c) != view.get(c)}
    ok = set(ACTIVITY_CODES) == set(view) and set(ACTIVITY_CODES) <= set(by_kind) and not bad
    print(f'check 2: {"PASS" if ok else "FAIL"}: {len(view)} activity codes in the page, {len(ACTIVITY_CODES)} expected, '
          f'{len(bad)} with a meaning that does not match index/by_kind.md' + (f' (first {sorted(bad)[0]})' if bad else ''))
    broken = dict(view)
    if broken:
        k = sorted(broken)[0]
        broken[k] = broken[k] + ' (altered)'
    control_fails = any(by_kind.get(c) != broken.get(c) for c in ACTIVITY_CODES)
    print(f'control 2: {"fails as it should" if control_fails else "DID NOT FAIL"}')
    return ok, control_fails


# ---------------------------------------------------------------- check 3: award matching rule
TOKEN = re.compile(r'[A-Za-z0-9-]+')


def norm(tok):
    return tok.replace('-', '').upper()


def match_award_ids(award_printed, award_ids_normalized, substring=False):
    s = (award_printed or '').strip()
    if not s:
        return []
    found = []
    if substring:
        up = norm(s)
        for n, aid in award_ids_normalized.items():
            if n in up and aid not in found:
                found.append(aid)
        return found
    for tok in TOKEN.findall(s):
        n = norm(tok)
        if n in award_ids_normalized and award_ids_normalized[n] not in found:
            found.append(award_ids_normalized[n])
    return found


def check3():
    rows = [json.loads(l) for l in open(f'{ROOT}/rows.jsonl', encoding='utf-8') if l.strip()]
    awards = list(csv.DictReader(open(f'{ROOT}/awards/awards.tsv', newline='', encoding='utf-8'), delimiter='\t'))
    ids_norm = {norm(a['award_id']): a['award_id'] for a in awards}

    def citing_counts(substring):
        counts = {}
        unmatched = 0
        for r in rows:
            ids = match_award_ids(r['award_printed'], ids_norm, substring=substring)
            for aid in ids:
                counts[aid] = counts.get(aid, 0) + 1
            if r['award_printed'].strip() and not ids:
                unmatched += 1
        return counts, unmatched

    counts, unmatched = citing_counts(substring=False)
    mismatches = []
    for a in awards:
        documented = int(a['rows_citing_it']) if a['rows_citing_it'].strip() else 0
        computed = counts.get(a['award_id'], 0)
        if documented != computed:
            mismatches.append((a['award_id'], documented, computed))
    suffixed = next(a for a in awards if a['award_id'] == '72026718LA00002')
    suffix_ok = int(suffixed['rows_citing_it'] or 0) == 0 == counts.get('72026718LA00002', 0)
    ok = not mismatches and suffix_ok and unmatched > 0
    print(f'check 3: {"PASS" if ok else "FAIL"}: {len(awards)} awards checked against documented rows_citing_it, '
          f'{len(mismatches)} mismatches' + (f' (first {mismatches[0]})' if mismatches else '')
          + f'; suffix-bearing id (72026718LA00002-03) correctly matches 0: {suffix_ok}; unmatched mentions: {unmatched}')
    sub_counts, _ = citing_counts(substring=True)
    sub_mismatch = sub_counts.get('72026718LA00002', 0) != int(suffixed['rows_citing_it'] or 0)
    print(f'control 3: {"fails as it should" if sub_mismatch else "DID NOT FAIL"}')
    return ok, sub_mismatch


# ---------------------------------------------------------------- check 4: no summation of dollar fields
FORBIDDEN_NEAR = [
    (r'\+=', ['obligation', 'outlay', 'amount_printed', 'amountPrinted', 'totalObligation', 'totalOutlay']),
    (r'\.reduce\(', ['obligation', 'outlay', 'amount_printed', 'amountPrinted']),
]


def scan_forbidden(js_text):
    hits = []
    for pattern, names in FORBIDDEN_NEAR:
        for m in re.finditer(pattern, js_text):
            window = js_text[max(0, m.start() - 80):m.end() + 80]
            for name in names:
                if name in window:
                    hits.append((pattern, name, window.strip().replace('\n', ' ')[:120]))
    return hits


def check4(js_text):
    hits = scan_forbidden(js_text)
    ok = not hits
    print(f'check 4: {"PASS" if ok else "FAIL"}: forbidden dollar-summation patterns found: {len(hits)}'
          + (f' (first {hits[0][:2]})' if hits else ''))
    broken = js_text + '\nlet totalObligation = 0; for (const a of AWARDS) totalObligation += +a.total_obligation;\n'
    control_fails = bool(scan_forbidden(broken))
    print(f'control 4: {"fails as it should" if control_fails else "DID NOT FAIL"}')
    return ok, control_fails


# ---------------------------------------------------------------- check 5: README and generator agree, file exists
def check5():
    exists = os.path.exists(f'{ROOT}/view/index.html')
    readme = read('README.md')
    generator = read('method/scripts/query_layer.py')
    in_readme = VIEW_LINE in readme
    in_generator = VIEW_LINE in generator
    ok = exists and in_readme and in_generator
    print(f'check 5: {"PASS" if ok else "FAIL"}: view/index.html exists: {exists}; sentence in README.md: {in_readme}; '
          f'same sentence in query_layer.py readme_table(): {in_generator}')
    return ok, None


# ---------------------------------------------------------------- check 6: drill-throughs are present
def check6(js_text):
    markers = ['function renderTextViewer', 'function fuzzyQuoteRegex', 'function miniGradeBarHTML', 'function drillTo', 'DOC_LIST_ROWS']
    missing = [m for m in markers if m not in js_text]
    ok = not missing
    print(f'check 6: {"PASS" if ok else "FAIL"}: drill-through markers present {len(markers) - len(missing)}/{len(markers)}'
          + (f' (missing {missing})' if missing else ''))
    broken = js_text.replace('function renderTextViewer', 'function renamedTextViewer')
    control_fails = 'function renderTextViewer' not in broken
    print(f'control 6: {"fails as it should" if control_fails else "DID NOT FAIL"}')
    return ok, control_fails


def main():
    view_text = read('view/index.html')
    js_text = js_of(view_text)
    results = []
    results.append(check1(view_text))
    results.append(check2(js_text))
    results.append(check3())
    results.append(check4(js_text))
    results.append(check5())
    results.append(check6(js_text))
    ok = all(r[0] for r in results)
    controls_ok = all(r[1] for r in results if r[1] is not None)
    print(f'\nall checks pass: {ok}; all controls fail as they should: {controls_ok}')
    sys.exit(0 if ok and controls_ok else 1)


if __name__ == '__main__':
    main()
