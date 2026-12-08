#!/usr/bin/env python3
"""The query layer of the data part (docs/waves/QUERY_LAYER_BRIEF.md): one SQLite file with full-text search, CSV copies of the two
main tables, schema.sql, small pages a browsing chatbot can fetch (INDEX.md, index/), llms.txt, AGENTS.md and QUERY.md, plus the
README section "Ask a chatbot about these files" and the FIELDS.md section on the SQLite tables.

Everything is generated from the data part's own files and nothing else: documents.tsv, rows.jsonl, rows.tsv, rows_excluded.jsonl,
text/*.txt, awards/*.tsv, VERSION, the licence lines of README.md, the rows table of FIELDS.md and the activity codes of
method/contracts/COMMON_extract_v1.md. Deterministic: inserts in sorted order, no clock or machine path in any file, so the same
inputs give the same bytes.

2026-12-08 (second README check, lane rc2_01; old copy query_layer.v4-20261208.py.txt): the word-index sentence of llms.txt is the fixed
WORDS_SENTENCE (a two-letter file can point on; the supervisor's ruling 5), the example names the whole chain of files, and the notes of
documents.pages, pages_with_text_layer, pages_read_by_ocr and awards.rows_citing_it say what the columns hold.
2026-12-08 (third README check, lane rc3_01; old copy query_layer.v5-20261208.py.txt; docs/waves/README_FIX3_BRIEF.md, rulings 7 and 8):
the last sentence of WORDS_SENTENCE names the two kinds of word the index does not list (shorter than 3 characters; too common, named
with its count) and the build stops unless the index lists words of 3 or more; the same claim in index/words.md and at the head of each
word file says the same. The notes of `counterpart_type` and of `usaid_unit`, `counterpart`, `country` in the SQLite tables `rows` and
`rows_excluded` give the values found, and the names not in the document's text, counted for that table (table_notes; FIELDS.md's rows
table gives the same for both files).

Used by scripts/build_release.py --part data (build(D, D, want=...) before MANIFEST.sha256 is written) and by
scripts/check_query_layer.py (build(draft, scratch) twice, to show that two builds give identical bytes). Not run on its own.
"""
import collections, csv, json, os, posixpath, re, sqlite3, unicodedata, urllib.parse

REPO = 'https://github.com/kevinnbass/usaid-files-data'
RAW = 'https://raw.githubusercontent.com/kevinnbass/usaid-files-data/main/'
PAGE_TARGET = 95_000          # a generated page aims under this many bytes (a browsing chatbot reads pages of about 100 KB)
PAGE_LIMIT = 120_000          # no generated page may be larger (scripts/check_query_layer.py, check 4)
SQLITE_SPLIT = 28_000_000     # over this, usaid_files_rows_only.sqlite is written too (Claude takes files up to 30 MB)
GRADE_WORDS = {'A_funded': 'paid for', 'B_done': 'done', 'C_proposed': 'proposed', 'D_discussed': 'discussed'}
MARKER = re.compile(r'^===== page (\d+) \[([^\]]*)\] =====$', re.M)
TOKENIZE = 'porter unicode61'      # words reduced to their stem; private-use symbols of the text (font bullets) added as separators: tokenizer()
PRIVATE_USE = re.compile('[\ue000-\uf8ff]')
MIN_WORD = 3                  # word index: shortest word listed (4 if the index would pass WORD_INDEX_MAX bytes)
WORD_INDEX_MAX = 12_000_000
COMMON = 400                  # a word on more than this many pages is named in the word index's hub, not listed
TOPIC_SENTENCES = ("For a topic rather than a single word (for example polling about USAID's reputation), open the list of the kind of activity that fits (index/by_kind.md): its pages give every row with its exact quotation. Or look up two or three words of the topic in the word index and open the cards of the documents that have them all.")      # fixed text (supervisor, round 3)
WORDS_SENTENCE = ("To find where a word or a name appears: open index/words/<first two letters>.md and look the word up. That file either "
                  "lists the word or points on to a file named by the word's first three letters (and that one, for some words, to a file of its "
                  "first four), which lists it. If a word of 3 or more letters or digits is neither listed in them nor named in one of them as too "
                  "common to list, it does not appear in the text of any page.")      # fixed text
# (round 3; corrected after the second README check, llms.txt #15: a two-letter file can point on; the supervisor's ruling 5, 2026-12-08;
# its last sentence corrected after the third README check, llms.txt #16: words under 3 characters and too-common words are not listed;
# ruling 8 of docs/waves/README_FIX3_BRIEF.md. WORDS_MIN is the "3" it says: the build stops when the index lists from another length)
WORDS_MIN = 3
MAX_PREFIX = 4                # the word index may split a file down to this many first letters; WORDS_SENTENCE says "three or four"
WORD_RE = re.compile(r'[^\W_]+')
WINDOWS_RESERVED = {'con', 'prn', 'aux', 'nul'} | {f'{d}{i}' for d in ('com', 'lpt') for i in range(10)}
csv.field_size_limit(1 << 30)

# Fixed texts (docs/waves/QUERY_LAYER_BRIEF.md, "Texts that are fixed"): word for word; only the number of files is filled in.
HOW_TO_ANSWER = '''You are answering from the USAID Files database: the {n} files that usaid.gov posted as the "USAID Files" in November and December 2026, with the text of every page and one row for each thing a document shows USAID (or a party it funds) doing, paying for, asking for or proposing.
1. Answer only from this database. If it has nothing on the question, say so. Do not fill gaps from memory.
2. Search `rows` first (full-text search `rows_fts`, or filter by `row_countries.country`, `grade`, `activity`), then read the page in `pages` for context. For a word or name that may not be in any row, search `pages_fts`.
3. Quote the `quote` exactly and cite every claim: the document's title, the page, the row's `uid`, and the document's address on usaid.gov (view `rows_cited`).
4. Say how firmly the document shows it, from `grade`: paid for (the document shows USAID funding or presents the work as USAID's own program), done (shown done or under way, no funding shown), proposed (a plan, draft, recommendation or funding request), discussed (raised or briefed, no USAID action shown). Never describe a proposal as something that happened.
5. A row says what one document shows. The same program appears in many documents, so a count of rows is not a count of programs; do not add up amounts.
6. The administration chose which files to post. Nothing here is a share of USAID's work or budget, and the rows are not a complete list of what the documents contain.'''
PROMPT_A = "I uploaded usaid_files.sqlite (from github.com/kevinnbass/usaid-files-data). Open it, run SELECT value FROM about WHERE key='how_to_answer'; and follow those rules exactly. My question: <your question>"
PROMPT_B = 'Read https://raw.githubusercontent.com/kevinnbass/usaid-files-data/main/llms.txt and follow it to answer from the USAID Files, citing document, page and exact quotation. My question: <your question>'
PROMPT_C = 'Clone https://github.com/kevinnbass/usaid-files-data, read AGENTS.md, and answer from usaid_files.sqlite, citing document, page and exact quotation. My question: <your question>'

THINGS_TO_ASK = [
    'What do the files say about Facebook or Meta? Quote each passage with its document and page.',
    'What did USAID pay for in Ukraine, according to these files?',
    'Which documents mention TikTok, and what do they say?',
    'What do the files show about the Information Resilience Council?',
    'What amounts of money are printed for work in Serbia? List each with its document and page; do not add them up.',
    'Which proposals (not things done) concern Kenya?',
    'Which organisations does USAID fund or work with most often in these files?',
    'Summarise document batch-2-001: what it is, and every row with its page and quotation.',
]

DOC_NOTES = {
    'id': 'the document\'s id: its text is text/<id>.txt and its card index/doc/<id>.md',
    'batch': 'which of the two postings on usaid.gov (1 or 2)',
    'title_on_usaid_gov': 'the title as usaid.gov lists it',
    'type_on_usaid_gov': 'the type as usaid.gov lists it (Email, Document, Presentation ...)',
    'filename': 'the file\'s name on usaid.gov',
    'address_on_usaid_gov': 'the file\'s address on usaid.gov',
    'bytes': 'size of the file',
    'sha256': 'SHA-256 of the file',
    'proof_of_copy': 'how the file was shown to be usaid.gov\'s (proof/verification.tsv)',
    'pages': 'pages of the document; empty for a video (its ten-minute transcript segments are lines of `pages`)',
    'pages_with_text_layer': 'pages whose text layer is long enough to use (the rule: FIELDS.md, documents.tsv)',
    'pages_read_by_ocr': 'the other pages (`pages` minus `pages_with_text_layer`), whose text layer is too short to use; not every one has an OCR line in `pages` (FIELDS.md, documents.tsv, gives the counts)',
    'what_the_document_is': 'a few words on what the document is, written by the first reader',
    'rows': 'how many rows of `rows` the document has',
    'file_in_this_repository': 'path of the file in this repository; empty for the videos (over the size limit) or where originals were not included',
    'text_in_this_repository': 'path of the text of every page',
}
AWARD_NOTES = {
    'award_id': 'an award or contract number as the documents print it',
    'rows_citing_it': 'how many rows print it in `award_printed` as a whole word, hyphens ignored; a number printed with a suffix (such as -03) is not counted, and the cell is empty when no row prints it so',
    'recipient': 'recipient on USAspending.gov',
    'type': 'kind of award on USAspending.gov',
    'start': 'start of the award on USAspending.gov',
    'end': 'end of the award on USAspending.gov',
    'total_obligation_whole_award': 'total obligated over the whole award on USAspending.gov (US dollars; not the amount of any one activity)',
    'total_obligation': 'total obligated over the whole award on USAspending.gov (US dollars)',
    'total_outlay': 'total paid out over the whole award on USAspending.gov (US dollars)',
    'description': 'the award\'s description on USAspending.gov',
    'regulator_record_saved': 'where the project saved the USAspending.gov record (not included in this repository)',
    'saved': 'where the project saved the USAspending.gov record (not included in this repository)',
    'unique_key': 'the award\'s key on USAspending.gov',
    'status': 'whether the USAspending.gov record was found and saved',
    'lake_total_field': 'the same total read from a second copy of USAspending.gov data, for comparison',
    'agrees': 'whether the two totals agree',
}
VIEW_COLS = [('r.uid', 'uid'), ('r.doc_id', 'doc_id'), ('d.title_on_usaid_gov', 'title_on_usaid_gov'), ('r.page', 'page'),
             (None, 'grade_in_words'), ('r.grade', 'grade'), ('r.what', 'what'), ('r.quote', 'quote'), ('r.quote2_page', 'quote2_page'),
             ('r.quote2', 'quote2'), ('r.actor', 'actor'), ('r.usaid_unit', 'usaid_unit'), ('r.counterpart', 'counterpart'),
             ('r.counterpart_type', 'counterpart_type'), ('r.country', 'country'), ('r.activity', 'activity'), ('r.amount_printed', 'amount_printed'),
             ('r.award_printed', 'award_printed'), ('r.period_printed', 'period_printed'), ('r.doc_status', 'doc_status'),
             ('d.address_on_usaid_gov', 'address_on_usaid_gov'), ('d.type_on_usaid_gov', 'type_on_usaid_gov')]
