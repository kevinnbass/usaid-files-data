# USAID Files: structured data

The 459 files that usaid.gov posted as the "USAID Files", in two releases: batch 1 (248 files; first captured by the Internet
Archive on 2026-11-25) and batch 2 (211 files; first captured on 2026-12-03). This repository holds the files as posted
(456 of the 459; the 3 videos are listed with their address and SHA-256, not copied: Limits, 4),
proof that each copy is what usaid.gov served, the text of every page (on 11 pages without the words inside an embedded
image: see "How the rows were made and checked", 1), and one row for each thing the readers found a document to show USAID (or a party
it funds) doing, paying for, asking for or proposing, with the exact words and the page. It holds no judgment of the activities.

Version v1.2. Compiled by Kevin Bass (@kevinnbass). Corrections are welcome as issues: name the row (`uid`) and the page.
One analysis built on these rows; not needed to use them: https://github.com/kevinnbass/usaid-files-analysis

## Ask a chatbot about these files
Three ways, each one copy-paste. In every way the chatbot is told to answer only from these files and to cite document, page and
exact quotation (the rules are at the end of this section).

### A. Upload one file to a chatbot that can run code (ChatGPT, Claude, Gemini)
1. Download `usaid_files.sqlite`: https://raw.githubusercontent.com/kevinnbass/usaid-files-data/main/usaid_files.sqlite (or open it on GitHub and press "Download raw file"). It is 19 MB; a chatbot that will not take a file of that size can use way B or C.
2. Upload it in a new chat.
3. Paste this, with your question in place of `<your question>`:
```text
I uploaded usaid_files.sqlite (from github.com/kevinnbass/usaid-files-data). Open it, run SELECT value FROM about WHERE key='how_to_answer'; and follow those rules exactly. My question: <your question>
```
4. If the chatbot's first query fails, tell it: 'read the How to query block again and use those query forms.'

