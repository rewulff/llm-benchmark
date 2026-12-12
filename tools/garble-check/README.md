# garble-check (draft)

Finds garbled German words ("Keramikhsteller", "Außendiansprechpartner", "produtosvertrieb",
"carbon-negativeem"), English words in German text, leaked field names ("found_on-Quelle") and
non-Latin letters in model-written German text. Built for the OSA research agent on n8n, as
(a) a post-check in a Code node and (b) a tool the agent calls on its own draft before the final
answer. Local, deterministic, no model call: ~1.3 s per 23k words on an M4 Pro.

Why: the OSA comparison scan (2026-12-12) found at least one garbled word in ~21 of 100 rows, on
oMLX MLX and on Splash GGUF alike. It is a property of Qwen4 at these settings, not of the server.

## How it works

1. Tokenize; skip words shorter than 4 letters, abbreviations (BIM, KMUs), CamelCase brands,
   URLs and e-mail addresses.
2. A word is fine if it appears in the **source text** you pass (the pages the agent read: company
   and product names), in `extraWords`, or in the German Hunspell dictionary (igerman98).
3. nspell does not implement igerman98's compound and part of its affix rules, so the checker adds
   its own: German compounds split into dictionary stems with linking elements (Fugen-s, -n after
   -e, other links only when head+link is a word form; verb stems as heads: Prüfskript), a
   3-letter last part must be a noun (Haustür), and one inflection ending may be stripped back to
   a dictionary lemma (Skripte, Validierung; a doubled ending like negativ-e-em still fails).
4. With the optional English dictionary, a non-German word that is English is reported as
   `english_word` (language mixing), everything else as `unknown_word` (likely garbled).
5. `suggestion`: only when exactly one fix is one edit away (or one source-text word is within two
   edits). Garbles with several missing letters get no suggestion - send them to the model.

Output per candidate: `{field, word, reason, index, context, suggestion}`, reason one of
`unknown_word`, `english_word`, `field_name`, `non_latin`. A candidate is a hint, not a verdict.

Measured false positives on 45 German texts of ours (website, newsletters; tech-heavy, 23k words):
the remaining `unknown_word` hits are almost all product/tool names (Qwen, Proxmox), ASCII
umlauts (fuer, naechste - real defects in de-DE text) and a few domain words not in the
dictionary (Metadaten, Konfidenz, Törn). In OSA, names come from the source text; add domain words
to `extraWords`.

## Use

```js
const nspell = require('nspell')
const { createChecker, loadDictionary } = require('./garble_check')
const checker = createChecker({
  nspell,
  dictionary: loadDictionary('/path/to/node_modules/dictionary-de'),
  english: loadDictionary('/path/to/node_modules/dictionary-en'), // optional
  extraWords: ['DACH', 'Objektgeschäft']
})
checker.checkFields({ products_summary: '...', gaps: '...' }, { sourceText: pagesText })
checker.checkText('...', { sourceText: pagesText })
```

Create the checker once per execution (loading the dictionaries takes ~0.4 s), not per item.

## n8n (to verify in your n8n version)

- Dependencies on the n8n host / task runner: `npm i nspell@2.1.5 dictionary-de@3.0.0 dictionary-en@4.0.0`
  (exact versions as in `package.json`). `dictionary-de` is ESM-only, so the checker reads its
  `index.aff`/`index.dic` from disk instead of importing it.
- Allow modules for Code nodes: `NODE_FUNCTION_ALLOW_EXTERNAL=nspell` and
  `NODE_FUNCTION_ALLOW_BUILTIN=fs,path`. With external task runners these variables belong to the
  runner container. Put `garble_check.js` and the dictionary directories on a mounted path, or paste
  the module body into the Code node.
- **Post-check (Code node after the mapping node):** run `checkFields` on the German free-text
  fields with the pages' text as `sourceText`; write the candidates to a `language_issues` column
  and route rows with `unknown_word`/`field_name`/`non_latin` to the repair step.
- **Agent tool ("Code Tool" sub-node):** expose e.g. `check_german_text` taking the draft text
  and returning the candidates as JSON; instruct the agent to call it once on its German free text
  before `format_final_json_response` and to fix only the flagged words. Costs one extra model turn
  per company; compare with the post-check + repair on cost and hit rate.
- **Repair:** apply `suggestion` automatically when present; otherwise send only the affected
  field to the existing completion call: "Korrigiere ausschließlich die markierten Wörter. Deutsch
  wie in Deutschland (de-DE), amtliche Rechtschreibung. Ändere sonst nichts." Re-check afterwards.
- **Optional judge for leftovers:** a small decision model (e.g. LocalAI `/v1/decisions`, choice
  question "valid German word / proper name / garbled") only for `unknown_word` candidates without
  a suggestion - not as the primary detector (token-level models miss single-letter garbles).

## Licenses

nspell: MIT. dictionary-de (igerman98): GPL-2.0 OR GPL-3.0 - fine for internal use on our own n8n;
check before shipping it to a customer. dictionary-en: MIT AND BSD.

## Tests

`npm test` (node:test, uses the real dictionaries; run `npm ci` first).