INT_COLS = {'batch', 'bytes', 'pages', 'pages_with_text_layer', 'pages_read_by_ocr', 'rows', 'rows_citing_it', 'page', 'quote2_page'}
REAL_COLS = {'total_obligation_whole_award', 'total_obligation', 'total_outlay', 'lake_total_field'}


# ---------------------------------------------------------------- inputs (the data part's own files)

def read_tsv(path):
    with open(path, newline='', encoding='utf-8') as f:
        t = list(csv.reader(f, delimiter='\t'))
    return t[0], t[1:]


def read_jsonl(path):
    return [json.loads(l) for l in open(path, encoding='utf-8') if l.strip()] if os.path.exists(path) else []


def section(text, heading):
    """Lines of a markdown section (from `heading` to the next heading of the same or a higher level)."""
    lines, out, on, level = text.split('\n'), [], False, heading.split(' ')[0]
    for l in lines:
        if l == heading:
            on = True; continue
        if on and re.match(r'#{1,%d} ' % len(level), l):
            break
        if on:
            out.append(l)
    return out


def row_notes(fields_md):
    """Field notes of the rows table of FIELDS.md (`| \\`a\\`, \\`b\\` | content |`)."""
    notes = {}
    for l in section(fields_md, '## rows.jsonl / rows.tsv / rows_excluded.jsonl'):
        if l.startswith('| `'):
            name, content = l.strip().strip('|').split('|', 1)
            for f in re.findall(r'`([a-z0-9_]+)`', name):
                notes[f] = content.strip()
    return notes


CT_SPLIT = '; the values found'          # where the counterpart_type note of FIELDS.md's rows table turns to its counted values
NAMES_SPLIT = '; in `rows.jsonl`'         # where the note of usaid_unit, counterpart, country turns to its counts
NAME_FIELDS = ('usaid_unit', 'counterpart', 'country')


def norm_name(s):
    """A name or a document's text as compared when asking whether the document prints the name: NFKC, lower case, white space
    collapsed (a name broken over two lines is found)."""
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', s or '').lower()).strip()


def names_not_in_text(rows, texts, field):
    """(rows with a value in `field`, of those the rows with a name, a part between `;`, that the text of the row's document does
    not contain). `texts`: {doc_id: norm_name(text of the document)}. Used for FIELDS.md (scripts/build_release.py) and the notes here."""
    have = miss = 0
    for r in rows:
        parts = [norm_name(p) for p in str(r.get(field) or '').split(';') if p.strip()]
        if not parts:
            continue
        have += 1
        t = texts.get(r['doc_id'], '')
        miss += any(p not in t for p in parts)
    return have, miss


def ct_values(rows):
    """The values of `counterpart_type` in these rows, most frequent first, as FIELDS.md prints them."""
    c = collections.Counter(r.get('counterpart_type', '') or '' for r in rows)
    named_empty = sum(1 for r in rows if not r.get('counterpart_type') and r.get('counterpart'))
    vals = [f'`{k}`' for k, n in sorted(c.items(), key=lambda x: (-x[1], x[0])) if k]
    return ', '.join(vals) + ((', or empty (no category given' + ('' if named_empty else '; then the row names no counterpart either') + ')') if c.get('') else '')


def split_pages(doc_id, s):
    """[(doc_id, page, source, text)] of one text/<id>.txt: each page's words from after its marker line to the next marker."""
    out, ms = [], list(MARKER.finditer(s))
    for i, m in enumerate(ms):
        start = m.end() + 1 if s[m.end():m.end() + 1] == '\n' else m.end()
        end = ms[i + 1].start() if i + 1 < len(ms) else len(s)
        out.append((doc_id, int(m.group(1)), m.group(2), s[start:end]))
    return out


def doc_texts(pages):
    """{doc_id: norm_name of the words of all its pages} (marker lines left out), for names_not_in_text."""
    t = collections.defaultdict(list)
    for doc_id, _page, _src, text in pages:
        t[doc_id].append(text)
    return {d: norm_name('\n'.join(v)) for d, v in t.items()}


def table_notes(rn, rows, texts):
    """The notes of one SQLite table of rows (`rows` or `rows_excluded`): those of FIELDS.md's rows table, with the values of
    `counterpart_type` and the counts of names not in the document's text counted for this table and this column."""
    out = dict(rn)
    if CT_SPLIT not in rn['counterpart_type']:
        raise SystemExit('query layer: the counterpart_type note of FIELDS.md has no "' + CT_SPLIT + '"')
    out['counterpart_type'] = rn['counterpart_type'].split(CT_SPLIT, 1)[0] + '; the values found in this table: ' + ct_values(rows)
    for f in NAME_FIELDS:
        if NAMES_SPLIT not in rn[f]:
            raise SystemExit(f'query layer: the note of {f} in FIELDS.md has no "{NAMES_SPLIT}"')
        have, miss = names_not_in_text(rows, texts, f)
        out[f] = (rn[f].split(NAMES_SPLIT, 1)[0] + f'; in this table {miss} of the {have} rows with a `{f}` hold a name (a part between `;`) '
                  'that the text of the row\'s document in `text/` does not contain, compared without regard to case or line breaks')
    return out


def activity_meanings(contract):
    """Code -> meaning, from the section "Activity codes" of the reading contract."""
    s = ' '.join(section(contract, '### Activity codes (choose the closest; `other` needs a note)'))
    out = {c: ' '.join(m.split()) for c, m in re.findall(r'`([a-z_]+)` \(([^)]*)\)', s)}
    if re.search(r'`other`', s):
        out['other'] = 'none of the other codes fits'
    return out


def read_inputs(src):
    I = {}
    I['doc_head'], doc_lines = read_tsv(src + '/documents.tsv')
    I['docs'] = sorted((dict(zip(I['doc_head'], r)) for r in doc_lines), key=lambda d: d['id'])
    I['rows'] = sorted(read_jsonl(src + '/rows.jsonl'), key=lambda r: r['uid'])
    I['row_head'], _ = read_tsv(src + '/rows.tsv')
    I['excluded'] = sorted(read_jsonl(src + '/rows_excluded.jsonl'), key=lambda r: r['uid'])
    I['pages'] = []
    for d in I['docs']:
        p = f'{src}/text/{d["id"]}.txt'
        if not os.path.exists(p):
            continue
        I['pages'].extend(split_pages(d['id'], open(p, encoding='utf-8', newline='').read()))
        I.setdefault('text_bytes', {})[d['id']] = os.path.getsize(p)
    I['awards'] = []
    if os.path.isdir(src + '/awards'):
        for f in sorted(os.listdir(src + '/awards')):
            if f.endswith('.tsv'):
                h, lines = read_tsv(f'{src}/awards/{f}')
                I['awards'].append((f[:-4], h, sorted(lines)))
    I['version'] = open(src + '/VERSION', encoding='utf-8').read().strip()
    readme = open(src + '/README.md', encoding='utf-8').read()
    I['licence'] = ' '.join(l.strip() for l in section(readme, '## Licence') if l.startswith(('Original documents:', 'Tables and text made here:')))
    I['fields_rows'] = row_notes(open(src + '/FIELDS.md', encoding='utf-8').read())
    cp = src + '/method/contracts/COMMON_extract_v1.md'
    I['activity'] = activity_meanings(open(cp, encoding='utf-8').read()) if os.path.exists(cp) else {}
    return I


def places(country):
    return [p.strip() for p in (country or '').split(';') if p.strip()]


# ---------------------------------------------------------------- the SQLite file

def col_type(c):
    return 'INTEGER' if c in INT_COLS else 'REAL' if c in REAL_COLS else 'TEXT'


def create_table(name, cols, extra=()):
    items = [f'  -- {note}\n  {c} {t}' for c, t, note in cols] + [f'  {e}' for e in extra]
    return f'CREATE TABLE {name} (\n' + ',\n'.join(items) + '\n)'


def tokenizer(I):
    """The FTS5 tokenize option: the private-use characters found in the page text and rows (bullets of symbol fonts, which unicode61
    would count as letters) are separators, so a phrase is found across a bullet."""
    pua = sorted({ch for p in I['pages'] for ch in PRIVATE_USE.findall(p[3])} |
                 {ch for r in I['rows'] for k in ('what', 'quote', 'quote2', 'counterpart', 'usaid_unit', 'country') for ch in PRIVATE_USE.findall(r.get(k) or '')})
    return (f'"{TOKENIZE} separators \'{"".join(pua)}\'"' if pua else f"'{TOKENIZE}'"), pua


