// Report builder: Markdown -> styled HTML for WeasyPrint.
// Adds cover page, auto TOC with page numbers, and callout blocks (:fail/:fix).
// Usage: node build_report.js <input.md> <output.html>
const fs = require('fs');
const path = require('path');

const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

function inline(s) {
  s = esc(s);
  s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
  s = s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
  s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2">$1</a>');
  return s;
}

const slug = s => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);
const headings = [];

function render(md) {
  const lines = md.replace(/\r\n/g, '\n').split('\n');
  const out = [];
  let i = 0;
  const listStack = [];
  const closeLists = () => { while (listStack.length) out.push(`</${listStack.pop()}>`); };

  while (i < lines.length) {
    const line = lines[i];

    // callout blocks
    if (/^:::/.test(line)) {
      closeLists();
      const kind = line.slice(3).trim();
      const buf = [];
      i++;
      while (i < lines.length && lines[i].trim() !== ':::') { buf.push(lines[i]); i++; }
      i++;
      const inner = render(buf.join('\n'));
      if (kind === 'fail') {
        out.push(`<div class="fail"><div class="callout-label">Glaring points of failure</div>${inner}</div>`);
      } else if (kind === 'fix') {
        out.push(`<div class="fix"><div class="callout-label">What would make it investable</div>${inner}</div>`);
      } else {
        out.push(`<div class="note">${inner}</div>`);
      }
      continue;
    }

    // fenced code
    if (/^```/.test(line)) {
      closeLists(); i++;
      const buf = [];
      while (i < lines.length && !/^```/.test(lines[i])) { buf.push(lines[i]); i++; }
      i++;
      out.push('<pre><code>' + esc(buf.join('\n')) + '</code></pre>');
      continue;
    }

    // table
    if (/^\s*\|/.test(line) && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
      closeLists();
      const rows = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) { rows.push(lines[i]); i++; }
      const cells = r => r.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim());
      const head = cells(rows[0]);
      let html = '<table><thead><tr>' + head.map(c => `<th>${inline(c)}</th>`).join('') + '</tr></thead><tbody>';
      for (let r = 2; r < rows.length; r++) {
        html += '<tr>' + cells(rows[r]).map(c => `<td>${inline(c)}</td>`).join('') + '</tr>';
      }
      out.push(html + '</tbody></table>');
      continue;
    }

    // headings
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    if (h) {
      closeLists();
      const level = h[1].length;
      const text = h[2];
      let id = '';
      if (level === 1) {
        id = 'sec-' + slug(text);
        headings.push({ id, text });
      }
      out.push(`<h${level}${id ? ` id="${id}"` : ''}>${inline(text)}</h${level}>`);
      i++;
      continue;
    }

    // hr
    if (/^\s*---+\s*$/.test(line)) { closeLists(); out.push('<hr>'); i++; continue; }

    // blockquote
    if (/^\s*>\s?/.test(line)) {
      closeLists();
      const buf = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) { buf.push(lines[i].replace(/^\s*>\s?/, '')); i++; }
      out.push('<blockquote>' + buf.map(b => `<p>${inline(b)}</p>`).join('') + '</blockquote>');
      continue;
    }

    // lists
    const ul = line.match(/^\s*[-*]\s+(.*)$/);
    const ol = line.match(/^\s*\d+\.\s+(.*)$/);
    if (ul || ol) {
      const tag = ul ? 'ul' : 'ol';
      if (!listStack.length || listStack[listStack.length - 1] !== tag) {
        closeLists(); listStack.push(tag); out.push(`<${tag}>`);
      }
      let item = (ul || ol)[1];
      item = item.replace(/^\[ \]\s+/, '☐ ');
      out.push(`<li>${inline(item)}</li>`);
      i++;
      continue;
    }

    if (/^\s*$/.test(line)) { closeLists(); i++; continue; }

    closeLists();
    out.push(`<p>${inline(line)}</p>`);
    i++;
  }
  closeLists();
  return out.join('\n');
}

// ---- load + split cover block ----
const input = path.resolve(process.argv[2]);
const output = path.resolve(process.argv[3] || input.replace(/\.\w+$/, '.html'));
let md = fs.readFileSync(input, 'utf8').replace(/\r\n/g, '\n');

