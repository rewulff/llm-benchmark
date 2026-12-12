# garble-check (draft 4)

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

Reasons: `unknown_word`, `mixed_compound`, `english_word`, `field_name`, `non_latin`,
`split_compound` (opt-in `splitCompounds: true`: abstract-noun Fugen-s head before a capitalised
noun, "Forschungs Institution"; the broader draft-3 rule was 221 of 228 false in the OSA replay -
"laut", "zentrale", names, "... Vertriebs GmbH"). `suggestion` is
always null: in the replay suggestions changed more correct words than they fixed.

## Measured (word lists from OSA's blind hand classification, 2026-12-12)

| | draft 1 (2e2503c) | draft 2 (884683a) | draft 3 |
|---|---|---|---|
| reference garbles flagged (76 words) | 51 % on g24 rows | 65/76 | 64/76 (84 %, incl. 2 mixed_compound) |
| valid German words flagged, list OSA classified among draft-1 candidates (162) | 162 | 23 | 23 |
| valid German words flagged, OSA hold-out list from the draft-2 replay (278) | (accepted 261) | 264 | 122 (44 %) |

Draft 3 widened what may start or end a compound after draft 2 rejected too many real words:
stems of -ieren verbs (Markier-technik), verb stems on -e (Hebe-technik), uninflected adjectives
(Ganz-glas), adjective/participle ends (deutschland-weit, familien-geführte), -ierung nouns
(Validierung). Still strict: linking elements the dictionary defines (Vertrieb -> Vertriebs-),
Fugen-n only after -e, no repeated parts. Remaining false positives are mostly particle-verb
nouns and adjectives igerman98 lacks (Abhängungen, Ausklinkungen, textilen, solare) - use the
source text and extraWords. The 12 missed garbles are valid-looking compounds or real words
(Gewerbereich, Handelsamts, Vertreib) - spelling cannot catch them. Known regression: "personengenannten"
passes via the participle end (narrowing it would reject familiengeführte too). Draft 4 only
adds the repeat check before hyphens (Vorstandsvorstand-Seite) and makes split_compound opt-in;
OSA's draft-3 row replay therefore stands: with page text 17 rows flagged, 14 with a real error,
75 % of candidates real, reference recall 12/14; fresh blind sample 45/47. Caveat: the examples OSA named
from the hold-out list guided draft 3, so the hold-out number is optimistic; OSA's row-level
replay is the reference. Speed: ~0.5 s to build the checker, well under 1 ms per sentence.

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

`npm ci && npm test` - 20 tests on the real dictionaries, including recall/false-positive
thresholds on OSA's word lists (`test/fixtures/`, words only, no row text).
