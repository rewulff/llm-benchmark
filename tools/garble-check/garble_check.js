'use strict'
/**
 * garble-check: find garbled German words, English function words, leaked field names and
 * non-Latin letters in model-written German text. For an n8n Code node (post-check) and an agent
 * tool (self-check before the final answer).
 *
 * Pure functions over the text you pass in: no network, no file access (pass the dictionary
 * texts in; loadDictionary() is a convenience for Node with fs). Word lookups use nspell (MIT)
 * with the igerman98 Hunspell dictionary (npm dictionary-de, GPL-2.0/GPL-3.0).
 *
 * Compounds: nspell does not implement Hunspell's COMPOUNDBEGIN/MIDDLE/END. igerman98 encodes
 * which stems start, continue or end a compound (with the correct linking element, e.g.
 * "Vertriebs/hij" starts, "vertriebs/hke" continues, "partner/NSFozm" ends), so the checker builds
 * those three sets from the .dic and accepts a compound only as BEGIN (MIDDLE)* END with an END
 * part that inflects by its own suffix flags. No guessing of linking elements, no repeated part.
 *
 * A candidate is a hint, not a verdict. Do not auto-apply suggestions.
 */

const WORD_RE = /\p{Script=Latin}+(?:-\p{Script=Latin}+)*-?/gu
const FIELD_NAME_RE = /(?<![\w./@-])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![\w@]|\.\w)/g
const MASK_RES = [
  /\b(?:https?:\/\/|www\.)\S+/gi, // URLs
  /\b[\w.+-]+@[\w-]+\.[\w.-]+/g, // e-mail addresses
  /\b[\p{L}\d-]+(?:\.[\p{L}\d-]+)*\.(?:de|com|ch|at|net|org|eu|io|info|biz|co|uk|nl|it|fr|pl|es|be|dk|se|no|fi|cz|hu|ro|lu|li|us|html?|php|pdf|aspx?|jsp|png|jpe?g|svg|docx?|xlsx?|json|xml|csv|zip)\b(?:\/\S*)?/giu, // bare domains, file names
  /(?:^|(?<=\s))(?:\.{0,2}\/[\w.%~-]+)+\/?/g // paths
]
const NON_LATIN_RE = /(?=\p{L})\P{Script=Latin}/gu
const MIN_WORD = 4
// A chunk of 5+ letters repeated, optionally with a linking element between (Vorstandsvorstand).
const REPEAT_RE = /(\p{L}{5,})(?:e?s|e?n)?\1/u
const MIN_PART = 2 // igerman98 COMPOUNDMIN

// English words that never belong in German prose (function words, adverbs, frequent verbs).
// English nouns are not listed: many are accepted loanwords (Showroom, Compliance).
const EN_FUNCTION = new Set(('the and for are not has its own our any but who how why can may about above after again against also although always among another any anything ' +
  'around because been before being below between both but cannot could currently does doing done down during ' +
  'each either else enough even every from further have having here however into itself just least less many ' +
  'might more most much must neither never none nothing often only other otherwise our ours over own perhaps ' +
  'rather same several shall should since some something still such than that their them themselves then there ' +
  'these they this those though through thus together under until upon very what whatever when where whether ' +
  'which while whom whose will with within without would your yourself yours already available based provides ' +
  'provided offers offered includes including using used supports supported located founded known found ' +
  'specializes specialized focuses focused serves served makes made works working likely unlikely please').split(' '))

/** Read index.aff / index.dic of a Hunspell dictionary directory (Node only). */
function loadDictionary (dir) {
  const fs = require('fs')
  const path = require('path')
  return {
    aff: fs.readFileSync(path.join(dir, 'index.aff'), 'utf8'),
    dic: fs.readFileSync(path.join(dir, 'index.dic'), 'utf8')
  }
}