let cover = { eyebrow: '', title: 'Report', subtitle: '', meta1: '', meta2: '', meta3: '' };
const cm = md.match(/^:::cover\n([\s\S]*?)\n:::\n?/m);
if (cm) {
  cm[1].split('\n').forEach(l => {
    const m = l.match(/^(\w+):\s*(.*)$/);
    if (m) cover[m[1]] = m[2];
  });
  md = md.replace(cm[0], '');
}

const body = render(md);

const tocItems = headings.map(hh =>
  `<li><a href="#${hh.id}">${hh.text.replace(/^\d+\.\s*/, '')}</a></li>`
).join('\n');

const coverHTML = `
<section class="cover">
  <div class="cover-eyebrow">${esc(cover.eyebrow)}</div>
  <h1 class="cover-title">${esc(cover.title)}</h1>
  <div class="cover-rule"></div>
  <p class="cover-sub">${esc(cover.subtitle)}</p>
  <div class="cover-meta">
    <div>${esc(cover.meta1)}</div>
    <div>${esc(cover.meta2)}</div>
    <div class="muted">${esc(cover.meta3)}</div>
  </div>
  <div class="cover-foot">Confidential · Internal decision document</div>
</section>`;

const tocHTML = `
<section class="toc">
  <h2 class="toc-title">Contents</h2>
  <ol>${tocItems}</ol>
</section>`;