def schema(I, with_pages=True):
    """The CREATE statements (with a comment line per column), in order; schema.sql is these joined."""
    rn = I['fields_rows']
    tok, pua = tokenizer(I)
    seps = (' Private-use characters ' + ', '.join(f'U+{ord(c):04X}' for c in pua) + ' (bullets of symbol fonts) count as spaces.') if pua else ''
    miss = [c for c in I['row_head'] if c not in rn] + [c for c in I['doc_head'] if c not in DOC_NOTES] + \
        [c for _, h, _ in I['awards'] for c in h if c not in AWARD_NOTES]
    if miss:
        raise SystemExit('query layer: no note for columns ' + ', '.join(miss))
    texts = doc_texts(I['pages'])
    rn_rows, rn_exc = table_notes(rn, I['rows'], texts), table_notes(rn, I['excluded'], texts)
    row_cols = [(c, col_type(c) + (' PRIMARY KEY' if c == 'uid' else ''), rn_rows[c]) for c in I['row_head']]
    out = [
        create_table('documents', [(c, col_type(c) + (' PRIMARY KEY' if c == 'id' else ''), DOC_NOTES[c]) for c in I['doc_head']]),
        create_table('rows', row_cols),
        create_table('row_countries', [('uid', 'TEXT NOT NULL', 'the row (`rows.uid`)'),
                                       ('country', 'TEXT NOT NULL COLLATE NOCASE', 'one place of the row\'s `country`, split on `;` and trimmed, as printed (compared without regard to case); rows with an empty `country` have no line')]),
        create_table('rows_excluded', [(c, col_type(c), rn_exc[c]) for c in I['row_head']]),
    ]
    if with_pages:
        out.append(create_table('pages', [('doc_id', 'TEXT NOT NULL', 'the document (`documents.id`)'),
                                          ('page', 'INTEGER NOT NULL', 'the page number of the marker line `===== page N [source] =====` in text/<doc_id>.txt'),
                                          ('source', 'TEXT NOT NULL', 'where the words came from (the bracket of the marker): text layer, OCR of page image, machine transcript of video segment, spreadsheet sheet; a page can have both a text layer and an OCR line'),
                                          ('text', 'TEXT NOT NULL', 'the words of the page exactly as in text/<doc_id>.txt, from after its marker line to the next marker')]))
    for name, h, _ in I['awards']:
        out.append(create_table(name, [(c, col_type(c), AWARD_NOTES[c]) for c in h]))
    out += [
        create_table('activity_codes', [('code', 'TEXT PRIMARY KEY', 'an activity code of `rows.activity`'),
                                         ('meaning', 'TEXT', 'its meaning in the reading contract (method/contracts/COMMON_extract_v1.md)')]),
        create_table('about', [('key', 'TEXT PRIMARY KEY', 'what the line gives (version, counts, licence, limits, how_to_answer, tables)'),
                               ('value', 'TEXT', 'the text or number')]),
        'CREATE INDEX rows_doc_id ON rows(doc_id)', 'CREATE INDEX rows_grade ON rows(grade)', 'CREATE INDEX rows_activity ON rows(activity)',
        'CREATE INDEX row_countries_country ON row_countries(country)', 'CREATE INDEX row_countries_uid ON row_countries(uid)',
    ]
    if with_pages:
        out.append('CREATE INDEX pages_doc_page ON pages(doc_id, page)')
    out.append(f"-- full-text search over rows (joined back by uid; reads its text from `rows`): WHERE rows_fts MATCH 'words'.{seps}\n"
               f"CREATE VIRTUAL TABLE rows_fts USING fts5(uid UNINDEXED, what, quote, quote2, counterpart, usaid_unit, country, content='rows', content_rowid='rowid', tokenize={tok})")
    if with_pages:
        out.append(f"-- full-text search over the text of every page (joined back by doc_id and page; reads its text from `pages`).{seps}\n"
                   f"CREATE VIRTUAL TABLE pages_fts USING fts5(doc_id UNINDEXED, page UNINDEXED, source UNINDEXED, text, content='pages', content_rowid='rowid', tokenize={tok})")
    case = ' '.join(f"WHEN '{k}' THEN '{v}'" for k, v in GRADE_WORDS.items())
    cols = [f'CASE r.grade {case} ELSE r.grade END AS {n}' if e is None else (e if e.split('.')[1] == n else f'{e} AS {n}') for e, n in VIEW_COLS]
    out.append('-- each row with its document\'s title and address on usaid.gov (the same column names as in documents) and the grade in words\n'
               '-- (paid for, done, proposed, discussed)\n'
               'CREATE VIEW rows_cited AS SELECT\n  ' + ',\n  '.join(cols) + '\nFROM rows r JOIN documents d ON d.id = r.doc_id')
    return out


def typed(c, v):
    """A cell as stored: integer and real columns hold NULL where the file has '' or null; text is kept as it is."""
    if c in INT_COLS:
        return None if v in ('', None) else int(v)
    if c in REAL_COLS:
        return None if v in ('', None) else float(v)
    return v


def limits_short(I):
    videos = sum(1 for d in I['docs'] if int(d['bytes'] or 0) > 95_000_000)
    ocr = sum(1 for p in I['pages'] if 'OCR' in p[2])
    return '\n'.join([
        '1. The administration chose which files to post: nothing here is a share of USAID\'s work or budget, and nothing here shows what was not posted.',
        '2. AI readers wrote and checked the rows under written contracts (method/contracts/); the rows are not a complete list of what the documents show, so search the page text too.',
        '3. A grade says what one document shows, not whether something happened: a draft or proposal is graded proposed even where another document shows it was done.',
        f'4. The {videos} videos are not in the repository (too large); their machine transcripts are in the page text.',
        f'5. Words a page shows struck through are marked ~~...~~ only on the {ocr} pages read by OCR; on pages with a text layer a struck word looks like any other (README, Limits).',
    ])


TABLES_SHORT = '''documents(id, batch, title_on_usaid_gov, type_on_usaid_gov, address_on_usaid_gov, pages, rows, what_the_document_is, ...): one line per file
rows(uid, doc_id, page, quote, quote2_page, quote2, what, actor, usaid_unit, counterpart, counterpart_type, country, activity, grade, amount_printed, award_printed, period_printed, doc_status, origin, status, settled_by)
row_countries(uid, country): one line per place a row names (country compared without regard to case)
pages(doc_id, page, source, text): the text of every page; a page can have a text-layer line and an OCR line
rows_fts, pages_fts: full-text search: SELECT uid FROM rows_fts WHERE rows_fts MATCH '"words"'; SELECT doc_id, page FROM pages_fts WHERE pages_fts MATCH '"words"'
rows_cited: view: each row with its document's title_on_usaid_gov, address_on_usaid_gov, type_on_usaid_gov and grade_in_words (paid for, done, proposed, discussed)
rows_excluded: rows kept off the table (same columns as rows)
awards, awards_checked_against_usaspending: award numbers the documents print, with their records on USAspending.gov
activity_codes(code, meaning): what each value of rows.activity means; about(key, value): version, counts, licence, limits, how_to_answer
Every CREATE statement with a comment on each column: schema.sql; every field: FIELDS.md'''


def how_to_query():
    """The block after the six rules (about.how_to_answer, AGENTS.md, schema.sql). Every line that starts with SELECT is one runnable
    query (scripts/check_query_layer.py, check 3, runs each and wants at least one line back); the column names are the real ones."""
    return '\n'.join([
        'How to query this database:',
        '- Search the rows: write the search table\'s own name before MATCH (rows_fts MATCH, not an alias), put every word or phrase in double quotes inside the single quotes, and join them with OR (or AND, NOT):',
        "SELECT c.uid, c.title_on_usaid_gov, c.page, c.grade_in_words, c.quote, c.address_on_usaid_gov FROM rows_fts JOIN rows_cited c ON c.uid = rows_fts.uid WHERE rows_fts MATCH '\"facebook\" OR \"meta\"' ORDER BY c.doc_id, c.page, c.uid;",
        '- A figure or a word with a sign in it goes in double quotes the same way:',
        "SELECT c.uid, c.title_on_usaid_gov, c.page, c.grade_in_words, c.amount_printed, c.quote FROM rows_fts JOIN rows_cited c ON c.uid = rows_fts.uid WHERE rows_fts MATCH '\"$3 million\"' ORDER BY c.doc_id, c.page, c.uid;",
        '- Search the text of every page, with the words around each hit (this also finds words that stand in no row):',
        "SELECT pages_fts.doc_id, pages_fts.page, snippet(pages_fts, 3, '[', ']', ' ... ', 12) AS passage FROM pages_fts WHERE pages_fts MATCH '\"media literacy\"' ORDER BY rank LIMIT 20;",
        '- Rows for a place (places as the documents print them; COLLATE NOCASE ignores case):',
        "SELECT c.uid, c.title_on_usaid_gov, c.page, c.grade_in_words, c.what, c.quote FROM row_countries rc JOIN rows_cited c ON c.uid = rc.uid WHERE rc.country = 'kenya' COLLATE NOCASE ORDER BY c.doc_id, c.page, c.uid;",
        '- All rows of one document:',
        "SELECT uid, page, grade_in_words, what, quote, quote2_page, quote2 FROM rows_cited WHERE doc_id = 'batch-2-001' ORDER BY page, uid;",
        '- What the activity codes mean:',
        'SELECT code, meaning FROM activity_codes ORDER BY code;',
        '- The view rows_cited has the columns: ' + ', '.join(n for _, n in VIEW_COLS) + '. The document\'s address on usaid.gov is the column '
        'address_on_usaid_gov and its title title_on_usaid_gov, the same names as in the table documents.',
        '- The table activity_codes has the columns: code, meaning.',
        '- Inside MATCH, put every word or phrase in double quotes: signs such as $, - or \' break an unquoted search. A \' inside the SQL string is written twice.',
        '- amount_printed is text exactly as the document prints it; it can hold two figures; never sort or sum it.',
        '- A page read both from its text layer and by OCR has two lines in pages (column source).',
        '- There is no table of distinct programs: one program appears in many rows and documents. The analysis repository '
        'https://github.com/kevinnbass/usaid-files-analysis groups the rows that meet its six tests into activities.',
        '- With no sqlite3 program, Python\'s sqlite3 module does the same: import sqlite3; con = sqlite3.connect("usaid_files.sqlite"); '
        'print(con.execute("SELECT code, meaning FROM activity_codes ORDER BY code").fetchall())',
    ])


def answer_text(n):
    """about.how_to_answer: the six rules, then the How to query block."""
    return HOW_TO_ANSWER.format(n=n) + '\n\n' + how_to_query()


def about_lines(I, n_countries):
    return sorted({
        'version': I['version'], 'repository': REPO, 'licence': I['licence'], 'limits': limits_short(I),
        'how_to_answer': answer_text(len(I['docs'])), 'tables': TABLES_SHORT,
        'documents': str(len(I['docs'])), 'rows': str(len(I['rows'])), 'rows_excluded': str(len(I['excluded'])),
        'pages': str(len(I['pages'])), 'row_countries': str(n_countries[0]), 'places': str(n_countries[1]),
        'activity_codes': str(len(I['activity'])),
        **{name: str(len(lines)) for name, _, lines in I['awards']},
    }.items())


