'use strict'
// Requirements-level tests: what the checker must and must not flag in German model output.
// Fixtures are word lists from OSA's blind hand classification of 337 rows (2026-12-12).
const test = require('node:test')
const assert = require('node:assert')
const path = require('path')
const nspell = require('nspell')
const { createChecker, loadDictionary } = require('../garble_check')

const nm = path.join(__dirname, '..', 'node_modules')
const dictionary = loadDictionary(path.join(nm, 'dictionary-de'))
const english = loadDictionary(path.join(nm, 'dictionary-en'))
const ref = require('./fixtures/osa-reference-words.json')
const validGerman = require('./fixtures/osa-valid-german.json').words
const constructionTerms = require('../construction-terms.json').words

const checker = createChecker({
  nspell, dictionary, english, extraWords: constructionTerms, leakWords: ['likely', 'direct', 'mixed', 'signals', 'leadership']
})
const plain = createChecker({ nspell, dictionary })
const words = (cands, ...reasons) => cands.filter(c => !reasons.length || reasons.includes(c.reason)).map(c => c.word)
const DEFECT = ['unknown_word', 'mixed_compound']
const flagsDefect = w => words(checker.checkText(`Text ${w} Text`), ...DEFECT).length > 0

test('finds at least 80 % of the garbled words OSA classified by hand', () => {
  const garbled = ref.garbled.map(g => g.word)
  const missed = garbled.filter(w => !flagsDefect(w))
  assert.ok(missed.length <= garbled.length * 0.2, `missed ${missed.length}/${garbled.length}: ${missed}`)
})

test('flags the garbles the first draft let through via loose compound rules', () => {
  for (const w of ['Vertriebsshinweise', 'Vertriebkontakten', 'Vorstandsvorstand', 'Gesellschaf', 'enthaltbar',
    'Leveln', 'Klebebander', 'Außendiansprechpartner', 'Keramikhsteller', 'negativeem', 'produtosvertrieb']) {
    assert.ok(flagsDefect(w), `${w} not flagged`)
  }
})

test('flags at most 16 % of the valid German words OSA found among the first draft\'s candidates', () => {
  const fp = validGerman.filter(w => {
    const asBegin = /s$/.test(w) && !checker.isKnownWord(w) // written as "Beschichtungs- und"
    return words(checker.checkText(asBegin ? `Text ${w}- und Text` : `Text ${w} Text`), 'unknown_word').length > 0
  })
  assert.ok(fp.length <= validGerman.length * 0.16, `${fp.length}/${validGerman.length}: ${fp}`)
})

test('accepts correct German business text with compounds', () => {
  const text = 'Der Keramikhersteller verkauft erklärungsbedürftige Produkte im Objektgeschäft. ' +
    'Ansprechpartner im Außendienst ist der Vertriebsleiter; der Vertrieb läuft über Fachhandel, ' +
    'Großhandel und Systempartner. Architekten und Planer schreiben die Fassadenelemente aus. ' +
    'Die Firma ist in der DACH-Region tätig und betreut gewerbliche Bauvorhaben, öffentliche Gebäude ' +
    'und große Wohngebäude. Beschichtungs- und Renovierungsarbeiten gehören zum Angebot, ebenso Haustüren.'
  const found = checker.checkText(text)
  assert.deepStrictEqual(words(found), [], JSON.stringify(found, null, 1))
})

test('accepts names and terms that appear in the source text, also in compounds of hyphen parts', () => {
  const text = 'Die Xyloforma GmbH liefert Thermoclad-Paneele.'
  assert.ok(words(plain.checkText(text)).includes('Xyloforma'))
  assert.deepStrictEqual(words(plain.checkText(text, { sourceText: 'Xyloforma GmbH – Thermoclad Paneele' })), [])
})

test('domain terms (extraWords) also work as compound parts and inflect', () => {
  assert.deepStrictEqual(words(checker.checkText('Estricharbeiten und Pfettensysteme mit Estrichen.'), ...DEFECT), [])
})

test('does not read domains, paths or file names as words', () => {
  const text = 'Quelle: firma-beispiel.de/impressum, Datei katalog_2026.pdf, Pfad /produkte/fassade-alt und www.beispiel.ch.'
  assert.deepStrictEqual(words(plain.checkText(text)), [])
})

