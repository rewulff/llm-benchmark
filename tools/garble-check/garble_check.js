'use strict'
/**
 * garble-check: find garbled German words, leaked field names and non-Latin characters in
 * model-written German text. Draft for an n8n Code node (post-check) and an agent tool
 * (self-check before the final answer).
 *
 * No network, no side effects: pure functions over the text you pass in. The German Hunspell
 * dictionary (igerman98 via the npm package dictionary-de, GPL-2.0/GPL-3.0) is read from disk by
 * loadGerman(); nspell (MIT) does the word lookups. nspell does not understand igerman98's compound
 * rules, so compounds are checked by our own splitter (stems from the .dic file + linking elements).
 *
 * A candidate is a hint, not a verdict: unknown proper names and rare terms also show up unless
 * they appear in the source text passed in, or in extraWords.
 */
const fs = require('fs')
const path = require('path')

const WORD_RE = /[A-Za-zÄÖÜäöüßẞ]+(?:-[A-Za-zÄÖÜäöüßẞ]+)*/g
const FIELD_NAME_RE = /(?<![\w./@-])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![\w@]|\.\w)/g
const URLISH_RE = /\b(?:https?:\/\/|www\.)\S+|\b[\w.+-]+@[\w-]+\.[\w.-]+/g
// Letters of any non-Latin script (Han, Cyrillic, Greek, ...); symbols such as arrows are fine.
const NON_LATIN_RE = /(?=\p{L})\P{Script=Latin}/gu
const LINKS = ['', 's', 'es', 'n', 'en', 'e', 'er', 'ens']
const MIN_PART = 3
const MIN_WORD = 4

/** Read index.aff / index.dic of a Hunspell dictionary directory (node_modules/dictionary-de or -en). */
function loadDictionary (dir) {
  return {
    aff: fs.readFileSync(path.join(dir, 'index.aff')),
    dic: fs.readFileSync(path.join(dir, 'index.dic'), 'utf8')
  }
}

function stemSet (dicText) {
  const stems = new Set()
  for (const line of dicText.split('\n').slice(1)) {
    const w = line.split('/')[0].trim()
    if (w.length >= MIN_PART && !/\s/.test(w)) stems.add(w.toLowerCase())
  }
  return stems
}

function cap (w) { return w.charAt(0).toUpperCase() + w.slice(1) }

/**
 * @param {object} o
 * @param {Function} o.nspell  the nspell factory (require('nspell'))
 * @param {{aff: Buffer|string, dic: string}} o.dictionary  from loadGerman()
 * @param {{aff: Buffer|string, dic: string}} [o.english]  optional English dictionary: words that are
 *   not German but are English are reported as 'english_word' (language mixing) instead of
 *   'unknown_word' (garbled)
 * @param {string[]} [o.extraWords]  domain terms, brand names, accepted English words
 */
