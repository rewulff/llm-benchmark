# garble-check (draft 2)

Finds garbled German words ("Keramikhsteller", "Vertriebsshinweise"), English function words in
German text ("Currently", "own"), German compounds with an English part ("productseitig"),
leaked field names and schema words ("found_on-Quelle", "likely") and letters of other scripts in
model-written German text. For the OSA research agent on n8n: (a) post-check in a Code node,
(b) a tool the agent calls on its own draft before the final answer. Local, deterministic, no model
call. A candidate is a hint for a repair step, not a verdict - **never auto-apply suggestions**.

Why: OSA's comparison scan (2026-12-12) found at least one garbled word in ~21 of 100 rows on oMLX
and on Splash alike - a property of Qwen4 at these settings.

## How it works

- **Dictionary:** igerman98 (Hunspell de_DE) via nspell. nspell does not implement Hunspell's
  compound rules, so the checker builds them from the dictionary: igerman98 marks which forms
  start (`Vertriebs/hij`), continue (`vertriebs/hke`) and end (`partner/NSFozm`) a compound. A
  compound passes only as BEGIN (MIDDLE)* END; the END part inflects by its own suffix flags.
  Linking elements are not guessed.
- **Gaps in igerman98:** nouns without compound forms (Fassade, Sortiment) may begin a compound
  bare, with Fugen-s, or with a linking element that is one of their own word forms (Fassade-n);
  nouns on -ung/-heit/-keit/-schaft/-ion/-tät take Fugen-s. Not used when the dictionary defines the
  noun's begin form itself (so "Vertriebkontakten" fails because igerman98 says "Vertriebs-").
- **No repeated part** ("Vorstandsvorstand"), **source text** words accepted (pass the pages the
  model read: company and product names), **extraWords** (domain terms, also as compound parts,
  plainly inflected; `construction-terms.json` = OSA's 114 terms), hyphen ellipses
  ("Beschichtungs- und"), accented letters kept in words, domains/paths/file names masked.
- **English** (optional dictionary): only function words and frequent verbs are reported
  (`english_word`); loanword nouns (Showroom, Compliance) pass. Fields with verbatim quotes:
  `englishFields`. German+English compounds: `mixed_compound`.
- **leakWords:** schema field names and enum values that are plain words (likely, direct, mixed).
- **explain(word):** why a word passes - 'dictionary', 'extra' or its compound split.

Reasons: `unknown_word`, `mixed_compound`, `english_word`, `field_name`, `non_latin`.
`suggestion` only from the source text (unique word within two edits, original case).

## Measured (word lists from OSA's blind hand classification, 2026-12-12)

| | draft 1 (2e2503c) | draft 2 |
|---|---|---|
| reference garbles flagged (76 words) | 51 % on g24 rows | 65/76 (86 %: 63 unknown_word + 2 mixed_compound) |
| valid German words flagged as unknown_word (162 words OSA classified DE_OK among draft-1 candidates) | 162/162 by construction | 23/162 (14 %) |

The 11 missed garbles are valid-looking compounds or real words (Gewerbereich, Handelsamts,
Seedetailseite, Vertriebsministern, Vertreib, personenauen) - spelling cannot catch them; that is
the job of the repair/judge step. Not yet re-measured on full rows with page text - OSA's replay
harness is the reference for that. Speed: ~0.5 s to build the checker (per execution), well under
1 ms per sentence.

## Use

```js
const nspell = require('nspell')
const { createChecker, loadDictionary } = require('./garble_check')
const checker = createChecker({
  nspell,
  dictionary: loadDictionary('/path/to/node_modules/dictionary-de'), // or {aff, dic} strings
  english: loadDictionary('/path/to/node_modules/dictionary-en'),    // optional
  extraWords: require('./construction-terms.json').words,
  leakWords: ['likely', 'direct', 'mixed']                            // schema enums/field words
})
checker.checkFields({ products_summary: '...', gaps: '...' },
  { sourceText: pagesText, englishFields: ['project_business_evidence'] })
```

## n8n (to verify in your n8n version)

- No `fs` needed: pass the dictionary texts as strings (`{aff, dic}`); `require('fs')` only happens
  inside `loadDictionary`. OSA measured a bundle of nspell + this module (39.5 KB) in a bare vm
  context: same results. Open: how the 1.1 MB dictionary text gets into the node (static data,
  a file the runner may read, or a bundled string).
- Dependencies pinned in `package.json`: nspell 2.1.5 (MIT), dictionary-de 3.0.0 (GPL-2.0/3.0:
  fine internally, check before shipping to a customer), dictionary-en 4.0.0 (MIT AND BSD).
- Post-check after the mapping node with the page text as `sourceText`; agent tool
  `check_german_text` as rwu suggested; repair only the flagged words via the completion call
  ("Korrigiere ausschließlich die markierten Wörter. Deutsch wie in Deutschland (de-DE), amtliche
  Rechtschreibung. Ändere sonst nichts."), then re-check.

## Tests

`npm ci && npm test` - 16 tests on the real dictionaries, including recall/false-positive
thresholds on OSA's word lists (`test/fixtures/`, words only, no row text).