test('keeps accented letters inside the word', () => {
  assert.deepStrictEqual(words(plain.checkText('Das Café und das Exposé liegen in Montréal.', { sourceText: 'Montréal' })), [])
})

test('flags snake_case field names and schema words, not e-mail addresses', () => {
  const text = 'Die Angabe size bleibt leer, siehe found_on-Quelle und products_summary; Einschätzung likely. ' +
    'Kontakt: info_desk@example.com.'
  assert.deepStrictEqual(words(checker.checkText(text), 'field_name'), ['found_on', 'products_summary', 'likely'])
})

test('English: function words are mixing, loanword nouns are not, quote fields are exempt', () => {
  const text = 'Currently liefert die Firma own Produkte mit Showroom und Compliance-Team.'
  assert.deepStrictEqual(words(checker.checkText(text), 'english_word'), ['Currently', 'own'])
  assert.deepStrictEqual(words(checker.checkFields({ project_business_evidence: text }, { englishFields: ['project_business_evidence'] }), 'english_word'), [])
})

test('German compounds with an English part are reported separately', () => {
  assert.deepStrictEqual(words(checker.checkText('Das productseitig erweiterte Eventformat.'), 'mixed_compound'), ['productseitig', 'Eventformat'])
})

test('flags letters of non-Latin scripts, not symbols', () => {
  assert.deepStrictEqual(words(plain.checkText('Der Hersteller liefert 防火 Platten → ≥ 30 % mehr.'), 'non_latin'), ['防', '火'])
})

test('ignores abbreviations, short tokens and CamelCase brands', () => {
  assert.deepStrictEqual(words(plain.checkText('Die BIM-Daten, ISO 9001, KMUs, CE und BauMax sind ok.')), [])
})

test('makes no suggestions (they changed correct words in the OSA replay)', () => {
  const [c] = plain.checkText('Liefert Klebebander.', { sourceText: 'Klebebänder und Dichtbänder' })
  assert.strictEqual(c.word, 'Klebebander')
  assert.strictEqual(c.suggestion, null)
})

test('verb-stem and adjective first parts, -ierung nouns and adjective ends pass', () => {
  const text = 'Hebetechnik, Markiertechnik, Ganzglas, Validierung, Armierungen, deutschlandweit, ' +
    'familiengeführte und kundenindividuelle Lösungen.'
  assert.deepStrictEqual(words(plain.checkText(text)), [])
})

test('split compounds: opt-in, abstract Fugen-s head before a capitalised noun only', () => {
  const split = createChecker({ nspell, dictionary, splitCompounds: true })
  const text = 'Eine Forschungs Institution, die Muster Vertriebs GmbH und Thomas Berg; laut Website zentrale Lage.'
  assert.deepStrictEqual(words(split.checkText(text), 'split_compound'), ['Forschungs Institution'])
  assert.deepStrictEqual(words(plain.checkText(text), 'split_compound'), [])
  assert.deepStrictEqual(words(split.checkText('Beschichtungs- und Renovierungsarbeiten; Planer schreiben aus.')), [])
})

test('repeated parts are flagged before a hyphen too', () => {
  assert.deepStrictEqual(words(plain.checkText('Siehe die Vorstandsvorstand-Seite.')), ['Vorstandsvorstand'])
})

test('schema leak words are not reported inside English quote fields', () => {
  const res = checker.checkFields({ project_business_evidence: 'A direct manufacturer of high-quality glass.' },
    { englishFields: ['project_business_evidence'] })
  assert.deepStrictEqual(res, [])
})

test('runs without file access when the dictionary texts are passed in', () => {
  const c = createChecker({ nspell, dictionary: { aff: dictionary.aff, dic: dictionary.dic } })
  assert.deepStrictEqual(words(c.checkText('Ein Keramikhsteller.')), ['Keramikhsteller'])
})

test('checkFields reports the field and a context snippet', () => {
  const res = checker.checkFields({ products_summary: 'Fliesen und Keramikhsteller-Zubehör', gaps: 'keine', n: 3 })
  assert.strictEqual(res.length, 1)
  assert.strictEqual(res[0].field, 'products_summary')
  assert.match(res[0].context, /Keramikhsteller/)
})