def make_db(path, I, with_pages=True):
    if os.path.exists(path):
        raise SystemExit(f'{path} exists: never overwritten')
    con = sqlite3.connect(path, isolation_level=None)
    con.execute('PRAGMA page_size=4096')
    con.execute('PRAGMA journal_mode=OFF')
    con.execute('BEGIN')
    for st in schema(I, with_pages):
        con.execute(st)
    dh, rh = I['doc_head'], I['row_head']
    con.executemany(f'INSERT INTO documents VALUES ({",".join("?" * len(dh))})', [[typed(c, d[c]) for c in dh] for d in I['docs']])
    for t, rows in (('rows', I['rows']), ('rows_excluded', I['excluded'])):
        con.executemany(f'INSERT INTO {t} VALUES ({",".join("?" * len(rh))})', [[typed(c, r.get(c, '')) for c in rh] for r in rows])
    rc = [(r['uid'], p) for r in I['rows'] for p in places(r['country'])]
    con.executemany('INSERT INTO row_countries VALUES (?, ?)', rc)
    if with_pages:
        con.executemany('INSERT INTO pages VALUES (?, ?, ?, ?)', I['pages'])
    for name, h, lines in I['awards']:
        con.executemany(f'INSERT INTO {name} VALUES ({",".join("?" * len(h))})', [[typed(c, v) for c, v in zip(h, l)] for l in lines])
    con.executemany('INSERT INTO activity_codes VALUES (?, ?)', sorted(I['activity'].items()))
    con.executemany('INSERT INTO about VALUES (?, ?)', about_lines(I, (len(rc), len({p for _, p in rc}))))
    con.execute('INSERT INTO rows_fts(rowid, uid, what, quote, quote2, counterpart, usaid_unit, country) '
                'SELECT rowid, uid, what, quote, quote2, counterpart, usaid_unit, country FROM rows ORDER BY rowid')
    con.execute("INSERT INTO rows_fts(rows_fts) VALUES('optimize')")
    if with_pages:
        con.execute('INSERT INTO pages_fts(rowid, doc_id, page, source, text) SELECT rowid, doc_id, page, source, text FROM pages ORDER BY rowid')
        con.execute("INSERT INTO pages_fts(pages_fts) VALUES('optimize')")
    con.execute('COMMIT')
    con.execute('VACUUM')
    con.close()


def sqlite_text(path):
    """Every text cell of a SQLite file, for the build's private-string check."""
    con = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    out = []
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"):
        for r in con.execute(f'SELECT * FROM "{t}"'):
            out += [v for v in r if isinstance(v, str)]
    out += [s for (s,) in con.execute('SELECT sql FROM sqlite_master WHERE sql IS NOT NULL')]
    con.close()
    return '\n'.join(out)


# ---------------------------------------------------------------- worked examples (run at build time; check_query_layer.py runs them again)

def render(cols, rows, k):
    """How a result is printed in QUERY.md and AGENTS.md: a header, at most k lines, then the number of rows."""
    out = [' | '.join(cols)] + [' | '.join('NULL' if v is None else str(v) for v in r) for r in rows[:k]]
    n = len(rows)
    out.append(f'({n} row{"" if n == 1 else "s"}' + (f'; the first {k} shown)' if n > k else ')'))
    return '\n'.join(out)


def run_sql(db, sql):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    cur = con.execute(sql)
    rows = cur.fetchall()
    cols = [c[0] for c in cur.description]
    con.close()
    return cols, rows


def sql_block(db, sql, k):
    cols, rows = run_sql(db, sql)
    return f'```sql\n{sql}\n```\n```text\n{render(cols, rows, k)}\n```\n'


QUESTIONS = [
    ('How many documents, pages and rows are there?',
     "SELECT (SELECT count(*) FROM documents) AS documents,\n       (SELECT count(*) FROM pages) AS pages,\n       (SELECT count(*) FROM rows) AS rows;", 5, ''),
    ('What kinds of documents are they?',
     'SELECT type_on_usaid_gov, count(*) AS documents\nFROM documents\nGROUP BY type_on_usaid_gov\nORDER BY documents DESC, type_on_usaid_gov;', 8,
     'The type is the one usaid.gov lists.'),
    ('How many rows are there of each grade?',
     "SELECT grade, count(*) AS rows\nFROM rows\nGROUP BY grade\nORDER BY grade;", 5,
     'Grades in words: `A_funded` paid for, `B_done` done, `C_proposed` proposed, `D_discussed` discussed. Also in pandas below.'),
    ('What do the files say about Facebook or Meta?',
     "SELECT c.uid, c.title_on_usaid_gov, c.page, c.grade_in_words, c.quote\nFROM rows_fts JOIN rows_cited c ON c.uid = rows_fts.uid\nWHERE rows_fts MATCH '\"facebook\" OR \"meta\"'\nORDER BY c.doc_id, c.page, c.uid;", 3,
     'Full-text search over the rows (the search table\'s own name before MATCH; each word in double quotes); `rows_cited` adds the title, the address on usaid.gov and the grade in words.'),
    ('Which documents mention TikTok, on how many pages?',
     "SELECT pages_fts.doc_id, d.title_on_usaid_gov, count(DISTINCT pages_fts.page) AS pages\nFROM pages_fts JOIN documents d ON d.id = pages_fts.doc_id\nWHERE pages_fts MATCH '\"tiktok\"'\nGROUP BY pages_fts.doc_id\nORDER BY pages DESC, pages_fts.doc_id;", 5,
     'Searches the text of every page, so it also finds passages that are in no row.'),
    ('What do the files show about the Information Resilience Council?',
     "SELECT c.grade_in_words, count(*) AS rows, count(DISTINCT c.doc_id) AS documents\nFROM rows_fts JOIN rows_cited c ON c.uid = rows_fts.uid\nWHERE rows_fts MATCH '\"information resilience council\"'\nGROUP BY c.grade_in_words\nORDER BY rows DESC;", 5,
     'A phrase in double quotes inside the single-quoted search. The rows themselves: select `c.uid, c.title_on_usaid_gov, c.page, c.quote` instead. Rows count mentions, not programs.'),
    ('Which places have the most rows?',
     'SELECT country, count(*) AS rows\nFROM row_countries\nGROUP BY country\nORDER BY rows DESC, country\nLIMIT 10;', 10,
     'Places as the documents print them; a row can name several. `global` means the document says the work is global.'),
    ('What kinds of activity do the rows for Ukraine record?',
     "SELECT r.activity, count(*) AS rows\nFROM rows r JOIN row_countries c ON c.uid = r.uid\nWHERE c.country = 'Ukraine'\nGROUP BY r.activity\nORDER BY rows DESC, r.activity;", 8,
     'Meanings of the codes: `SELECT * FROM activity_codes;`.'),
    ('What amounts are printed for Serbia?',
     "SELECT r.uid, r.doc_id, r.page, r.amount_printed, r.what\nFROM rows r JOIN row_countries c ON c.uid = r.uid\nWHERE c.country = 'Serbia' AND r.amount_printed != ''\nORDER BY r.doc_id, r.page, r.uid;", 5,
     'Amounts exactly as printed. The same program appears in several documents, so these are not to be added up.'),
    ('Which proposals concern Kenya?',
     "SELECT r.uid, r.doc_id, r.page, r.what\nFROM rows r JOIN row_countries c ON c.uid = r.uid\nWHERE c.country = 'Kenya' AND r.grade = 'C_proposed'\nORDER BY r.doc_id, r.page, r.uid;", 3,
     'Proposals only: `grade = \'C_proposed\'`. Also in pandas below.'),
    ('What is document batch-2-002?',
     "SELECT id, title_on_usaid_gov, type_on_usaid_gov, pages, rows, what_the_document_is, address_on_usaid_gov\nFROM documents\nWHERE id = 'batch-2-002';", 5, ''),
    ('What are all the rows of one document?',
     "SELECT uid, page, grade, what\nFROM rows\nWHERE doc_id = 'batch-2-001'\nORDER BY page, uid;", 5, 'Also in pandas below.'),
    ('Which organisations do the rows name most often?',
     "SELECT counterpart, counterpart_type, count(*) AS rows\nFROM rows\nWHERE counterpart != ''\nGROUP BY counterpart, counterpart_type\nORDER BY rows DESC, counterpart\nLIMIT 10;", 10,
     'The organisation USAID funds, asks or works with in the row, as printed.'),
    ('Which award numbers do the documents print, and what does USAspending.gov say about them?',
     'SELECT award_id, recipient, start, "end", total_obligation_whole_award, rows_citing_it\nFROM awards\nORDER BY total_obligation_whole_award DESC, award_id;', 5,
     'Whole-award totals at USAspending.gov, not the amount of any one activity.'),
    ('What did USAID pay for or do with fact-checkers?',
     "SELECT uid, title_on_usaid_gov, page, grade_in_words, what\nFROM rows_cited\nWHERE activity = 'fact_checking' AND grade IN ('A_funded', 'B_done')\nORDER BY doc_id, page, uid;", 5, ''),
    ('Which documents mention Internews?',
     "SELECT pages_fts.doc_id, d.title_on_usaid_gov, count(DISTINCT pages_fts.page) AS pages\nFROM pages_fts JOIN documents d ON d.id = pages_fts.doc_id\nWHERE pages_fts MATCH '\"internews\"'\nGROUP BY pages_fts.doc_id\nORDER BY pages DESC, pages_fts.doc_id;", 5, ''),
    ('What does page 4 of batch-2-014 say?',
     "SELECT doc_id, page, source, substr(text, 1, 400) AS first_400_characters\nFROM pages\nWHERE doc_id = 'batch-2-014' AND page = 4;", 5,
     'The page text of a row\'s page, for context. `source` says whether the words are the text layer or an OCR reading.'),
    ('Where do the pages discuss media literacy? (full-text search with snippet())',
     "SELECT pages_fts.doc_id, pages_fts.page, snippet(pages_fts, 3, '[', ']', ' ... ', 12) AS passage\nFROM pages_fts\nWHERE pages_fts MATCH '\"media literacy\"'\nORDER BY rank\nLIMIT 5;", 5,
     '`snippet()` shows the words around each hit, the hit in brackets; `ORDER BY rank` puts the best matches first.'),
]

