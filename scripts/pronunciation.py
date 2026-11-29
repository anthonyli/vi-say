#!/usr/bin/env python3
# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0

"""Prepare a pronunciation-aware TTS script; bind real listening to its final WAV."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def sentence_sample(text, lexicon, occurrences, used_terms):
    """Cover actual source-term occurrences with whole, unfragmented sentences.

    Track source spans rather than searching aliases in spoken text: two terms
    can share a spoken form without sharing their original sentence/context.
    """
    candidates = []
    for sentence in re.finditer(r'[^。！？!?\n]+[。！？!?]?', text):
        matches = [row for row in occurrences
                   if sentence.start() <= row['start'] and row['end'] <= sentence.end()]
        parts, cursor = [], sentence.start()
        for row in matches:
            parts.extend((text[cursor:row['start']], lexicon[row['term']]['spoken']))
            cursor = row['end']
        parts.append(text[cursor:sentence.end()])
        candidates.append({'text': ''.join(parts).strip(),
                           'terms': {row['term'] for row in matches}})
    remaining, selected = set(used_terms), []
    while remaining:
        best = max(range(len(candidates)),
                   key=lambda i: len(candidates[i]['terms'] & remaining), default=None)
        if best is None or not (candidates[best]['terms'] & remaining):
            break
        selected.append(best)
        remaining -= candidates[best]['terms']
    if not used_terms:
        selected = list(range(min(2, len(candidates))))
    return {'sample_text': '\n'.join(candidates[i]['text'] for i in sorted(selected)),
            'sample_covered_terms': [term for term in used_terms if term not in remaining],
            'sample_uncovered_terms': [term for term in used_terms if term in remaining],
            'sample_coverage_complete': not remaining}


# In Mandarin narration, a calendar year is read digit by digit.
YEAR = re.compile(r'(?<![0-9一二三四五六七八九〇零])(?:[12][0-9]{3}|[一二][一二三四五六七八九〇零]{3})(?=年)')
YEAR_DIGITS = str.maketrans('0123456789〇', '零一二三四五六七八九零')


def spoken_years(text):
    return YEAR.sub(lambda m: m.group().translate(YEAR_DIGITS), text)


def prepare(text, lexicon):
    if not isinstance(text, str) or not text.strip():
        raise ValueError('Narration must not be blank')
    if not isinstance(lexicon, dict):
        raise ValueError('Lexicon must map exact written terms to spoken/notes objects')
    for term, entry in lexicon.items():
        if not term or not isinstance(entry, dict) or not isinstance(entry.get('spoken'), str) or not entry['spoken'].strip():
            raise ValueError('Each term needs a nonempty spoken form; keep natural English words whole')
    lexicon = dict(lexicon)
    for match in YEAR.finditer(text):
        term = match.group()+'年'
        if term[:-1] not in lexicon:
            lexicon.setdefault(term, {'spoken':spoken_years(term), 'notes':'年份逐字读，整句试听'})
    # Longest phrase first prevents a short entry from stealing a brand name.
    terms = sorted(lexicon, key=len, reverse=True)
    def term_pattern(t):
        left = r'(?<![A-Za-z0-9])' if t[0].isascii() and t[0].isalnum() else ''
        right = r'(?![A-Za-z0-9])' if t[-1].isascii() and t[-1].isalnum() else ''
        return left+re.escape(t)+right
    pattern = re.compile('|'.join(term_pattern(t) for t in terms)) if terms else None
    used, occurrences = [], []
    def replace(match):
        term = match.group()
        # Do not replace AI inside MAIL or a shorter brand inside another brand.
        a, b = match.span()
        if (term[0].isascii() and term[0].isalnum() and a and text[a-1].isascii() and text[a-1].isalnum()) or \
           (term[-1].isascii() and term[-1].isalnum() and b < len(text) and text[b].isascii() and text[b].isalnum()):
            return term
        used.append(term)
        occurrences.append({'term': term, 'start': a, 'end': b})
        return lexicon[term]['spoken']
    spoken = pattern.sub(replace, text) if pattern else text
    covered = pattern.sub(lambda m: ' ' * len(m.group()) if m.group() in used else m.group(), text) if pattern else text
    unknown = sorted(set(re.findall(r'[A-Za-z][A-Za-z0-9.+_-]*|\d+(?:[.,:/-]\d+)*(?:%|％|[万亿年月日元倍])?', covered)))
    suspicious = []
    if re.search(r'(?:[A-Za-z][，,、。\s]+){3,}[A-Za-z]', spoken):
        suspicious.append('Possible letter-by-letter pronunciation: review abbreviations; never split ordinary English brands into syllables')
    rows = [{'term': t, 'spoken': lexicon[t]['spoken'], 'notes': lexicon[t].get('notes', '')} for t in dict.fromkeys(used)]
    return {'spoken_text': spoken, 'terms': rows, 'unresolved_terms': unknown,
            'warnings': suspicious, 'ready_for_synthesis': not unknown,
            'ready_for_synthesis_scope': 'text_coverage_only',
            'notes_usage': 'documentation_only_not_tts_phoneme_or_ssml_control',
            'script_sha256': hashlib.sha256(text.encode()).hexdigest(),
            'spoken_sha256': hashlib.sha256(spoken.encode()).hexdigest(),
            'listening_required': True, 'pronunciation_verified': False,
            **sentence_sample(text, lexicon, occurrences, [row['term'] for row in rows])}


def check_listening(plan, audio, record, base):
    """A recorded listening conclusion, never automated acoustic proof."""
    errors = []
    if not plan.get('ready_for_synthesis'):
        errors.append('Unresolved pronunciation terms')
    if record.get('audio_sha256') != digest(audio):
        errors.append('Listening record is not bound to this exact final audio')
    if record.get('spoken_sha256') != plan.get('spoken_sha256'):
        errors.append('Narration changed after listening')
    if record.get('method') not in ['human_direct_playback', 'direct_audio_inspection_interface'] or \
       record.get('scope') != 'full_final_track' or record.get('verdict') != 'no_unresolved_pronunciation_issue':
        errors.append('Full-track direct listening with a resolved pronunciation verdict required')
    checks = record.get('checks')
    for name in ('pronunciation', 'term_fluency', 'voice_consistency'):
        if not isinstance(checks, dict) or checks.get(name) != 'passed':
            errors.append(f'Listening check {name} must be passed')
    if not record.get('reviewer') or not record.get('performed_at'):
        errors.append('Listening reviewer/time missing')
    if set(record.get('reviewed_terms', [])) != {r['term'] for r in plan.get('terms', [])}:
        errors.append('Review every pronunciation term')
    ref = record.get('evidence', {})
    p = Path(base) / ref.get('path', '')
    if not p.is_file() or digest(p) != ref.get('sha256'):
        errors.append('Listening evidence absent or stale')
    if record.get('unresolved_items') != []:
        errors.append('Unresolved listening issues remain')
    return {'record_validated': not errors, 'issues': errors, 'audio_quality_automatically_certified': False}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--text', type=Path, required=True)
    ap.add_argument('--lexicon', type=Path, required=True)
    ap.add_argument('--output-dir', type=Path, required=True)
    args = ap.parse_args()
    plan = prepare(args.text.read_text(), json.loads(args.lexicon.read_text()))
    args.output_dir.mkdir(parents=True, exist_ok=False)
    (args.output_dir / 'spoken.txt').write_text(plan['spoken_text'])
    (args.output_dir / 'pronunciation.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2)+'\n')
    (args.output_dir / 'sample.txt').write_text(plan['sample_text'])
    fields = ('ready_for_synthesis', 'ready_for_synthesis_scope', 'unresolved_terms',
              'warnings', 'pronunciation_verified', 'listening_required', 'notes_usage',
              'sample_covered_terms', 'sample_uncovered_terms', 'sample_coverage_complete')
    print(json.dumps({key: plan[key] for key in fields}, ensure_ascii=False))
    return 0 if plan['ready_for_synthesis'] and plan['sample_coverage_complete'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
