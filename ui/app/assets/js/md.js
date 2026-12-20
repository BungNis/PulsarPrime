/* ===== PulsarPrime — shared Markdown renderer =====
   Compact, dependency-free, XSS-safe Markdown → HTML for AI-authored text
   (campaign World/Character blurbs + the three chat modes in play).
   Supported block subset: #..###### headings, - / * / + and 1. ordered lists,
   > blockquote, --- horizontal rule, blank-line paragraphs (single newlines → <br>).
   Inline: **bold**, *italic*, `code`, 'unspoken thought'. Everything is HTML-escaped
   FIRST so model output can never inject markup.  Exposes window.PPMarkdown.render(text). */
(function () {
  'use strict';
  function render(src) {
    const esc = (s) => String(s).replace(/[&<>]/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[m]));
    const inline = (s) => esc(s)
      .replace(/\*\*([^\n*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[^*])\*([^\n*]+)\*/g, '$1<em>$2</em>')
      // SNDUNIT 12-21 · orphan dash tokens left by old saved turns (`กกก - -* ขขข`): a token made only of -/* between spaces or the
      // paragraph edges goes (a lone `-` beside a digit stays: "10 - 12"). List bullets never reach inline().
      .replace(/(^|\s)(?:[-*]{1,3})(?:\s+[-*]{1,3})*(?=\s|$)/g, (m, pre, off, str) => {
        if (m.trim() === '-' && (/\d\s*$/.test(str.slice(0, off)) || /^\s*\d/.test(str.slice(off + m.length)))) return m;
        return "";
      })
      // MDFIX 12-21 · any `*` still left after the pair replacements has no partner (the narrator cut
      // off mid-markup, e.g. "เน้น **คำ หาย" or "-ป้าบ -*") — drop it instead of showing it raw.
      // `code` spans are skipped; list bullets / `***` rules never reach inline().
      .replace(/(`[^`\n]+`)|\*+/g, (m, code) => code !== undefined ? code : '')
      .replace(/`([^`\n]+)`/g, '<code>$1</code>')
      // 'unspoken thought' — the narrator's inner-voice convention (mature layer). The apostrophe
      // is the same character English uses inside words, so both ends are fenced rather than
      // matched loosely: an OPENING quote must follow a space or start the line and be followed by
      // non-space, and a CLOSING quote must NOT be followed by a letter or digit. That is what
      // keeps "don't"/"Sarah's" out of it — and, because the closer is rejected mid-word, it also
      // lets a thought CONTAIN one: 'I don't know' closes on the quote after know, not the one in
      // don't. Capped at ~300 chars and never crossing a line so a stray pair of apostrophes far
      // apart cannot swallow a whole paragraph.
      // The quotes stay INSIDE the span: styling is a second signal, not the only one, so a thought
      // still reads as a thought where the tint is subtle or the CSS never arrived.
      //
      // Applied OUTSIDE spoken "..." only. Live runs kept producing single quotes inside dialogue —
      // a clause being named ("มีคำนิยามเรื่อง 'ความเสียหายระหว่างขนส่ง' ที่กว้างไป"), an inn being
      // named ("โรงเตี๊ยมชื่อ 'สมอขึ้นสนิม'") — and styling those as thoughts is simply wrong: they
      // are things a character SAID. Splitting on the speech marks first is the same guard the clock
      // parser learned to use for time phrases (_QUOTED), for the same reason.
      .replace(/("[^"\n]*")|((?:^|\s)'\S[^\n]{0,300}?'(?![\p{L}\p{N}]))/gu,
               (m, spoken, thought) => spoken !== undefined ? spoken
                 : thought.replace(/^(\s?)'([\s\S]*)'$/u, '$1<span class="thought">\'$2\'</span>'));
    const lines = String(src == null ? '' : src).replace(/\r\n?/g, '\n').split('\n');
    const out = []; let list = null; let para = [];
    const closeList = () => { if (list) { out.push('</' + list + '>'); list = null; } };
    const flushPara = () => { if (para.length) { out.push('<p>' + para.map(inline).join('<br>') + '</p>'); para = []; } };
    for (const raw of lines) {
      const line = raw.replace(/\s+$/, '');
      let m;
      if (!line.trim()) { flushPara(); closeList(); continue; }
      if (/^(-{3,}|\*{3,}|_{3,})$/.test(line.trim())) { flushPara(); closeList(); out.push('<hr>'); continue; }
      if ((m = line.match(/^(#{1,6})\s+(.*)$/))) { flushPara(); closeList(); const h = m[1].length; out.push('<h' + h + '>' + inline(m[2]) + '</h' + h + '>'); continue; }
      if ((m = line.match(/^\s*[-*+]\s+(.*)$/))) { flushPara(); if (list !== 'ul') { closeList(); out.push('<ul>'); list = 'ul'; } out.push('<li>' + inline(m[1]) + '</li>'); continue; }
      if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) { flushPara(); if (list !== 'ol') { closeList(); out.push('<ol>'); list = 'ol'; } out.push('<li>' + inline(m[1]) + '</li>'); continue; }
      if ((m = line.match(/^>\s?(.*)$/))) { flushPara(); closeList(); out.push('<blockquote>' + inline(m[1]) + '</blockquote>'); continue; }
      para.push(line);
    }
    flushPara(); closeList();
    return out.join('\n');
  }
  window.PPMarkdown = { render };
})();