### B. Give one address to a chatbot that can open web pages
1. Paste this, with your question in place of `<your question>`:
```text
Read https://raw.githubusercontent.com/kevinnbass/usaid-files-data/main/llms.txt and follow it to answer from the USAID Files, citing document, page and exact quotation. My question: <your question>
```
2. The chatbot reads `llms.txt`, then the small pages it points to: `INDEX.md` (every document), `index/by_kind.md` (every row with
   its exact quotation, by kind of activity) and `index/by_country.md` (the 2146 rows that name a place, by place; the
   2345 rows that name none are on no place list), one card per document, and the word
   index `index/words.md` (where any word or name appears in the text of any page, or that it appears nowhere). This route cannot
   count over all rows (how many rows, documents or amounts there are in all): for counts, use way A.
   For a topic rather than a single word (for example polling about USAID's reputation), open the list of the kind of activity that fits (index/by_kind.md): its pages give every row with its exact quotation. Or look up two or three words of the topic in the word index and open the cards of the documents that have them all.

### C. Point a coding agent at a clone (Claude Code, Codex, Cursor)
1. Paste this into the agent, with your question in place of `<your question>`:
```text
Clone https://github.com/kevinnbass/usaid-files-data, read AGENTS.md, and answer from usaid_files.sqlite, citing document, page and exact quotation. My question: <your question>
```
2. `AGENTS.md` tells the agent how to open the database, gives the schema and example queries, and repeats the rules; `QUERY.md`
   has 18 worked questions with their SQL and real results.

### Things to ask
1. What do the files say about Facebook or Meta? Quote each passage with its document and page.
2. What did USAID pay for in Ukraine, according to these files?
3. Which documents mention TikTok, and what do they say?
4. What do the files show about the Information Resilience Council?
5. What amounts of money are printed for work in Serbia? List each with its document and page; do not add them up.
6. Which proposals (not things done) concern Kenya?
7. Which organisations does USAID fund or work with most often in these files?
8. Summarise document batch-2-001: what it is, and every row with its page and quotation.

### Rules for answers
The prompts make the chatbot read these rules; they are stored in the database (`about`, key `how_to_answer`) and repeated in
`llms.txt` and `AGENTS.md`:

You are answering from the USAID Files database: the 459 files that usaid.gov posted as the "USAID Files" in November and December 2026, with the text of every page and one row for each thing a document shows USAID (or a party it funds) doing, paying for, asking for or proposing.
1. Answer only from this database. If it has nothing on the question, say so. Do not fill gaps from memory.
2. Search `rows` first (full-text search `rows_fts`, or filter by `row_countries.country`, `grade`, `activity`), then read the page in `pages` for context. For a word or name that may not be in any row, search `pages_fts`.
3. Quote the `quote` exactly and cite every claim: the document's title, the page, the row's `uid`, and the document's address on usaid.gov (view `rows_cited`).
4. Say how firmly the document shows it, from `grade`: paid for (the document shows USAID funding or presents the work as USAID's own program), done (shown done or under way, no funding shown), proposed (a plan, draft, recommendation or funding request), discussed (raised or briefed, no USAID action shown). Never describe a proposal as something that happened.
5. A row says what one document shows. The same program appears in many documents, so a count of rows is not a count of programs; do not add up amounts.
6. The administration chose which files to post. Nothing here is a share of USAID's work or budget, and the rows are not a complete list of what the documents contain.

## What is here
| path | what | size |
|---|---|---|
| `documents.tsv` | one line per file: title and type as usaid.gov lists it, address on usaid.gov, SHA-256, how the copy was proven, pages, what the document is, rows | 459 files |
| `originals/` | the files as posted | 456 files, 251 MB |
| `text/<id>.txt` | the text of every page, with a marker line before each page saying where the words came from; a page read two ways has two texts, each after its own marker (and two lines in the SQLite table `pages`) | 3831 page texts of 3315 distinct pages (516 pages with two texts: OCR of page image and text layer): 2780 text layer, 1021 OCR of page image, 17 machine transcript of video segment, 13 spreadsheet sheet |
| `rows.jsonl`, `rows.tsv` | one row per thing a document shows: exact quotation, page, who, with whom, where, kind of activity, evidence grade, how the row was settled | 4491 rows |
| `rows_excluded.jsonl` | rows kept off the table, with how they were settled | 53 rows |
| `awards/` | award numbers the documents print, with the award's record at USAspending.gov (whole-award totals) | |
| `proof/` | how each copy was shown to be what usaid.gov served | |
| `method/` | the written contracts the readers worked under, which model did each stage, and the scripts and check tables about copies, text and rows | |
| `FIELDS.md` | every column explained | |
| `CHANGES.md` | what changed between releases | |
| `usaid_files.sqlite` | everything above in one SQLite file with full-text search: documents, rows, the places of each row, the text of every page, awards, rows kept off; view `rows_cited` (see "Ask a chatbot about these files") | 19 MB |
| `rows.csv`, `documents.csv` | `rows.tsv` and `documents.tsv` as CSV (UTF-8, opens in a spreadsheet) | 4491 rows, 459 files |
| `schema.sql` | the CREATE statements of the SQLite file, with a comment on every column | |
| `INDEX.md`, `index/` | pages a browsing chatbot can fetch: every document with links, one card per document with all its rows, rows by place and by kind of activity with their quotations | 722 files: 459 cards, 207 places, 18 kinds |
| `index/words.md`, `index/words/` | every word of the page text (at least 3 letters or digits) with the pages it is on: where a word or a name appears, or that it appears nowhere | 1569 files, 10.7 MB |
| `llms.txt` | where a chatbot that browses starts | |
| `AGENTS.md` | how a coding agent answers from a clone | |
| `QUERY.md` | worked questions with their SQL and real results | 18 questions |
| `view/index.html` | a browser page, opened with `python3 -m http.server` from the repository root: sorts the rows by activity then evidence grade, filters by place, and lays the 34 awards matched to USAspending.gov on their own start and end dates with each award's own obligated and paid-out totals, a USAspending link, and its citing rows; filters are kept in the page's URL so a view can be shared | 1 file |

## How each copy was proven
usaid.gov refuses scripted downloads, so the bytes came from public mirrors and were accepted only on proof: 456 files are identical to the
copy the Internet Archive captured from usaid.gov (or to the member of USAID's own ZIP it captured), and 3 carry in their file name the
first digits of their own SHA-256, which match. `proof/verification.tsv` has every check.

## What a row is
One thing a document shows USAID, or a party it says USAID funds, doing, paying for, asking for or proposing, with words copied exactly
from one page. Each row has an evidence grade: **paid for** (the document shows USAID funding: an award, an amount, a purchase, a named
grantee, or it presents the work as USAID's own program), **done** (staff shown doing it, or reported as done or under way, no funding
shown), **proposed** (a plan, draft, recommendation or funding request), **discussed** (raised or briefed, no USAID action shown).

## How the rows were made and checked
1. Text layers were extracted; scanned and image pages were read by OCR and the videos machine-transcribed (model: `gemini-3.8-flash`). On 11 pages with a text layer the OCR service declined the embedded image; a reader read those images from the pages instead and wrote 0 rows from them (`method/checks/image_pages_read.tsv`: words in 11 of the 11 images). That reading is not in `text/`: there those pages carry their text layer only, without the words inside the image.
2. A reader (model: `claude-opus-5-5`, the model of every later reading lane as well) read every document under a written contract and wrote the rows (3990 rows). A script re-found every quotation, word for word, on its page. `method/models.tsv` names the model of every stage: the reading lanes, the OCR and transcript model of step 1, and the compiler's own session (`claude-fable-5-2`; named `supervisor` in the tables), which settled the rows whose `settled_by` is `supervisor`.
3. A second, independent reader checked every row against its page and read every page again for what was missed (520 rows added, of which 468 stood after the referee of step 4). It worked on files into which faults had been planted; it was told that some rows had been altered on purpose, not which. The first audit caught 254 of 257 planted faults; the 3 lanes that had not caught every plant were run again, and the re-runs caught 16 of 16 (the key and the score are in the analysis repository: Limits, 7).
4. Disputed rows, and every row the second reader added, went to a referee, a third reader, which caught 98 of 100 planted items (the key and the score are in the analysis repository: Limits, 7).
5. A later third reading of every page added 33 rows, each accepted by its two auditors or, where they differed, by the supervisor after reading the page.
6. Every quotation, first or second, of a row that carries a test mark (see Limits, 2) whose words stand on their page only in the OCR text was compared with the page image: 128 quotations, 98 first and 30 second (the words compared after Unicode NFKC normalisation, with typographic quotation marks and dashes made plain and white space collapsed). In all 134 comparisons were made: the 128, 1 more of a quotation of a row later kept off the table, 4 more of quotations whose words also stand in the text layer, and 1 made twice; 134 of them were exact, and 30 were of second quotations. The check tables name the tests, so they are in the analysis repository (`method/checks/ocr_quote_checks*.tsv`).

## Limits
1. The administration chose which files to post. Nothing here is a share of USAID's work or budget, and nothing here shows what was not posted.
2. The rows were written by AI readers (models in `method/models.tsv`) under a contract that also asked them to mark six tests, defined in the contracts (`method/contracts/`). Those marks are not in this repository.
3. The rows are not a complete list of everything the documents show. The only measured miss rate concerns passages that meet a test: to measure what the third reading still misses, known passages were hidden from its reader lanes, 139 times in all (128 distinct passages, 11 of them hidden from two lanes), and the lanes found 110 of the 139 again by the same passage under the same test (the key and the score are in the analysis repository: Limits, 7). How many other passages were missed was never measured.
4. The 3 videos are left out by size; they are listed in `documents.tsv` with address and SHA-256: `information-disorder-and-its-threat-to-democracy-2022-01-05-at-10-00-gmt-8-87b4a4fb90f9.mp4` (87b4a4fb90f9deb3...); `usaid-only-the-other-epidemic-disinformation-webinar-session-1-79a6af8d07be.mp4` (79a6af8d07be7ac8...); `the-other-epidemic-disinformation-webinar-session-2-sanitized-8a13349effc2.mp4` (8a13349effc2c85f...).
5. Grades say what one document shows, not whether something happened: a draft or proposal is graded *proposed* even where another document shows it was done.
6. Struck-through text. A document can show words struck through (a deletion in a tracked-changes draft, or a marking struck at release). On the 1021 pages read by OCR such words are marked `~~...~~` in `text/`. On the 2780 pages with a text layer, every row was checked for quoting them by the lines drawn on the page: a near-horizontal thin line across the middle of a word counts as a strike. It cannot see a deletion shown only by colour, a strike drawn as a character, or a stroke over less than 60 percent of a word's width (such a word is not counted as struck), and it takes a line that meets table rules at both ends for a rule; struck text on a page image that the OCR did not mark would not be seen either. 3100 struck words were found in 87 documents; 23 quotations of 22 rows contain one (17 of them a struck "SBU" marking). 246 quotations could not be placed as a word sequence on their page; the 40 of them on pages with struck words were looked at by their words only. Rows resting on struck words were corrected (1 kept off the table, 1 changed); the others stand, each with its decision in `method/checks/struck_text_hits.tsv`; `method/checks/struck_text_docs.tsv` gives the check of every document.
7. The keys and scores of the planted faults of the first audit and its re-run and of the referee, and of the passages hidden from the third reading, are in the analysis repository's `method/keys/` (they name tests, so they are not here), with the command that recounts each count stated here (`method/keys/README.md` there); the lane folders (the copies given to the readers, their findings and decisions) and the readers' own reports are kept by the author outside the two repositories.

## Licence
Original documents: U.S. government documents as posted on usaid.gov. Works of the U.S. government are not subject to copyright in the United States; material from other parties inside them remains theirs.
Tables and text made here: CC BY 4.0. Scripts: MIT. Full terms: `LICENSE.md`.