const css = `
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; }
  body { font-family: 'DejaVu Sans', 'Inter', Arial, sans-serif; color: #1c2620; line-height: 1.52; font-size: 9.4pt; }

  @page { size: letter; margin: 16mm 15mm 18mm 15mm;
    @bottom-left { content: "Africa Project Portfolio Review · Dec 2026"; font-size: 7.5pt; color: #8a938c; }
    @bottom-right { content: counter(page); font-size: 8pt; color: #0f3d2e; font-weight: 700; }
  }
  @page cover { size: letter; margin: 0; background: #0f3d2e;
    @bottom-left { content: none; } @bottom-right { content: none; }
  }

  /* ---------- cover ---------- */
  .cover { page: cover; height: 274mm; background: #0f3d2e; color: #fff;
           padding: 38mm 22mm 22mm 22mm; position: relative; page-break-after: always; overflow: hidden; }
  .cover-eyebrow { font-size: 8.5pt; letter-spacing: 0.22em; color: #a7c4b5; font-weight: 700; }
  .cover-title { font-size: 34pt; line-height: 1.08; font-weight: 800; margin: 18mm 0 0 0;
                 border: none; padding: 0; color: #fff; letter-spacing: -0.5pt;
                 page-break-before: avoid; }
  .cover-rule { width: 46mm; height: 2.2mm; background: #d97706; margin: 9mm 0 9mm 0; }
  .cover-sub { font-size: 13.5pt; line-height: 1.45; color: #e7efe9; margin: 0; max-width: 148mm; }
  .cover-meta { position: absolute; bottom: 34mm; left: 22mm; right: 22mm;
                border-top: 1px solid #3d6b56; padding-top: 7mm; font-size: 10pt; color: #d7e5dc; }
  .cover-meta div { margin: 2mm 0; }
  .cover-meta .muted { color: #9db8a9; font-size: 9pt; }
  .cover-foot { position: absolute; bottom: 16mm; left: 22mm; font-size: 8pt;
                letter-spacing: 0.12em; color: #7fa38f; text-transform: uppercase; }

  /* ---------- toc ---------- */
  .toc { }
  .toc-title { font-size: 16pt; font-weight: 800; color: #0f3d2e; margin: 0 0 8mm 0;
               border-bottom: 2px solid #d97706; padding-bottom: 3mm; }
  .toc ol { list-style: none; padding: 0; margin: 0; }
  .toc li { border-bottom: 1px dotted #cdd6d0; padding: 3.2mm 0; font-size: 10pt; }
  .toc a { color: #1c2620; text-decoration: none; }
  .toc a::after { content: target-counter(attr(href), page); float: right; font-weight: 700; color: #0f3d2e; }

  /* ---------- body ---------- */
  h1 { font-size: 18.5pt; font-weight: 800; color: #0f3d2e; margin: 0 0 5mm 0;
       padding-bottom: 2.5mm; border-bottom: 2.5px solid #d97706;
       page-break-before: always; page-break-after: avoid; }
  h2 { font-size: 12.5pt; font-weight: 800; color: #14533d; margin: 7mm 0 2.5mm 0;
       page-break-after: avoid; }
  h3 { font-size: 10.6pt; font-weight: 700; color: #1c2620; margin: 5mm 0 2mm 0; page-break-after: avoid; }
  h4 { font-size: 9.6pt; font-weight: 700; margin: 4mm 0 1.5mm 0; }
  p { margin: 0 0 2.4mm 0; text-align: left; }
  strong { color: #0b1712; }

  table { width: 100%; border-collapse: collapse; margin: 2.5mm 0 5mm 0; font-size: 8.4pt;
          page-break-inside: auto; }
  thead { display: table-header-group; }
  tr { page-break-inside: avoid; }
  th { background: #eef4f0; border: 1px solid #cfdcd4; padding: 2.2mm 2.4mm;
       text-align: left; font-weight: 700; color: #0f3d2e; font-size: 8.2pt; }
  td { border: 1px solid #dde5e0; padding: 1.9mm 2.4mm; vertical-align: top; }
  tbody tr:nth-child(even) td { background: #fafbfa; }

  ul, ol { margin: 1.5mm 0 3mm 0; padding-left: 5.5mm; }
  li { margin: 0.9mm 0; }

  code { background: #f1f4f2; padding: 0.3mm 1.2mm; border-radius: 1mm;
         font-family: 'DejaVu Sans Mono', monospace; font-size: 8.3pt; color: #22473a; }
  td code { word-break: break-all; }
  pre { background: #f6f8f7; border: 1px solid #dde5e0; border-radius: 1.5mm;
        padding: 3mm; font-size: 8pt; page-break-inside: avoid; }
  pre code { background: none; padding: 0; }
  hr { border: none; border-top: 1px solid #dde5e0; margin: 5mm 0; }

  blockquote { border-left: 3px solid #d97706; background: #fffbf2; margin: 3mm 0;
               padding: 2.5mm 4mm; color: #3f3f46; page-break-inside: avoid; }
  blockquote p { margin: 1mm 0; }

  /* ---------- callouts ---------- */
  .fail { background: #fdf3f3; border: 1px solid #f3c9c9; border-left: 4.5px solid #b91c1c;
          padding: 3.2mm 4.5mm 3.2mm 4.5mm; margin: 4mm 0 5mm 0; page-break-inside: auto; }
  .fail .callout-label { font-size: 7.4pt; letter-spacing: 0.16em; text-transform: uppercase;
                         color: #991b1b; font-weight: 800; margin-bottom: 1.8mm; }
  .fail p, .fail li { color: #4a0f0f; }
  .fail strong { color: #7f1d1d; }
  .fail ul { margin: 1mm 0 0 0; }

  .fix { background: #f0faf4; border: 1px solid #c6e6d4; border-left: 4.5px solid #047857;
         padding: 3.2mm 4.5mm; margin: 3mm 0 5mm 0; page-break-inside: avoid; }
  .fix .callout-label { font-size: 7.4pt; letter-spacing: 0.16em; text-transform: uppercase;
                        color: #065f46; font-weight: 800; margin-bottom: 1.8mm; }
  .fix p { margin: 0; }
  .fix strong { color: #064e3b; }

  .note { background: #f4f6f9; border-left: 3px solid #64748b; padding: 2.5mm 4mm; margin: 3mm 0; }
`;

fs.writeFileSync(output,
`<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<title>${esc(cover.title)}</title>
<meta name="author" content="Jambot">
<meta name="description" content="${esc(cover.subtitle)}">
<style>${css}</style></head>
<body>
${coverHTML}
${tocHTML}
${body}
</body></html>`);

console.log('HTML written:', output, '(' + headings.length + ' sections)');