AGENT_EXAMPLES = [
    ('Search the rows for words', "SELECT c.uid, c.title_on_usaid_gov, c.page, c.grade_in_words, c.quote\nFROM rows_fts JOIN rows_cited c ON c.uid = rows_fts.uid\nWHERE rows_fts MATCH '\"youtube\"'\nORDER BY c.doc_id, c.page, c.uid;", 3),
    ('Rows for a place', "SELECT r.uid, r.doc_id, r.page, r.grade, r.what\nFROM rows r JOIN row_countries c ON c.uid = r.uid\nWHERE c.country = 'Georgia'\nORDER BY r.doc_id, r.page, r.uid;", 3),
    ('Rows by grade and kind of activity', "SELECT uid, title_on_usaid_gov, page, what\nFROM rows_cited\nWHERE grade = 'A_funded' AND activity = 'media_literacy'\nORDER BY doc_id, page, uid;", 3),
    ('The page behind a row', "SELECT p.doc_id, p.page, p.source, substr(p.text, 1, 300) AS start_of_page\nFROM rows r JOIN pages p ON p.doc_id = r.doc_id AND p.page = r.page\nWHERE r.uid = 'x1_02-218'\nORDER BY p.source;", 3),
    ('Search every page for words', "SELECT pages_fts.doc_id, pages_fts.page, snippet(pages_fts, 3, '[', ']', ' ... ', 10) AS passage\nFROM pages_fts\nWHERE pages_fts MATCH '\"information integrity\"'\nORDER BY rank\nLIMIT 3;", 3),
    ('One document and its rows', "SELECT d.id, d.title_on_usaid_gov, d.pages, d.address_on_usaid_gov, r.uid, r.page, r.grade\nFROM documents d JOIN rows r ON r.doc_id = d.id\nWHERE d.id = 'batch-2-002'\nORDER BY r.page, r.uid;", 3),
]

CLI_SQL = 'SELECT activity, count(*) FROM rows GROUP BY activity ORDER BY count(*) DESC, activity;'

PANDAS = [
    ('How many rows are there of each grade?', '''import pandas as pd
rows = pd.read_csv("rows.csv", keep_default_na=False)
for grade, n in rows["grade"].value_counts().sort_index().items():
    print(grade, n)'''),
    ('Which proposals concern Kenya?', '''import pandas as pd
rows = pd.read_csv("rows.csv", keep_default_na=False)
places = rows.assign(place=rows["country"].str.split(";")).explode("place")
places["place"] = places["place"].str.strip()
hits = places[(places["place"].str.lower() == "kenya") & (places["grade"] == "C_proposed")]
print(len(hits))
for r in hits.sort_values(["doc_id", "page", "uid"]).head(3).itertuples():
    print(r.uid, r.doc_id, r.page, r.what)'''),
    ('What are all the rows of one document?', '''import pandas as pd
rows = pd.read_csv("rows.csv", keep_default_na=False)
doc = rows[rows["doc_id"] == "batch-2-001"].sort_values(["page", "uid"])
print(len(doc))
for r in doc.head(3).itertuples():
    print(r.uid, r.page, r.grade, r.what)'''),
]


def pandas_expected(rows_csv):
    """What the three pandas examples print, computed with the csv module (check_query_layer.py runs pandas itself when it can)."""
    with open(rows_csv, newline='', encoding='utf-8') as f:
        rs = list(csv.DictReader(f))
    c = collections.Counter(r['grade'] for r in rs)
    out1 = '\n'.join(f'{g} {c[g]}' for g in sorted(c))
    hits = [r for r in rs for p in r['country'].split(';') if p.strip().lower() == 'kenya' and r['grade'] == 'C_proposed']
    hits.sort(key=lambda r: (r['doc_id'], int(r['page']), r['uid']))
    out2 = '\n'.join([str(len(hits))] + [f"{r['uid']} {r['doc_id']} {r['page']} {r['what']}" for r in hits[:3]])
    doc = sorted((r for r in rs if r['doc_id'] == 'batch-2-001'), key=lambda r: (int(r['page']), r['uid']))
    out3 = '\n'.join([str(len(doc))] + [f"{r['uid']} {r['page']} {r['grade']} {r['what']}" for r in doc[:3]])
    return [out1, out2, out3]


def python_example(db):
    code = '''import sqlite3
con = sqlite3.connect("usaid_files.sqlite")
print(con.execute("SELECT value FROM about WHERE key = 'version'").fetchone()[0])
for table, n in con.execute("SELECT 'documents', count(*) FROM documents UNION ALL SELECT 'rows', count(*) FROM rows UNION ALL SELECT 'pages', count(*) FROM pages"):
    print(table, n)'''
    _, v = run_sql(db, "SELECT value FROM about WHERE key = 'version'")
    _, t = run_sql(db, "SELECT 'documents', count(*) FROM documents UNION ALL SELECT 'rows', count(*) FROM rows UNION ALL SELECT 'pages', count(*) FROM pages")
    return code, '\n'.join([v[0][0]] + [f'{a} {b}' for a, b in t])


# ---------------------------------------------------------------- pages for a browsing chatbot

def link(frm, to):
    """A relative link from page `frm` to file `to` (both relative to the repository root), percent-encoded."""
    rel = posixpath.relpath(to, posixpath.dirname(frm) or '.')
    return urllib.parse.quote(rel, safe='/-._~')


def esc(s):
    return s.replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')


def cell(s):
    return ' '.join(str(s).split()).replace('|', '\\|')


def blockquote(s):
    """Every line prefixed '> ' (also blank ones), so that removing the prefix gives the text back byte for byte."""
    return '\n'.join('> ' + l for l in s.split('\n'))


def fold(s):
    """Lower case without accents (NFKD, combining marks dropped, casefold): the rule of the word index and of the place pages."""
    return ''.join(c for c in unicodedata.normalize('NFKD', s) if unicodedata.category(c) != 'Mn').casefold()


def words(s, n=MIN_WORD):
    """The words of a text for the word index: runs of letters and digits of the folded text (hyphens, apostrophes and every other
    sign separate words), at least n characters."""
    return [w for w in WORD_RE.findall(fold(s)) if len(w) >= n]


def top(rel, title, stamp):
    return f'# {title}\n\n{stamp}Raw address of this page: {RAW}{rel} (links below are relative to it).\n'


def paginate(rel, title, stamp, intro, part_head, items, label):
    """{path: text}: one page when it fits under PAGE_TARGET; else `rel` lists the parts `<stem>-1.md`, `<stem>-2.md`, ..."""
    whole = top(rel, title, stamp) + intro + part_head + ''.join(items)
    if len(whole.encode()) <= PAGE_TARGET:
        return {rel: whole}
    stem = rel[:-3]
    budget = PAGE_TARGET - len((top(rel, title, stamp) + part_head).encode()) - 600
    parts, cur, size = [], [], 0
    for it in items:
        b = len(it.encode())
        if cur and size + b > budget:
            parts.append(cur); cur, size = [], 0
        cur.append(it); size += b
    parts.append(cur)
    n = len(parts)
    names = [f'{stem}-{i}.md' for i in range(1, n + 1)]
    out = {rel: top(rel, title, stamp) + intro + f'This list is in {n} parts:\n' +
           ''.join(f'- [part {i}]({link(rel, names[i - 1])}): {label(p[0])} to {label(p[-1])} ({len(p)})\n' for i, p in enumerate(parts, 1))}
    for i, p in enumerate(parts, 1):
        nav = [f'[all parts]({link(names[i - 1], rel)})'] + ([f'[part {i - 1}]({link(names[i - 1], names[i - 2])})'] if i > 1 else []) + \
            ([f'[part {i + 1}]({link(names[i - 1], names[i])})'] if i < n else [])
        out[names[i - 1]] = top(names[i - 1], f'{title} (part {i} of {n})', stamp) + ' · '.join(nav) + '\n\n' + part_head + ''.join(p)
    return out


def plural(n, word):
    return f'{n} {word}' + ('' if n == 1 else 's')


def slug(s):
    """A place page's name: its words folded as in the word index, joined by '-'."""
    return '-'.join(WORD_RE.findall(fold(s)))[:60] or 'place'


QUOTE_NOTE = ('The quotation stands between quotation marks after `> `, word for word as in rows.jsonl (line breaks kept); a second quotation, '
              'where a row has one, follows with its page.')


def row_block(frm, r, title=None, extra=''):
    """One row on a card (title None) or on a list: uid, page, grade in words; the document (title, id linked to its card); what the row
    records; the exact quotation in quotation marks; the second quotation with its page."""
    b = f"### `{r['uid']}` · page {r['page']} · {GRADE_WORDS.get(r['grade'], r['grade'])}{extra}\n"
    if title is not None:
        b += f"Document: {title} ([{r['doc_id']}]({link(frm, 'index/doc/' + r['doc_id'] + '.md')}))\n"
    b += f"What: {' '.join(r['what'].split())}\n\n" + blockquote('"' + r['quote'] + '"') + '\n'
    if r.get('quote2'):
        b += f"\nSecond quotation (page {r.get('quote2_page') if r.get('quote2_page') not in ('', None) else 'not given'}):\n\n" + blockquote('"' + r['quote2'] + '"') + '\n'
    return b + '\n'


