# redact-au

Local de-identification of free text. Text in; redacted text and a list of spans (offsets, detector, label,
placeholder, score) out. Give it the names of the person a text is about (`client`) and its author (`author`) to
improve name detection; both are optional.

Everything runs on this machine. No text is sent anywhere.

## Scope

This package is **stage 1 only**: the v1 rule engine (`redact_au.v1`: regexes, name list, spaCy `en_core_web_lg`
PERSON/GPE/LOC/FAC, role words such as `[DAUGHTER]`) plus 34 Australian identifier patterns with checksum validators
(`redact_au.au_patterns`). Merge priority: the text's own client/author names (`[CLIENT]`, `[STAFF]`) > Australian patterns >
the rest of v1. A lower-priority span that overlaps a higher one is cut back, not dropped.

A second stage, using a local model, is planned and is not part of this package yet.

All rules, labels and merge settings are in `src/redact_au/recipes/default.json`, with the reasons for each decision.

## What stage 1 catches

When two detections overlap, the higher row wins: own names > Australian patterns > everything else. The examples below are
invented.

### 1. Names

| What | Placeholder | Matched how |
|---|---|---|
| The note's own client (`client=`) | `[CLIENT]` | Full name, first + last, and each name part. Unusual parts match in any case ("jane"); parts that are also ordinary words (Will, Rose) only in Title or UPPER case. Client parts of 2+ letters. |
| The note's own author (`author=`) | `[STAFF]` | As for the client; name parts of 3+ letters. |
| Initials of the client / author | `[CLIENT]` / `[STAFF]` | `KD`, `K.D.`, `K. D.`, `K Doe`, `K. Doe`, `Doe K`, `Doe, K`; all initials too for 3-part names (`MAK`). Upper case only. Not when the initials spell an abbreviation on the recipe's `row_initials.exclude` list (`PT`, `RN`, `BP`, `WA` ...): that list is a starting set to review for each use. |
| Anyone on the staff list (`staff=`) | `[STAFF]` | Full name or unusual name part, capitalised only. |
| Anyone on the client list (`clients=`) | role placeholder, else `[PERSON]` | Full name or unusual name part, capitalised only. |
| Other people spaCy recognises (PERSON) | role placeholder, else `[PERSON]` | Capitalised only. |

A name part is *unusual* if it has 3+ letters, appears fewer than 20 times in lowercase in the corpus, and is not a stop word
or role word. Honorifics (Mr, Mrs, Ms, Miss, Mx, Dr, Prof, Sr, Jr) are not name parts.

**Role placeholders.** For a list or spaCy name, a role word in the 3 words before it decides the placeholder
("her daughter Priya" → "her daughter [DAUGHTER]"):

| Placeholder | Role words |
|---|---|
| `[DAUGHTER]` | daughter |
| `[SON]` | son |
| `[SPOUSE]` | wife, husband, partner, spouse |
| `[FAMILY_MEMBER]` | sister, brother, mother, father, mum, dad, niece, nephew, grandson, granddaughter, grandchild, aunt, uncle, cousin |
| `[FRIEND]` | friend |
| `[NEIGHBOUR]` | neighbour, neighbor |
| `[DOCTOR]` | dr, doctor, gp |
| `[NURSE]` | nurse, rn, en |
| `[STAFF]` | carer, cw, sw, coordinator, manager |
| `[CLINICIAN]` | physio, ot, podiatrist, pharmacist |

### 2. Australian identifiers (`au_patterns/au_id_patterns.json`, 34 patterns)

*Checksum* means the number must pass the official check-digit rule. *Label* means it is only redacted right after a label
such as "NDIS no." or "MRN:".

