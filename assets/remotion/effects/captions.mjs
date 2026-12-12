// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

const escaped = text => text.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
export function captionAtTime(captions, time) {
  return captions.find(caption => caption.start <= time && time < caption.end);
}

export function firstCaptionFrame(caption, fps, durationInFrames) {
  let frame = Math.max(0, Math.floor(caption.start * fps));
  // Compare frame time directly to preserve authored boundaries after floating-point rounding.
  if (frame / fps < caption.start) frame += 1;
  return frame < durationInFrames && frame / fps < caption.end ? frame : null;
}

function termPattern(terms) {
  const unique=[...new Set(terms.filter(Boolean))].sort((a,b)=>b.length-a.length);
  return unique.length ? new RegExp(`(${unique.map(escaped).join('|')})`, 'gi') : null;
}

export function captionText(text, options={}) {
  if (options.stripPunctuation === false || englishPrimary(text)) return text;
  // Collect overlapping matches on the original line, just as in render_captions.py.
  // Splitting at a keyword such as "3.5" first loses the sign and unit of -3.5%.
  const patterns = [
    /[-+−－]?\p{Nd}+(?:[.．/,:：–-]\p{Nd}+)*(?:[%％‰℃]|°[CF])?/giu,
    /[A-Za-z0-9]+(?:[.'’_-][A-Za-z0-9]+)*#?/g,
    termPattern([...(options.protectedTerms ?? []), ...(options.keywords ?? [])]),
  ];
  const keep = new Set();
  for (const pattern of patterns.filter(Boolean)) {
    for (const {index, 0: match} of text.matchAll(pattern)) {
      for (let i = index; i < index + match.length; i++) keep.add(i);
    }
  }
  return text.replace(/\p{P}/gu, (mark, at) => keep.has(at) ? mark : ' ')
    .replace(/[^\S\n]+/g,' ').replace(/ ?\n ?/g,'\n').trim();
}

// A monolingual English track can store its text in the primary field.
function englishPrimary(text) {
  return /[a-z]/i.test(text) && !/[\p{Script=Han}，。！？；、：]/u.test(text);
}

export function cueText(cue, options = {}) {
  return captionText(cue.text, {...options, keywords: cue.keywords ?? options.keywords,
    protectedTerms: cue.protectedTerms ?? options.protectedTerms});
}

// Assign surviving characters back to their original timed spans, including
// protected terms crossing a token boundary. New separator spaces precede the next word.
export function captionTokens(cue, options) {
  const display = cueText(cue, options);
  if (display === cue.text) return cue.tokens;
  const parts = cue.tokens.map(token => ({...token, text: ''}));
  let offset = 0, token = 0, end = cue.tokens[0].text.length, spaces = '';
  for (const char of display) {
    if (/\s/u.test(char)) { spaces += char; continue; }
    const at = cue.text.indexOf(char, offset);
    while (end <= at) end += cue.tokens[++token].text.length;
    parts[token].text += spaces + char;
    spaces = '';
    offset = at + char.length;
  }
  return parts;
}

export function captionSegments(text, options={}) {
  const pattern = termPattern(options.keywords ?? []);
  const display = captionText(text, options);
  return (pattern ? display.split(pattern) : [display])
    .map((part,i)=>({text:part,highlight:Boolean(i%2)})).filter(part=>part.text.length);
}