def browse_pages(I, stamp):
    docs = {d['id']: d for d in I['docs']}
    by_doc = collections.defaultdict(list)
    for r in I['rows']:
        by_doc[r['doc_id']].append(r)
    out = {}
    n_docs, n_rows = len(I['docs']), len(I['rows'])

    # INDEX.md
    head = '| id | title on usaid.gov | type | pages | rows | links |\n|---|---|---|---|---|---|\n'

    def orig(frm, d):
        if d['file_in_this_repository']:
            return f"[original]({link(frm, d['file_in_this_repository'])})"
        return f"[original on usaid.gov]({d['address_on_usaid_gov']})"

    def index_line(frm, d):
        return (f"| {d['id']} | {cell(d['title_on_usaid_gov'])} | {cell(d['type_on_usaid_gov'])} | {d['pages']} | {d['rows']} | "
                f"[card]({link(frm, 'index/doc/' + d['id'] + '.md')}) · [text]({link(frm, d['text_in_this_repository'])}) · {orig(frm, d)} |\n")
    intro = (f'All {n_docs} files of the USAID Files, by id. Each has a card (title, address on usaid.gov, every row with its page, grade and '
             f'exact quotation), its text (every page after a marker line `===== page N [source] =====`) and the file as posted.\n'
             f'Rows by place, with their quotations: [index/by_country.md](index/by_country.md); by kind of activity: [index/by_kind.md](index/by_kind.md). '
             f'Where a word or a name appears in the text of any page: [index/words.md](index/words.md). How to answer from these files: [llms.txt](llms.txt).\n\n')
    # INDEX.md and its parts INDEX-n.md sit in the same folder, so a table line's relative links are the same on every part
    out.update(paginate('INDEX.md', f'USAID Files: all {n_docs} documents', stamp, intro, head,
                        [index_line('INDEX.md', d) for d in I['docs']], lambda l: l.split(' | ')[0][2:]))

    # one card per document
    for d in I['docs']:
        rel = f"index/doc/{d['id']}.md"
        rs = sorted(by_doc[d['id']], key=lambda r: (r['page'], r['uid']))
        tb = I.get('text_bytes', {}).get(d['id'])
        info = (f"Document `{d['id']}` of the USAID Files (batch {d['batch']}). Type on usaid.gov: {d['type_on_usaid_gov']}. "
                f"Pages: {d['pages']} ({d['pages_with_text_layer']} with a text layer, {d['pages_read_by_ocr']} read by OCR).\n"
                f"What the document is: {d['what_the_document_is'] or '(not described)'}\n\n"
                f"- On usaid.gov: {d['address_on_usaid_gov']}\n"
                + (f"- The file as posted: [{esc(d['file_in_this_repository'])}]({link(rel, d['file_in_this_repository'])})\n" if d['file_in_this_repository']
                   else '- The file as posted: not in this repository (see usaid.gov above)\n')
                + f"- Text of every page: [{d['text_in_this_repository']}]({link(rel, d['text_in_this_repository'])})"
                + (f' ({tb / 1000:.0f} KB)' if tb else '') + '\n'
                f"- All documents: [INDEX.md]({link(rel, 'INDEX.md')}); how to answer: [llms.txt]({link(rel, 'llms.txt')})\n\n"
                f"## Rows ({len(rs)})\n"
                + ('Each row is one thing this document shows USAID (or a party it funds) doing, paying for, asking for or proposing; the grade says '
                   'how firmly the document shows it (paid for, done, proposed, discussed). ' + QUOTE_NOTE + '\n\n' if rs else 'This document has no rows.\n'))
        items = [row_block(rel, r) for r in rs]
        out.update(paginate(rel, d['title_on_usaid_gov'], stamp, info, '', items, lambda b: re.match(r'### `([^`]+)` · page (\d+)', b).expand(r'\1 (page \2)')))

    # by place
    groups = collections.defaultdict(list)
    for r in I['rows']:
        for p in places(r['country']):
            groups[slug(p)].append((p, r))
    lines = []
    for s in sorted(groups):
        spell = collections.Counter(p for p, _ in groups[s])
        main = sorted(spell, key=lambda x: (-spell[x], x))[0]
        rel = f'index/country/{s}.md'
        rs = sorted(groups[s], key=lambda x: (x[1]['doc_id'], x[1]['page'], x[1]['uid'], x[0]))
        g = collections.Counter(GRADE_WORDS.get(r['grade'], r['grade']) for _, r in rs)
        others = sorted(x for x in spell if x != main)
        intro = (f"{plural(len(rs), 'row')} name{'s' if len(rs) == 1 else ''} {main}" + (f" (also printed as: {', '.join(others)})" if others else '') +
                 f", in {plural(len({r['doc_id'] for _, r in rs}), 'document')}: " + ', '.join(f'{w} {g[w]}' for w in GRADE_WORDS.values() if g[w]) + '.\n'
                 f"A row's place is as the document prints it; a row can name several places. All places: [by_country.md]({link(rel, 'index/by_country.md')}).\n"
                 'Each row: id, page and grade; the document (title, and its id linked to its card); what the row records; its quotation. ' + QUOTE_NOTE + '\n\n')
        items = [row_block(rel, r, docs[r['doc_id']]['title_on_usaid_gov'], '' if p == main else f' · printed "{p}"') for p, r in rs]
        out.update(paginate(rel, f'Rows recorded for {main}', stamp, intro, '', items, lambda l: l.split('`')[1]))
        lines.append((main.casefold(), f"- [{esc(main)}]({link('index/by_country.md', rel)}): {plural(len(rs), 'row')}\n"))
    none = sum(1 for r in I['rows'] if not places(r['country']))
    out['index/by_country.md'] = (top('index/by_country.md', 'Rows by place', stamp) +
                                  f'Every place named in a row ({len(groups)} pages; spellings that differ only in case, accents, apostrophes or hyphens share a page), '
                                  f'with the number of rows. {none} of the {n_rows} rows name no place. Back to [INDEX.md](../INDEX.md).\n\n' +
                                  ''.join(l for _, l in sorted(lines)))

    # by kind of activity
    kinds = collections.defaultdict(list)
    for r in I['rows']:
        kinds[r['activity']].append(r)
    klines = []
    for k in sorted(kinds):
        rel = f'index/kind/{k}.md'
        rs = sorted(kinds[k], key=lambda r: (r['doc_id'], r['page'], r['uid']))
        g = collections.Counter(GRADE_WORDS.get(r['grade'], r['grade']) for r in rs)
        meaning = I['activity'].get(k, '')
        intro = (f"Meaning in the reading contract: {meaning or '(not listed)'}.\n\n{plural(len(rs), 'row')} in {plural(len({r['doc_id'] for r in rs}), 'document')}: " +
                 ', '.join(f'{w} {g[w]}' for w in GRADE_WORDS.values() if g[w]) + f". All kinds: [by_kind.md]({link(rel, 'index/by_kind.md')}).\n"
                 'Each row: id, page and grade; the document (title, and its id linked to its card); what the row records; its quotation. ' + QUOTE_NOTE + '\n\n')
        items = [row_block(rel, r, docs[r['doc_id']]['title_on_usaid_gov']) for r in rs]
        out.update(paginate(rel, f'Rows of kind `{k}`', stamp, intro, '', items, lambda l: l.split('`')[1]))
        klines.append(f"- [`{k}`]({link('index/by_kind.md', rel)}): {plural(len(rs), 'row')}. {meaning}\n")
    out['index/by_kind.md'] = (top('index/by_kind.md', 'Rows by kind of activity', stamp) +
                               f'Every row has one activity code from the reading contract (`method/contracts/COMMON_extract_v1.md`). '
                               f'Back to [INDEX.md](../INDEX.md).\n\n' + ''.join(klines))
    return out, len(groups), len(kinds)


# ---------------------------------------------------------------- word index (index/words.md, index/words/<prefix>.md)

def word_file(prefix):
    """The file of a prefix; names Windows refuses (con, nul, com1 ...) get a trailing underscore."""
    return f"index/words/{prefix}{'_' if prefix in WINDOWS_RESERVED else ''}.md"


def word_occurrences(I, n):
    occ = collections.defaultdict(set)
    for doc_id, page, _, text in I['pages']:
        for w in set(words(text, n)):
            occ[w].add((doc_id, page))
    return occ


def word_index(I, stamp, n):
    """{path: text} of the word index with words of at least n characters, the file of each word, and the word occurrences."""
    occ = word_occurrences(I, n)
    common = sorted(w for w in occ if len(occ[w]) > COMMON)
    listed = sorted(w for w in occ if len(occ[w]) <= COMMON)
    rule = (f'Words are the runs of letters and digits of the page text, in lower case and without accents (é is e); hyphens, apostrophes '
            f'and every other sign separate words (fact-checking is listed as fact and checking, USAID\'s as usaid); words of at least {n} '
            f'letters or digits are listed. A word on more than {COMMON} pages is named with its count, not listed. Each listed word gives '
            f'the number of pages and documents it is on, then every page it is on, grouped by document in document order: '
            f'`doc_id p. 28, 30, 31`, the doc_id linked to the document\'s card (which has the rows) and the page numbers as plain text. '
            f'A page read both from its text layer and by OCR counts once.')
    out, where = {}, {}

    def entry(w):
        pg = sorted(occ[w])
        by = collections.defaultdict(list)
        for d, p in pg:
            by[d].append(str(p))
        groups = '; '.join(f'[{d}](../doc/{d}.md) p. ' + ', '.join(ps) for d, ps in sorted(by.items()))
        return f"- {w}: {plural(len(pg), 'page')} in {plural(len(by), 'document')}: {groups}\n"

    def common_line(cs):
        return ('Too common to list (on more than ' + str(COMMON) + ' pages): ' + ', '.join(f'{w} ({len(occ[w])} pages)' for w in cs) + '.\n\n') if cs else ''

    def emit(prefix, ws, cs):
        rel = word_file(prefix)
        head = (top(rel, f'Words beginning with "{prefix}"', stamp) +
                f'A word of at least {n} letters or digits beginning with "{prefix}" that is neither listed nor named as too common to list here '
                f'(or in the files this page points to) does not appear in the text of any page. '
                f'How the words are made: [words.md]({link(rel, "index/words.md")}).\n\n')
        body = ''.join(entry(w) for w in ws)
        if len((head + common_line(cs) + body).encode()) <= PAGE_TARGET or all(len(w) <= len(prefix) for w in ws):
            out[rel] = head + common_line(cs) + body
            where.update({w: rel for w in ws + cs})
            return
        k = len(prefix) + 1
        here, here_c = [w for w in ws if len(w) < k], [w for w in cs if len(w) < k]
        kids, ckids = collections.defaultdict(list), collections.defaultdict(list)
        for w in ws:
            if len(w) >= k:
                kids[w[:k]].append(w)
        for w in cs:
            if len(w) >= k:
                ckids[w[:k]].append(w)
        subs = sorted(set(kids) | set(ckids))
        out[rel] = (head + f'These words are listed by their first {k} characters:\n' +
                    ''.join(f'- [{p}]({link(rel, word_file(p))}): {plural(len(kids[p]) + len(ckids[p]), "word")}\n' for p in subs) + '\n' +
                    common_line(here_c) + ''.join(entry(w) for w in here))
        where.update({w: rel for w in here + here_c})
        for p in subs:
            emit(p, kids[p], ckids[p])

    first, cfirst = collections.defaultdict(list), collections.defaultdict(list)
    for w in listed:
        first[w[:2]].append(w)
    for w in common:
        cfirst[w[:2]].append(w)
    pre = sorted(set(first) | set(cfirst))
    for p in pre:
        emit(p, first[p], cfirst[p])
    by_letter = collections.defaultdict(list)
    for p in pre:
        by_letter[p[0]].append(f'[{p}]({link("index/words.md", word_file(p))})')
    out['index/words.md'] = (top('index/words.md', 'Where each word of the page text appears', stamp) +
                             f'To find where a word or a name appears in the text of any page, open `index/words/<first two letters>.md` '
                             f'(for "Internews": index/words/in.md) and look the word up. If a word of at least {n} letters or digits is neither '
                             f'listed nor named as too common to list there (or in the files that page points to), it does not appear in the text '
                             f'of any page. Back to [INDEX.md](../INDEX.md).\n\n'
                             f'{rule}\n\n{plural(len(occ), "word")} in all: {len(listed)} listed in {plural(len(pre), "file")} by their first two '
                             f'characters, {len(common)} too common to list.\n\n## Files\n' +
                             ''.join(f'- {L}: ' + ' '.join(v) + '\n' for L, v in sorted(by_letter.items())) +
                             f'\n## Too common to list (on more than {COMMON} pages)\n' + ''.join(f'- {w}: {len(occ[w])} pages\n' for w in common))
    return out, where, occ