| Identifier | Placeholder | Rule |
|---|---|---|
| Medicare card | `[MEDICARE]` | 10–11 digits, first digit 2–6, checksum |
| Individual Healthcare Identifier (IHI) | `[IHI]` | 16 digits starting 800360, checksum |
| HPI-I (provider, individual) | `[HPI-I]` | 16 digits starting 800361, checksum |
| HPI-O (provider, organisation) | `[HPI-O]` | 16 digits starting 800362, checksum |
| My Aged Care ID | `[IDENTIFIER]` | AC + 8 digits |
| Centrelink CRN / Pensioner Concession / Health Care Card | `[IDENTIFIER]` | 9 digits + 1 letter |
| Ahpra registration | `[IDENTIFIER]` | 3 letters + 10 digits (e.g. NMW…) |
| Medicare provider number | `[IDENTIFIER]` | 6 digits + location character + check letter, checksum |
| ABN | `[IDENTIFIER]` | 11 digits, checksum |
| TFN | `[IDENTIFIER]` | 8–9 digits, checksum, **and** label (a random 9-digit number passes the checksum about 1 time in 10) |
| ACN | `[IDENTIFIER]` | 9 digits, checksum, **and** label (same reason) |
| DVA file number | `[IDENTIFIER]` | State letter + war code + 4–6 digits, label |
| NDIS participant number | `[IDENTIFIER]` | 9 digits, label |
| PBS prescriber number | `[IDENTIFIER]` | 5–8 characters, label |
| Private health fund member number | `[IDENTIFIER]` | label |
| Hospital UR / URN / MRN | `[IDENTIFIER]` | label |
| Driver licence | `[IDENTIFIER]` | label |
| Passport | `[IDENTIFIER]` | 1–2 letters + 7 digits, label |
| Any other labelled number (client / member / card / account / reference / file / case / policy / claim no.) | `[IDENTIFIER]` | 5–12 digits after the label |
| Mobile phone | `[PHONE]` | 04xx xxx xxx, +61 4… |
| Landline | `[PHONE]` | (02) 9xxx xxxx, +61 2 9xxx xxxx |
| 1300 / 1800 numbers | `[PHONE]` | spaced or not |
| 13 xx xx numbers | `[PHONE]` | label (the v1 phone rule below also catches them without one) |
| PO Box / GPO Box / Locked Bag / Private Bag / Reply Paid | `[ADDRESS]` | with its number |
| Street address | `[ADDRESS]` | number + 1–3 words + street type, any case; ALL-CAPS addresses with any street type |
| State + postcode | `[LOCATION]` | e.g. NSW 2000; the postcode must be in that state's range |
| Labelled postcode | `[LOCATION]` | "postcode 2000" (bare 4-digit numbers are not matched) |
| Date of birth | `[DATE_OF_BIRTH]` | after DOB / date of birth / born / birthdate: full date (3/3/1941, 3 March 1941), month and year, or year only; "born (in) 1941" |

### 3. Other rules (v1 regexes)

| What | Placeholder | Rule |
|---|---|---|
| Email address | `[EMAIL]` | anything@domain.tld |
| Web address | `[URL]` | starting http://, https:// or www. |
| Date of birth | `[DATE_OF_BIRTH]` | DOB / date of birth / born (on) + a numeric or month-name date |
| Phone | `[PHONE]` | 0x / +61 numbers, 1300 / 1800 / 13 numbers, and any `dddd dddd` pair |
| Street address | `[ADDRESS]` | optional Unit/Apt/Flat/Lot, number, 1–3 capitalised words, street type (Street, St, Rd, Ave, Dr, Ct, Pl, Cres, Ln, Pde, Way, Cl, Tce, Hwy, Blvd, Cct, Gr, Sq, Esp, Rise, View, Walk, Track …) |
| Suburb + state + postcode | `[LOCATION]` | 1–3 capitalised words, then a state and 4 digits |
| Long numbers | `[IDENTIFIER]` | any run of 6 or more digits |
| Letter-number codes | `[IDENTIFIER]` | 1–4 capital letters, optional hyphen, 5+ digits (e.g. AB-123456) |
| Places spaCy recognises (GPE, LOC, FAC) | `[LOCATION]` | capitalised only: suburbs, cities, countries, named buildings |

**Tidy-ups** (normal mode, not the reversible mode): "Mr [CLIENT]" becomes "[CLIENT]", and a placeholder repeated with only
spaces between ("[PERSON] [PERSON]") becomes one.

### Not caught

These are left in the text:

- Dates that are not labelled as a date of birth: admission, appointment, event and death dates.
- Ages, including very old ages ("aged 101").
- Facility, ward, unit and room names, unless spaCy happens to tag them as a place.
- Names in lowercase, misspelt names and nicknames, unless they belong to the note's own client or author.
- Initials of anyone other than the note's own client and author.
- Bare 4-digit postcodes, suburbs written in lowercase, and countries of birth spaCy misses.
- Occupations, rare conditions, unusual events, languages, religion and other details that could identify someone in
  combination.

## Install