function parseDic (dicText) {
  const begin = new Set()
  const middle = new Set()
  const nouns = new Set()
  const endLines = []
  for (const line of dicText.split('\n').slice(1)) {
    const [word, flags = ''] = line.trim().split('/')
    if (!word || /\s/.test(word)) continue
    const lw = word.toLowerCase()
    if (word !== lw && word.length >= 3 && !flags.includes('h')) nouns.add(lw)
    if (/[jxg]/.test(flags)) begin.add(lw)
    if (/[eky]/.test(flags) && word === lw) middle.add(lw)
    if (flags.includes('z') && word === lw) {
      // Same entry without ONLYINCOMPOUND/COMPOUNDEND so nspell inflects it as a word of its own.
      endLines.push(word + '/' + flags.replace(/[oz]/g, ''))
    }
  }
  return { begin, middle, nouns, endDic: endLines.length + '\n' + endLines.join('\n') }
}

function cap (w) { return w.charAt(0).toUpperCase() + w.slice(1) }

/**
 * @param {object} o
 * @param {Function} o.nspell  the nspell factory (require('nspell'))
 * @param {{aff: string, dic: string}} o.dictionary  German Hunspell dictionary texts
 * @param {{aff: string, dic: string}} [o.english]  English dictionary: English words that are not
 *   German are reported as 'english_word' only if they are function words or frequent verbs
 * @param {string[]} [o.extraWords]  domain terms (also used as compound parts)
 * @param {string[]} [o.leakWords]  schema field names and enum values (likely, direct, mixed)
 *   reported as 'field_name' when they stand alone in German prose
 */