function createChecker ({ nspell, dictionary, english = null, extraWords = [] }) {
  const spell = nspell({ aff: dictionary.aff, dic: dictionary.dic })
  const spellEn = english ? nspell({ aff: english.aff, dic: english.dic }) : null
  const stems = stemSet(dictionary.dic)
  const extra = new Set(extraWords.map(w => w.toLowerCase()))
  const memo = new Map()

  function simple (w) {
    return spell.correct(w) || spell.correct(cap(w)) || spell.correct(w.toLowerCase())
  }

  // nspell applies only part of igerman98's affix rules (it rejects Skripte, Validierung).
  // Fallback: strip one common ending and require a dictionary lemma (not an inflected form, so a
  // doubled ending like negativ-e-em still fails).
  const ENDINGS = [['ungen', 'en'], ['ung', 'en'], ['ern', ''], ['en', ''], ['er', ''], ['em', ''], ['es', ''], ['e', ''], ['n', ''], ['s', '']]
  function inflected (w) {
    const lw = w.toLowerCase()
    return ENDINGS.some(([suf, rep]) => lw.endsWith(suf) && lw.length - suf.length >= MIN_PART &&
      stems.has(lw.slice(0, -suf.length) + rep))
  }

  function headOk (head) {
    // Noun/adjective stem, or a verb stem as in Prüf-skript, Warte-zeit.
    return stems.has(head) || simple(head) || stems.has(head + 'en') || stems.has(head + 'n')
  }

  // Linking element allowed after head: none or Fugen-s always; -n after a final e; otherwise only
  // when head+link is itself a word form (Bauten, Kinder, Hundes). Stops junk splits like Dia+n+...
  function linkOk (head, link) {
    if (link === '' || link === 's') return true
    if (link === 'n' && head.endsWith('e')) return true
    return simple(head + link)
  }

  // True if w is a word, or a compound of known stems with optional linking elements whose last
  // part is a correct (possibly inflected) word.
  function known (w, depth = 0) {
    const key = w.toLowerCase() + '|' + depth
    if (memo.has(key)) return memo.get(key)
    let ok = simple(w) || inflected(w)
    if (!ok && depth < 3) {
      const lw = w.toLowerCase()
      for (let i = MIN_PART; i <= lw.length - MIN_PART && !ok; i++) {
        const head = lw.slice(0, i)
        if (!headOk(head)) continue
        for (const link of LINKS) {
          const rest = lw.slice(i)
          if (!rest.startsWith(link)) continue
          if (!linkOk(head, link)) continue
          const tail = rest.slice(link.length)
          if (tail.length < MIN_PART) continue
          // A 3-letter last part must be a noun (Haustür), not a function word (der, her, wer).
          const tailOk = tail.length === MIN_PART
            ? spell.correct(cap(tail)) && !spell.correct(tail)
            : known(cap(tail), depth + 1)
          if (tailOk) { ok = true; break }
        }
      }
    }
    memo.set(key, ok)
    return ok
  }

  function sourceWords (sourceText) {
    const s = new Set()
    for (const m of (sourceText || '').matchAll(WORD_RE)) {
      for (const p of m[0].split('-')) s.add(p.toLowerCase())
      s.add(m[0].toLowerCase())
    }
    return s
  }

  function oneEditFix (w, srcWords) {
    // Unique source-text word within one edit, else unique edit-1 variant that is a known word.
    const near = [...srcWords].filter(s => Math.abs(s.length - w.length) <= 2 && damerau(s, w.toLowerCase()) <= 2)
    if (near.length === 1) return near[0]
    const letters = 'abcdefghijklmnopqrstuvwxyzäöüß'
    const lw = w.toLowerCase()
    // Variants that are dictionary words win over variants that are only valid as compounds.
    const found = new Set()
    const compound = new Set()
    const tryV = v => {
      if (v.length < MIN_WORD) return
      if (simple(v)) found.add(v)
      else if (compound.size < 3 && known(cap(v))) compound.add(v)
    }
    for (let i = 0; i <= lw.length && found.size < 3; i++) {
      if (i < lw.length) tryV(lw.slice(0, i) + lw.slice(i + 1))
      if (i < lw.length - 1) tryV(lw.slice(0, i) + lw[i + 1] + lw[i] + lw.slice(i + 2))
      for (const c of letters) {
        tryV(lw.slice(0, i) + c + lw.slice(i))
        if (i < lw.length) tryV(lw.slice(0, i) + c + lw.slice(i + 1))
      }
    }
    const pick = found.size ? found : compound
    if (pick.size !== 1) return null
    const v = [...pick][0]
    return w.charAt(0) === w.charAt(0).toUpperCase() ? cap(v) : v
  }

  /**
   * Check one text. Returns candidates [{word, reason, index, context, suggestion}].
   * reason: 'unknown_word' (likely garbled) | 'english_word' (only with the English dictionary) |
   * 'field_name' (snake_case identifier in prose) | 'non_latin' (e.g. CJK, Cyrillic characters).
   */
  function checkText (text, { sourceText = '' } = {}) {
    const out = []
    if (!text) return out
    const ctx = (i, len) => text.slice(Math.max(0, i - 30), i + len + 30).replace(/\s+/g, ' ')
    const masked = text.replace(URLISH_RE, m => ' '.repeat(m.length))
    for (const m of masked.matchAll(FIELD_NAME_RE)) {
      out.push({ word: m[0], reason: 'field_name', index: m.index, context: ctx(m.index, m[0].length), suggestion: null })
    }
    for (const m of masked.matchAll(NON_LATIN_RE)) {
      out.push({ word: m[0], reason: 'non_latin', index: m.index, context: ctx(m.index, 1), suggestion: null })
    }
    const src = sourceWords(sourceText)
    const fieldSpans = out.filter(c => c.reason === 'field_name').map(c => [c.index, c.index + c.word.length])
    for (const m of masked.matchAll(WORD_RE)) {
      if (fieldSpans.some(([a, b]) => m.index >= a && m.index < b)) continue
      let offset = 0
      for (const part of m[0].split('-')) {
        const idx = m.index + offset
        offset += part.length + 1
        if (part.length < MIN_WORD) continue
        if (part === part.toUpperCase()) continue // abbreviation
        if (/^[A-ZÄÖÜ]{2,}s$/.test(part)) continue // plural abbreviation (KMUs, APIs)
        if (/[a-zäöüß][A-ZÄÖÜ]/.test(part)) continue // CamelCase brand
        const lp = part.toLowerCase()
        if (extra.has(lp) || src.has(lp) || src.has(m[0].toLowerCase())) continue
        if (known(part)) continue
        if (spellEn && (spellEn.correct(part) || spellEn.correct(lp))) {
          out.push({ word: part, reason: 'english_word', index: idx, context: ctx(idx, part.length), suggestion: null })
          continue
        }
        out.push({ word: part, reason: 'unknown_word', index: idx, context: ctx(idx, part.length), suggestion: oneEditFix(part, src) })
      }
    }
    return out.sort((a, b) => a.index - b.index)
  }

  /** Check several named fields: {fieldName: text}. Returns [{field, ...candidate}]. */
  function checkFields (fields, opts = {}) {
    const res = []
    for (const [field, text] of Object.entries(fields || {})) {
      if (typeof text !== 'string') continue
      for (const c of checkText(text, opts)) res.push({ field, ...c })
    }
    return res
  }

  return { checkText, checkFields, isKnownWord: w => known(w) }
}

function damerau (a, b) {
  const d = Array.from({ length: a.length + 1 }, (_, i) => [i, ...Array(b.length).fill(0)])
  for (let j = 1; j <= b.length; j++) d[0][j] = j
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1)
    }
  }
  return d[a.length][b.length]
}

module.exports = { createChecker, loadDictionary, loadGerman: loadDictionary }