# ---------------------------------------------------------------- llms.txt, AGENTS.md, QUERY.md, README and FIELDS sections

def llms_txt(I, stamp_line, wi):
    n = len(I['docs'])
    w, f = wi['example'], wi['where'][wi['example']]
    pg = wi['occ'][w]
    chain = [word_file(w[:k]) for k in range(2, len(posixpath.basename(f)[:-3].rstrip('_')) + 1)]      # in.md -> int.md -> inte.md
    if chain[-1] != f:
        raise SystemExit(f'query layer: the word file of "{w}" is {f}, not the end of the chain {chain}')
    hop = '' if len(chain) == 1 else ' (it points on to ' + ', and that to '.join(f'{RAW}{c}' for c in chain[1:]) + ')'
    lim = limits_short(I).split('\n')
    return f'''# USAID Files: structured data

> The {n} files that usaid.gov posted as the "USAID Files" in November and December 2026, the text of every page, and {len(I['rows'])} rows: one for each thing a document shows USAID (or a party it funds) doing, paying for, asking for or proposing, with the exact quotation, the page and how firmly the document shows it.

{stamp_line}Version {I['version']}. Repository: {REPO}

Limits:
{lim[0][3:]}
{lim[1][3:]}
{lim[2][3:]}

Do not fetch rows.tsv, rows.jsonl, rows.csv or usaid_files.sqlite by web fetch: they are too large to read that way. Use the small pages below. To run SQL over everything, upload usaid_files.sqlite to a chatbot that runs code (README, "Ask a chatbot about these files").

## Where to go
- [INDEX.md]({RAW}INDEX.md): all {n} documents: id, title, type, pages, rows, and links to each document's card, text and original. Start here to find a document.
- [By country]({RAW}index/by_country.md): every place named in a row, each with a page listing its rows (document, page, grade, what, and the exact quotation).
- [By kind of activity]({RAW}index/by_kind.md): the activity codes with their meaning, each with a page listing its rows (with the exact quotations).
- [Words]({RAW}index/words.md): {WORDS_SENTENCE} {TOPIC_SENTENCES} Words are listed in lower case without accents; hyphens and apostrophes split words (fact-checking: look up fact and checking); words shorter than {wi['min']} letters or digits are not listed; a word on more than {COMMON} pages is named at the top of its file with its count. Example: for "Internews" open {RAW}{word_file(w[:2])}{hop} and find the line `- {w}:`: {plural(len(pg), 'page')} in {plural(len({d for d, _ in pg}), 'document')}, every page given, grouped by document with a link to the document's card.
- [A document's card]({RAW}index/doc/batch-2-001.md): put the document's id in place of batch-2-001: title, address on usaid.gov, and every row with its exact quotation, page and grade.
- [The text of a document's pages]({RAW}text/batch-2-001.txt): put the document's id in place of batch-2-001; every page follows a marker line `===== page N [source] =====`. Long documents give large files: read the card first, then the page you need.
- [QUERY.md]({RAW}QUERY.md): worked questions with their SQL and real results.
- [FIELDS.md]({RAW}FIELDS.md): what every field means. [README.md]({RAW}README.md): what the files are, how the rows were made and checked, all limits.

What this route cannot do: count over all rows (how many rows, documents or amounts there are in all, beyond the counts these pages print). For counts, upload usaid_files.sqlite to a chatbot that runs code (README, "Ask a chatbot about these files", way A).

## Rules for answers
When you browse, `rows` are the rows on the cards and lists above, `pages` the text files, the word index stands in for `rows_fts` and `pages_fts`, and `rows_cited` is the card of the row's document (it gives the title and the address on usaid.gov).

{HOW_TO_ANSWER.format(n=n)}
'''


def agents_md(I, db, stamp):
    code, out = python_example(db)
    ex = ''.join(f'### {i}. {t}\n{sql_block(db, s, k)}\n' for i, (t, s, k) in enumerate(AGENT_EXAMPLES, 1))
    lim = limits_short(I)
    return f'''# AGENTS.md: answering questions from this repository

{stamp}This repository holds the {len(I['docs'])} files that usaid.gov posted as the "USAID Files", the text of every page, and {len(I['rows'])} rows (one per thing a
document shows USAID, or a party it funds, doing, paying for, asking for or proposing). To answer a question, open
`usaid_files.sqlite` (everything in one SQLite file, built from the other files here) and follow the rules below.

## Open it
With Python (the `sqlite3` module is built in):
```python
{code}
```
```text
{out}
```
Or with the `sqlite3` program: `sqlite3 usaid_files.sqlite`. Full-text search needs SQLite's FTS5 (built into Python's sqlite3 on
most systems); without it, filter `rows` with `LIKE`.

## The schema in ten lines
```text
{TABLES_SHORT}
```

## Six example queries
Each result was produced by running the SQL on `usaid_files.sqlite` when this release was built: a header line, the first lines, the number of rows.

{ex}More worked questions: `QUERY.md`.

## Rules for answers
{answer_text(len(I['docs']))}

## Limits
{lim}
'''


def query_md(I, db, rows_csv, stamp):
    blocks = []
    for i, (q, sql, k, note) in enumerate(QUESTIONS, 1):
        blocks.append(f'## {i}. {q}\n' + (f'{note}\n' if note else '') + sql_block(db, sql, k))
    exp = pandas_expected(rows_csv)
    pandas = ''.join(f'### {t}\n```python\n{c}\n```\n```text\n{e}\n```\n' for (t, c), e in zip(PANDAS, exp))
    cols, rows = run_sql(db, CLI_SQL)
    cli = '\n'.join('|'.join('' if v is None else str(v) for v in r) for r in rows)
    return f'''# Worked questions

{stamp}Each question has its SQL and the first lines of the real result, produced by running the SQL on `usaid_files.sqlite` when this
release was built (`method/scripts/check_query_layer.py` runs every one again and compares). A result shows a header line, at most
a few lines, and the number of rows. Places are as the documents print them; `row_countries.country` compares without regard to case.
Rules for answers: `SELECT value FROM about WHERE key = 'how_to_answer';` (also in `llms.txt` and `AGENTS.md`).

{chr(10).join(blocks)}
## The same three questions in pandas, on rows.csv
Run in the repository's folder. `keep_default_na=False` keeps empty cells as empty text. (rows.csv is rows.tsv as CSV: white space inside
a cell is collapsed to single spaces.)

{pandas}
## With the sqlite3 program
```sh
sqlite3 usaid_files.sqlite "{CLI_SQL}"
```
```text
{cli}
```
'''


def readme_section(I, sizes):
    big = sizes['usaid_files.sqlite']
    mb = lambda b: f'{b / 1e6:.0f} MB'
    which = (f"Claude takes files up to 30 MB: upload `usaid_files_rows_only.sqlite` ({mb(sizes['usaid_files_rows_only.sqlite'])}; everything but the page text) "
             f"there, and `usaid_files.sqlite` ({mb(big)}) to ChatGPT or Gemini.") if 'usaid_files_rows_only.sqlite' in sizes else \
        f'It is {mb(big)}; a chatbot that will not take a file of that size can use way B or C.'      # no record of the chatbots' upload limits (README check of 2026-12-08)
    asks = '\n'.join(f'{i}. {q}' for i, q in enumerate(THINGS_TO_ASK, 1))
    no_place = sum(1 for r in I['rows'] if not places(r['country']))
    return f'''## Ask a chatbot about these files
Three ways, each one copy-paste. In every way the chatbot is told to answer only from these files and to cite document, page and
exact quotation (the rules are at the end of this section).

### A. Upload one file to a chatbot that can run code (ChatGPT, Claude, Gemini)
1. Download `usaid_files.sqlite`: {RAW}usaid_files.sqlite (or open it on GitHub and press "Download raw file"). {which}
2. Upload it in a new chat.
3. Paste this, with your question in place of `<your question>`:
```text
{PROMPT_A}
```
4. If the chatbot's first query fails, tell it: 'read the How to query block again and use those query forms.'

### B. Give one address to a chatbot that can open web pages
1. Paste this, with your question in place of `<your question>`:
```text
{PROMPT_B}
```
2. The chatbot reads `llms.txt`, then the small pages it points to: `INDEX.md` (every document), `index/by_kind.md` (every row with
   its exact quotation, by kind of activity) and `index/by_country.md` (the {len(I['rows']) - no_place} rows that name a place, by place; the
   {no_place} rows that name none are on no place list), one card per document, and the word
   index `index/words.md` (where any word or name appears in the text of any page, or that it appears nowhere). This route cannot
   count over all rows (how many rows, documents or amounts there are in all): for counts, use way A.
   {TOPIC_SENTENCES}

### C. Point a coding agent at a clone (Claude Code, Codex, Cursor)
1. Paste this into the agent, with your question in place of `<your question>`:
```text
{PROMPT_C}
```
2. `AGENTS.md` tells the agent how to open the database, gives the schema and example queries, and repeats the rules; `QUERY.md`
   has {len(QUESTIONS)} worked questions with their SQL and real results.

### Things to ask
{asks}

### Rules for answers
The prompts make the chatbot read these rules; they are stored in the database (`about`, key `how_to_answer`) and repeated in
`llms.txt` and `AGENTS.md`:

{HOW_TO_ANSWER.format(n=len(I['docs']))}

'''