function createChecker ({ nspell, dictionary, english = null, extraWords = [], leakWords = [] }) {
  const spell = nspell({ aff: dictionary.aff, dic: dictionary.dic })
  const { begin, middle, nouns, endDic } = parseDic(dictionary.dic)
  const endSpell = nspell({ aff: dictionary.aff, dic: endDic })
  const spellEn = english ? nspell({ aff: english.aff, dic: english.dic }) : null
  const extra = new Set(extraWords.map(w => w.toLowerCase()))
  const leak = new Set(leakWords)
  const memo = new Map()

  function simple (w) {
    return spell.correct(w) || spell.correct(cap(w)) || spell.correct(w.toLowerCase())
  }

  function extraForm (lw) {
    // A domain term or a plain inflection of it (Estrich -> Estrichen, Pfette -> Pfetten).
    if (extra.has(lw)) return true
    for (const suf of ['e', 'en', 'n', 's', 'es', 'er', 'ern', 'em']) {
      if (lw.endsWith(suf) && extra.has(lw.slice(0, -suf.length))) return true
    }
    return false
  }

  function endOk (lw) {
    return endSpell.correct(lw) || extraForm(lw)
  }

  // Does the dictionary define how this noun starts a compound (Vertrieb -> Vertriebs)?
  function hasOwnBegin (base) {
    return [base, base + 's', base + 'es', base + 'n', base + 'en', base + 'er', base.replace(/e$/, '')]
      .some(f => begin.has(f) || middle.has(f))
  }

  // Fallback for nouns igerman98 gives no compound forms (Fassade, Sortiment, Spezifikation):
  // the noun plus a linking element that is one of its own word forms (Fassade-n, Tür-en), or
  // Fugen-s. Not used when the dictionary defines the noun's begin form itself.
  function nounPart (head) {
    // Nouns on -ung/-heit/-keit/-schaft/-ion/-tät/-ling always link with s (Beschichtungs-,
    // Vertraulichkeits-); igerman98 derives many of them from verbs, so check the word form.
    const m = head.match(/^(.{3,}(?:ung|heit|keit|schaft|ion|tät|ling|tum))s$/)
    if (m) return simple(cap(m[1]))
    for (const link of ['', 's', 'es', 'n', 'en', 'e', 'er']) {
      if (!head.endsWith(link)) continue
      const base = link ? head.slice(0, -link.length) : head
      if (base.length < 3 || !nouns.has(base) || hasOwnBegin(base)) continue
      if (link === '' || (link === 's' && !/s$/.test(base))) return true
      if (simple(cap(base + link))) return true
    }
    return false
  }

  // Parts compared without linking elements: Vorstands + vorstand is a repetition.
  function stem (p) { return p.replace(/(?:es|en|s|n|e)$/, '') }

  // BEGIN (MIDDLE)* END, all parts lowercased; no part repeated (Vorstandsvorstand).
  // Returns the parts of the first valid split, or null.
  function compound (lw, used, depth, endFn = endOk) {
    for (let i = MIN_PART; i <= lw.length - MIN_PART; i++) {
      const head = lw.slice(0, i)
      const ok = extra.has(head) || nounPart(head) ||
        (depth === 0 ? begin.has(head) : middle.has(head))
      if (!ok || used.includes(stem(head))) continue
      const rest = lw.slice(i)
      const seen = used.concat(stem(head))
      if (rest.length >= MIN_PART && !seen.includes(stem(rest)) && endFn(rest)) return [head, rest]
      if (depth < 3) {
        const tail = compound(rest, seen, depth + 1, endFn)
        if (tail) return [head, ...tail]
      }
    }
    return null
  }

  function known (w) {
    if (memo.has(w)) return memo.get(w)
    const lw = w.toLowerCase()
    const ok = simple(w) || extraForm(lw) || (!REPEAT_RE.test(lw) && compound(lw, [], 0) !== null)
    memo.set(w, ok)
    return ok
  }

  // A part written before a hyphen may be a compound's first part (Beschichtungs- und ...).
  function beginOk (w) {
    const lw = w.toLowerCase()
    const asPart = x => begin.has(x) || middle.has(x) || nounPart(x) || extra.has(x)
    return known(w) || asPart(lw) || compound(lw, [], 0, asPart) !== null
  }

  // German compound with an English part (Eventformat, Insektenmonitoring, productseitig):
  // reported separately - often accepted jargon, sometimes English leaking into German.
  function mixedCompound (lw) {
    // English part = English word that is not also German (Register, List are German).
    const en = x => x.length >= 4 && (spellEn.correct(x) || spellEn.correct(cap(x))) && !simple(x) && !begin.has(x)
    for (let i = 4; i <= lw.length - 3; i++) {
      const head = lw.slice(0, i)
      const rest = lw.slice(i)
      if (en(head) && rest.length >= 4 && (endOk(rest) || en(rest) || (rest.length >= 5 && simple(rest)))) return true
      if ((begin.has(head) || nounPart(head) || known(cap(head))) && rest.length >= 5 && en(rest)) return true
    }
    return false
  }

  function sourceWords (sourceText) {
    const s = new Set()
    for (const m of (sourceText || '').matchAll(WORD_RE)) {
      const t = m[0].replace(/-$/, '')
      s.add(t.toLowerCase())
      for (const p of t.split('-')) s.add(p.toLowerCase())
    }
    return s
  }

  function sourceHint (w, srcText) {
    // Unique word of the source text within two edits, original case; only a hint.
    if (!srcText || w.length < 6) return null
    const hits = new Set()
    for (const m of srcText.matchAll(WORD_RE)) {
      for (const p of m[0].replace(/-$/, '').split('-')) {
        if (Math.abs(p.length - w.length) <= 2 && p.toLowerCase() !== w.toLowerCase() &&
            damerau(p.toLowerCase(), w.toLowerCase()) <= 2) hits.add(p)
      }
    }
    return hits.size === 1 ? [...hits][0] : null
  }

  /**
   * Check one text. Returns candidates [{word, reason, index, context, suggestion}].
   * reason: 'unknown_word' (likely garbled) | 'english_word' (English function word or verb) |
   * 'mixed_compound' (German compound with an English part; only with the English dictionary) |
   * 'field_name' (snake_case identifier or schema word in prose) | 'non_latin' (letters of another
   * script). opts.sourceText: text the model read (pages); its words are accepted.
   * opts.allowEnglish: do not report English words (fields with verbatim quotes).
   */
  function checkText (text, { sourceText = '', allowEnglish = false } = {}) {
    const out = []
    if (!text) return out
    const ctx = (i, len) => text.slice(Math.max(0, i - 30), i + len + 30).replace(/\s+/g, ' ')
    let masked = text
    for (const re of MASK_RES) masked = masked.replace(re, m => ' '.repeat(m.length))
    for (const m of masked.matchAll(FIELD_NAME_RE)) {
      out.push({ word: m[0], reason: 'field_name', index: m.index, context: ctx(m.index, m[0].length), suggestion: null })
    }
    for (const m of masked.matchAll(NON_LATIN_RE)) {
      out.push({ word: m[0], reason: 'non_latin', index: m.index, context: ctx(m.index, 1), suggestion: null })
    }
    const src = sourceWords(sourceText)
    const spans = out.filter(c => c.reason === 'field_name').map(c => [c.index, c.index + c.word.length])
    for (const m of masked.matchAll(WORD_RE)) {
      if (spans.some(([a, b]) => m.index >= a && m.index < b)) continue
      const token = m[0]
      const trailingHyphen = token.endsWith('-') && /^\s*$/.test(masked.charAt(m.index + token.length) || ' ')
      const parts = token.replace(/-$/, '').split('-')
      if (src.has(token.replace(/-$/, '').toLowerCase())) continue
      let offset = 0
      parts.forEach((part, k) => {
        const idx = m.index + offset
        offset += part.length + 1
        if (leak.has(part)) {
          out.push({ word: part, reason: 'field_name', index: idx, context: ctx(idx, part.length), suggestion: null })
          return
        }
        const lp0 = part.toLowerCase()
        if (spellEn && !allowEnglish && part.length >= 3 && EN_FUNCTION.has(lp0) && !simple(part) && !src.has(lp0)) {
          out.push({ word: part, reason: 'english_word', index: idx, context: ctx(idx, part.length), suggestion: null })
          return
        }
        if (part.length < MIN_WORD) return
        if (part === part.toUpperCase()) return // abbreviation
        if (/^[A-ZÄÖÜ]{2,}s$/.test(part)) return // plural abbreviation (KMUs)
        if (/\p{Ll}\p{Lu}/u.test(part)) return // CamelCase brand
        const lp = part.toLowerCase()
        if (src.has(lp)) return
        const beforeHyphen = k < parts.length - 1 || trailingHyphen
        if (beforeHyphen ? beginOk(part) : known(part)) return
        if (spellEn && (spellEn.correct(part) || spellEn.correct(lp))) {
          if (!allowEnglish && EN_FUNCTION.has(lp)) {
            out.push({ word: part, reason: 'english_word', index: idx, context: ctx(idx, part.length), suggestion: null })
          }
          return
        }
        if (spellEn && mixedCompound(lp)) {
          out.push({ word: part, reason: 'mixed_compound', index: idx, context: ctx(idx, part.length), suggestion: null })
          return
        }
        out.push({ word: part, reason: 'unknown_word', index: idx, context: ctx(idx, part.length), suggestion: sourceHint(part, sourceText) })
      })
    }
    return out.sort((a, b) => a.index - b.index)
  }

  /**
   * Check several named fields: {fieldName: text}. Returns [{field, ...candidate}].
   * opts.englishFields: field names where English is expected (verbatim quotes).
   */
  function checkFields (fields, { sourceText = '', englishFields = [] } = {}) {
    const res = []
    for (const [field, text] of Object.entries(fields || {})) {
      if (typeof text !== 'string') continue
      const allowEnglish = englishFields.includes(field)
      for (const c of checkText(text, { sourceText, allowEnglish })) res.push({ field, ...c })
    }
    return res
  }

  return {
    checkText,
    checkFields,
    isKnownWord: w => known(w),
    /** Why a word passes: 'dictionary', 'extra', the compound split, or null if it is flagged. */
    explain: w => simple(w) ? 'dictionary' : extraForm(w.toLowerCase()) ? 'extra' : compound(w.toLowerCase(), [], 0)
  }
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

module.exports = { createChecker, loadDictionary }