```
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_lg-3.8.0/en_core_web_lg-3.8.0-py3-none-any.whl
```

The `.venv` here already has spaCy 3.8.16 and `en_core_web_lg` 3.8.0, the versions the recipe pins.

## Use

```python
from redact_au import Redactor

r = Redactor(clients=client_names, staff=staff_names, corpus=all_texts)   # corpus: tells names from ordinary words
res = r.redact(text, client="Jane Citizen", author="Alex Rowan")
res.text, res.spans

results = r.redact_many(texts, clients, authors, n_process=4)
```

- `Redactor.stage1(text, client, author, ents=None)` returns `(text, spans)`; `Redactor.ents(texts)` gives the spaCy
  entities, so they can be cached.
- `Redactor.fingerprint()` returns digests of everything that decides the output (recipe parts, spaCy versions, name
  lists, corpus size), so stored results can be checked against a re-run. It contains no names.

## Command line

```
redact-au redact   notes.jsonl --out redacted.jsonl --record run.json        # placeholders such as [CLIENT]
redact-au evaluate gold.jsonl --report report.json --record run.json         # recall against hand-annotated notes
```

`redact`, `tokenise` and `evaluate` take `--clients FILE`, `--staff FILE` (one name per line) and `--n-process N`.
Commands print counts only.

- **Run records** (`--record`, every command): one JSON file, written once with permissions 600. It records what ran (tool,
  recipe and stage-1 fingerprint), when, by which user, SHA-256 digests of the input and output files, settings and counts,
  never text or names.
- **Evaluation** (`redact_au.evaluate`): the gold file is notes with hand-marked identifiers (`{"start","end","type"}`). It
  reports recall per identifier type with a 95% interval: caught means every letter and digit was redacted, partial counts
  as missed. It also reports redactions that touch no identifier.

## Reversible mode: tokenised body + values sidecar

For a later step (for example restructuring a note) that should not see identifiers, while the result still needs them:

```
redact-au tokenise notes.jsonl --body body.jsonl --sidecar keys/sidecar.jsonl --retain-days 30   # notes: {"id","text","client","author"}
#   ... process body.jsonl, get restructured.jsonl back ({"id","text"}) ...
redact-au restore restructured.jsonl --sidecar keys/sidecar.jsonl --out restored.jsonl
redact-au purge-sidecars keys/*.jsonl                                   # deletes sidecars past their retention date
```

Or in Python: `body, sidecar = redact_au.reversible.tokenise(redactor, text, client, author)`, then
`text, report = redact_au.reversible.restore(processed, sidecar)`.

- Each detected value becomes `[TYPE_n]`, for example `[CLIENT_1]`, `[PHONE_2]` or `[MEDICARE_1]`. The same exact value gets
  the same token throughout the note.
- "Jane Citizen" and "Jane" are two values, so they become `[CLIENT_1]` and `[CLIENT_2]`. Both are typed CLIENT, which means
  the note's own client.
- No tidy-ups are applied ("Mr [CLIENT_1]" stays), so restoring the untouched body gives back the original text exactly.
- The sidecar holds the identifiers and every occurrence's offsets: it is a re-identification key. `tokenise` refuses to
  write it into the body's folder, writes it with permissions 600, and requires `--retain-days`. Every row records
  `created_utc` and `retain_until`; `restore` refuses expired rows.
- `restore` accepts case and spacing changes (`[client_1]`). For each note it reports:
  - `missing`: tokens that were dropped;
  - `unknown`: tokens not in the sidecar, possibly made up, which are left as they are;
  - `fewer_than_original` / `more_than_original`: tokens used fewer or more times than in the note;
  - `exact_roundtrip`: true when the body came back unchanged and restored to the original text.

  `--strict` makes `missing` or `unknown` an error.

## Tests

```
.venv/bin/pytest          # 59 pass
```

Every name, number and sentence in the tests is invented.

## Data flow and privacy

- Nothing in the package prints, logs or stores text, and nothing is sent off the machine.
- `.gitignore` keeps databases, spreadsheets, CSV, logs, caches and `.env` out of git.
- Stage 1 removes direct identifiers; it does not by itself make text anonymous. Treat its output as personal information
  unless a re-identification assessment says otherwise.

## Known limits

These come from the recipe's `known_limits`:

- One reviewer, and no written definition of an identifier.
- Recall has not been measured.