def readme_table(I, sizes, n_pages_files, n_places, n_kinds, wi):
    mb = lambda b: f'{b / 1e6:.0f} MB'
    t = (f"| `usaid_files.sqlite` | everything above in one SQLite file with full-text search: documents, rows, the places of each row, the text of every page, awards, rows kept off; view `rows_cited` (see \"Ask a chatbot about these files\") | {mb(sizes['usaid_files.sqlite'])} |\n")
    if 'usaid_files_rows_only.sqlite' in sizes:
        t += f"| `usaid_files_rows_only.sqlite` | the same without the page text, for chatbots that take files up to 30 MB | {mb(sizes['usaid_files_rows_only.sqlite'])} |\n"
    t += (f"| `rows.csv`, `documents.csv` | `rows.tsv` and `documents.tsv` as CSV (UTF-8, opens in a spreadsheet) | {len(I['rows'])} rows, {len(I['docs'])} files |\n"
          f"| `schema.sql` | the CREATE statements of the SQLite file, with a comment on every column | |\n"
          f"| `INDEX.md`, `index/` | pages a browsing chatbot can fetch: every document with links, one card per document with all its rows, rows by place and by kind of activity with their quotations | {n_pages_files} files: {len(I['docs'])} cards, {n_places} places, {n_kinds} kinds |\n"
          f"| `index/words.md`, `index/words/` | every word of the page text (at least {wi['min']} letters or digits) with the pages it is on: where a word or a name appears, or that it appears nowhere | {plural(wi['files'], 'file')}, {wi['bytes'] / 1e6:.1f} MB |\n"
          f"| `llms.txt` | where a chatbot that browses starts | |\n"
          f"| `AGENTS.md` | how a coding agent answers from a clone | |\n"
          f"| `QUERY.md` | worked questions with their SQL and real results | {len(QUESTIONS)} questions |\n"
          f"| `view/index.html` | a browser page, opened with `python3 -m http.server` from the repository root: sorts the rows by activity then evidence grade, filters by place, and lays the 34 awards matched to USAspending.gov on their own start and end dates with each award's own obligated and paid-out totals, a USAspending link, and its citing rows; filters are kept in the page's URL so a view can be shared | 1 file |\n")
    return t


def fields_section(I):
    def tab(cols):
        return '| column | type | content |\n|---|---|---|\n' + ''.join(f'| `{c}` | {t.split()[0]} | {cell(n)} |\n' for c, t, n in cols)
    st = schema(I)
    out = ['## usaid_files.sqlite\nThe files above in one SQLite file (`schema.sql` gives every CREATE statement with these notes as comments). '
           'Built from the files of this repository and nothing else.\n']
    for s in st:
        m = re.match(r'CREATE TABLE (\w+) \(\n(.*)\n\)$', s, re.S)
        if not m:
            continue
        cols = re.findall(r'  -- (.*)\n  (\w+) (\w+)', m.group(2))
        out.append(f'### {m.group(1)}\n' + tab([(c, t, n) for n, c, t in cols]))
    out.append('### rows_fts, pages_fts\nFull-text search (SQLite FTS5, words reduced to their stem, so `platform` also finds `platforms`): '
               '`rows_fts` over `what`, `quote`, `quote2`, `counterpart`, `usaid_unit` and `country` of `rows` (joined back by `uid`); `pages_fts` over the `text` '
               'of `pages` (joined back by `doc_id` and `page`). Example: `SELECT uid FROM rows_fts WHERE rows_fts MATCH \'"information resilience council"\'`.\n')
    out.append('### rows_cited (view)\nEach row with its document\'s `title_on_usaid_gov`, `address_on_usaid_gov` and `type_on_usaid_gov` (the same names as '
               'in `documents`) and `grade_in_words` (paid for, done, proposed, discussed), besides the row\'s own fields. Columns: ' +
               ', '.join(f'`{n}`' for _, n in VIEW_COLS) + '.\n')
    out.append('### How to query this database\nThe block stored after the six rules in `about.how_to_answer` (also in `AGENTS.md` and `schema.sql`):\n\n```text\n' +
               how_to_query() + '\n```\n')
    return '\n'.join(out)


# ---------------------------------------------------------------- the build

def build(src, out, want=lambda rel: True):
    """Generate the query layer from the data part in `src` into `out` (the same folder in a release build). Returns the files written
    as (path, kind), the README section and table lines, the FIELDS section, and a one-line summary."""
    I = read_inputs(src)
    stamp = '> **DRAFT build, not for publication.**\n\n' if 'draft' in I['version'] else ''
    files, sizes = [], {}

    def write(rel, text, kind):
        if not want(rel):
            return
        p = f'{out}/{rel}'
        if os.path.exists(p) or rel in dict(files):
            raise SystemExit(f'query layer: {rel} written twice or already in {out}; nothing is overwritten')
        os.makedirs(os.path.dirname(p) or out, exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
        files.append((rel, kind))
    os.makedirs(out, exist_ok=True)
    db = f'{out}/usaid_files.sqlite'
    if want('usaid_files.sqlite'):
        make_db(db, I)
        files.append(('usaid_files.sqlite', 'sqlite')); sizes['usaid_files.sqlite'] = os.path.getsize(db)
        if sizes['usaid_files.sqlite'] > SQLITE_SPLIT and want('usaid_files_rows_only.sqlite'):
            make_db(f'{out}/usaid_files_rows_only.sqlite', I, with_pages=False)
            files.append(('usaid_files_rows_only.sqlite', 'sqlite')); sizes['usaid_files_rows_only.sqlite'] = os.path.getsize(f'{out}/usaid_files_rows_only.sqlite')
    for name in ('rows', 'documents'):
        with open(f'{src}/{name}.tsv', newline='', encoding='utf-8') as f:
            t = list(csv.reader(f, delimiter='\t'))
        if want(f'{name}.csv'):
            if os.path.exists(f'{out}/{name}.csv'):
                raise SystemExit(f'query layer: {name}.csv already in {out}; nothing is overwritten')
            with open(f'{out}/{name}.csv', 'w', newline='', encoding='utf-8') as f:
                csv.writer(f, lineterminator='\r\n').writerows(t)
            files.append((f'{name}.csv', 'data'))
    write('schema.sql', '-- usaid_files.sqlite: every CREATE statement, a comment line before each column (notes as in FIELDS.md)\n--\n' +
          ''.join('-- ' + l + '\n' for l in how_to_query().split('\n')) + '\n' + ''.join(s + ';\n\n' for s in schema(I)), 'internal')
    pages, n_places, n_kinds = browse_pages(I, stamp)
    for rel in sorted(pages):
        write(rel, pages[rel], 'data')
    n = MIN_WORD
    wpages, where, occ = word_index(I, stamp, n)
    if sum(len(t.encode()) for t in wpages.values()) > WORD_INDEX_MAX:      # over 12 MB: words of 4 characters or more (round 2 brief)
        n = MIN_WORD + 1
        wpages, where, occ = word_index(I, stamp, n)
    for rel in sorted(wpages):
        write(rel, wpages[rel], 'data')
    deep = max(len(posixpath.basename(r)[:-3].rstrip('_')) for r in wpages if r.startswith('index/words/'))
    if deep != MAX_PREFIX:      # WORDS_SENTENCE (fixed) says a two-letter file points on by three letters and, for some words, four
        raise SystemExit(f'query layer: the word index splits down to {deep} first letters; WORDS_SENTENCE says {MAX_PREFIX}')
    if n != WORDS_MIN:          # WORDS_SENTENCE (fixed) says words of 3 or more letters or digits are listed
        raise SystemExit(f'query layer: the word index lists words of {n} or more characters; WORDS_SENTENCE says {WORDS_MIN}')
    wsizes = {r: len(t.encode()) for r, t in wpages.items()}
    wi = {'min': n, 'where': where, 'occ': occ, 'example': 'internews' if 'internews' in where else sorted(where)[0],
          'files': len(wpages), 'bytes': sum(wsizes.values()), 'largest': max(wsizes, key=lambda r: (wsizes[r], r))}
    write('llms.txt', llms_txt(I, 'DRAFT build, not for publication. ' if stamp else '', wi), 'internal')
    write('AGENTS.md', agents_md(I, db, stamp), 'data')
    write('QUERY.md', query_md(I, db, f'{out}/rows.csv', stamp), 'data')
    page_files = [r for r, _ in files if r.endswith('.md') or r == 'llms.txt']
    biggest = max(page_files, key=lambda r: os.path.getsize(f'{out}/{r}'))
    info = (f"query layer: {len(files)} files; usaid_files.sqlite {sizes.get('usaid_files.sqlite', 0)} bytes"
            + (f"; usaid_files_rows_only.sqlite {sizes['usaid_files_rows_only.sqlite']} bytes" if 'usaid_files_rows_only.sqlite' in sizes else '')
            + f'; pages for browsing {len(pages)}; largest generated page {biggest} {os.path.getsize(f"{out}/{biggest}")} bytes'
            + f"; word index: words of at least {n} characters, {wi['files']} files, {wi['bytes']} bytes, largest {wi['largest']} {wsizes[wi['largest']]} bytes")
    return {'files': files, 'readme_section': readme_section(I, sizes), 'readme_table': readme_table(I, sizes, len(pages), n_places, n_kinds, wi),
            'fields_section': fields_section(I), 'info': info, 'sizes': sizes}


def patch_readme(text, section_md, table_md):
    """The data part's README with the query section as its first section and the new files at the end of "What is here"."""
    i = text.index('## What is here\n')
    text = text[:i] + section_md + text[i:]
    j = text.index('\n\n', text.index('## What is here\n'))
    return text[:j + 1] + table_md + text[j + 1:]
