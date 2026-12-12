'use strict'
// Requirements-level tests: what the checker must flag and must not flag in German model output.
const test = require('node:test')
const assert = require('node:assert')
const path = require('path')
const nspell = require('nspell')
const { createChecker, loadDictionary } = require('../garble_check')

const dictionary = loadDictionary(path.join(__dirname, '..', 'node_modules', 'dictionary-de'))
const checker = createChecker({ nspell, dictionary, extraWords: ['DACH'] })
const words = (cands, reason) => cands.filter(c => !reason || c.reason === reason).map(c => c.word)

test('flags the garbled words seen in the OSA night column', () => {
  const text = 'Der Keramikhsteller nennt einen Außendiansprechpartner für den produtosvertrieb ' +
    'und wirbt mit carbon-negativeem Beton.'
  const found = words(checker.checkText(text), 'unknown_word')
  for (const w of ['Keramikhsteller', 'Außendiansprechpartner', 'produtosvertrieb', 'negativeem']) {
    assert.ok(found.includes(w), `${w} not flagged; got ${found}`)
  }
})

test('does not flag correct German business text with compounds', () => {
  const text = 'Der Keramikhersteller verkauft erklärungsbedürftige Produkte im Objektgeschäft. ' +
    'Ansprechpartner im Außendienst ist der Vertriebsleiter; der Vertrieb läuft über Fachhandel, ' +
    'Großhandel und Systempartner. Architekten und Planer schreiben die Fassadensysteme aus. ' +
    'Die Firma ist in der Bauindustrie der DACH-Region tätig und betreut gewerbliche Bauvorhaben, ' +
    'öffentliche Gebäude und große Wohngebäude. Projektreferenzen zeigen Schulen und Krankenhäuser.'
  const found = checker.checkText(text)
  assert.deepStrictEqual(words(found), [], JSON.stringify(found, null, 1))
})

test('short last parts: noun compounds pass, junk endings are flagged', () => {
  assert.deepStrictEqual(words(checker.checkText('Die Haustür und die Fenstertür sind aus Holz.')), [])
  assert.deepStrictEqual(words(checker.checkText('Der Herstellder liefert.')), ['Herstellder'])
})

test('accepts names and terms that appear in the source text', () => {
  const text = 'Die Xyloforma GmbH liefert Thermoclad-Paneele.'
  assert.ok(words(checker.checkText(text)).includes('Xyloforma'))
  assert.deepStrictEqual(words(checker.checkText(text, { sourceText: 'Xyloforma GmbH – Thermoclad Paneele' })), [])
})

test('flags leaked English field names but not URLs or e-mail addresses', () => {
  const text = 'Die Angabe size bleibt leer, siehe found_on-Quelle und products_summary. ' +
    'Mehr unter https://example.com/project_list oder info_desk@example.com.'
  const found = checker.checkText(text)
  assert.deepStrictEqual(words(found, 'field_name'), ['found_on', 'products_summary'])
})

test('flags non-Latin characters (CJK leakage)', () => {
  const found = checker.checkText('Der Hersteller liefert 防火 Platten.')
  assert.deepStrictEqual(words(found, 'non_latin'), ['防', '火'])
})

test('ignores abbreviations, short tokens and CamelCase brands', () => {
  assert.deepStrictEqual(words(checker.checkText('Die BIM-Daten, ISO 9001, CE und BauMax sind ok.')), [])
})

test('gives a unique one-edit suggestion when there is one, else none', () => {
  const [c] = checker.checkText('Der Herstelller ist bekannt.')
  assert.strictEqual(c.word, 'Herstelller')
  assert.strictEqual(c.suggestion, 'Hersteller')
  const [g] = checker.checkText('Der Keramikhsteller ist bekannt.')
  assert.strictEqual(g.suggestion, null)
})

test('with the English dictionary, English words count as language mixing, not as garbled', () => {
  const english = loadDictionary(path.join(__dirname, '..', 'node_modules', 'dictionary-en'))
  const bilingual = createChecker({ nspell, dictionary, english })
  const found = bilingual.checkText('Currently liefert der Keramikhsteller carbon-negativen Beton.')
  assert.deepStrictEqual(words(found, 'english_word'), ['Currently', 'carbon'])
  assert.deepStrictEqual(words(found, 'unknown_word'), ['Keramikhsteller'])
})

test('checkFields reports the field name and a context snippet', () => {
  const res = checker.checkFields({ products_summary: 'Fliesen und Keramikhsteller-Zubehör', gaps: 'keine', n: 3 })
  assert.strictEqual(res.length, 1)
  assert.strictEqual(res[0].field, 'products_summary')
  assert.match(res[0].context, /Keramikhsteller/)
})
