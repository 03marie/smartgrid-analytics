const fs = require('fs');
const C = require('./common');
const { d, t, p, noBorders, none, NAVY, ACC, GRIS, W } = C;
const { Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType, AlignmentType, BorderStyle, PageBreak,
  Footer, PageNumber, LevelFormat, VerticalAlign, HeadingLevel, TabStopType, TabStopPosition, PositionalTab, PositionalTabAlignment,
  PositionalTabRelativeTo, PositionalTabLeader } = d;
const pages = fs.existsSync('pages.json') ? JSON.parse(fs.readFileSync('pages.json')) : {};
const md = fs.readFileSync('rapport.md', 'utf8').split('\n');

function inline(s, base = {}) {
  const out = [];
  for (const part of s.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/)) {
    if (!part) continue;
    if (part.startsWith('**')) out.push(t(part.slice(2, -2), { ...base, bold: true }));
    else if (part.startsWith('`')) out.push(t(part.slice(1, -1), { ...base, font: 'Consolas', size: (base.size || 22) - 2, color: '9A3412' }));
    else if (part.startsWith('*') && part.length > 2) out.push(t(part.slice(1, -1), { ...base, it: true }));
    else out.push(t(part, base));
  }
  return out;
}
const heads = []; let listInst = 0; let figN = 0;
const body = [];
function table(rows) {
  const n = rows[0].length;
  const len = Array.from({ length: n }, (_, j) => Math.max(Math.max(...rows.map(r => Math.min((r[j] || '').replace(/[`*]/g, '').length, 60))), Math.max(...rows[0][j].split(' ').map(w => w.length)) + 4, 10) + 6);
  const tot = len.reduce((a, b) => a + b, 0); let widths = len.map(l => Math.round(W * l / tot));
  widths[n - 1] += W - widths.reduce((a, b) => a + b, 0);
  const sz = n >= 5 ? 17 : 19;
  return new Table({ width: { size: W, type: WidthType.DXA }, columnWidths: widths,
    rows: rows.map((r, i) => new TableRow({ tableHeader: i === 0, cantSplit: true, children: r.map((c, j) => new TableCell({
      width: { size: widths[j], type: WidthType.DXA }, verticalAlign: VerticalAlign.CENTER,
      shading: { type: ShadingType.CLEAR, fill: i === 0 ? NAVY : (i % 2 ? 'FFFFFF' : 'F3F6FA'), color: 'auto' },
      margins: { top: 45, bottom: 45, left: 90, right: 90 },
      borders: { top: none, left: none, right: none, bottom: { style: BorderStyle.SINGLE, size: 4, color: 'E5E7EB' } },
      children: [p(inline(c, { size: sz, color: i === 0 ? 'FFFFFF' : '1F2937', bold: i === 0 || undefined }), { after: 0, line: 240, keepNext: i < rows.length - 1 && rows.length <= 12 })] })) })) });
}
for (let i = 0; i < md.length; i++) {
  const l = md[i];
  if (!l.trim()) continue;
  if (l.startsWith('# ')) { const h = l.slice(2); heads.push([1, h]);
    body.push(p(t(h, { size: 32, bold: true, color: NAVY }), { heading: HeadingLevel.HEADING_1, before: 360, after: 140, keepNext: true,
      border: { bottom: { style: BorderStyle.SINGLE, size: 8, color: ACC, space: 4 } } })); continue; }
  if (l.startsWith('## ')) { const h = l.slice(3); heads.push([2, h]);
    body.push(p(t(h, { size: 25, bold: true, color: ACC }), { heading: HeadingLevel.HEADING_2, before: 220, after: 90, keepNext: true })); continue; }
  if (l.startsWith('![')) { const m = l.match(/!\[(.*)\]\((.*)\|(.*)\)/); figN++;
    const type = m[2].endsWith('.jpg') ? 'jpg' : 'png';
    body.push(p(C.img(m[2], parseFloat(m[3]), type), { align: AlignmentType.CENTER, before: 120, after: 40, keepNext: true, noLine: true }));
    body.push(p(t(m[1], { size: 18, it: true, color: GRIS }), { align: AlignmentType.CENTER, after: 160 })); continue; }
  if (l.startsWith('|')) { const rows = [];
    while (i < md.length && md[i].startsWith('|')) { const cells = md[i].split('|').slice(1, -1).map(s => s.trim());
      if (!cells.every(c => /^-+$/.test(c))) rows.push(cells); i++; }
    i--; body.push(table(rows)); body.push(p(t(''), { after: 60 })); continue; }
  if (l.startsWith('- ')) { body.push(p(inline(l.slice(2)), { num: 'puce', after: 60 })); continue; }
  if (/^\d+\. /.test(l)) { if (!/^\d+\. /.test(md[i - 1] || '')) listInst++;
    body.push(p(inline(l.replace(/^\d+\. /, '')), { num: 'liste', inst: listInst, after: 60 })); continue; }
  body.push(p(inline(l), { after: 110, align: AlignmentType.JUSTIFIED }));
}
// Sommaire
const som = [p(t('Sommaire', { size: 32, bold: true, color: NAVY }), { after: 200, border: { bottom: { style: BorderStyle.SINGLE, size: 8, color: ACC, space: 4 } } })];
for (const [lv, h] of heads) {
  som.push(new Paragraph({ spacing: { before: lv === 1 ? 120 : 0, after: 40 }, indent: { left: lv === 1 ? 0 : 400 },
    tabStops: [{ type: TabStopType.RIGHT, position: W, leader: 'dot' }],
    children: [t(h, { size: lv === 1 ? 22 : 20, bold: lv === 1, color: lv === 1 ? NAVY : '374151' }),
      new TextRun({ children: [new d.Tab()], font: C.F, size: 20, color: '9CA3AF' }),
      t(String(pages[h] || '…'), { size: lv === 1 ? 22 : 20, bold: lv === 1, color: NAVY })] }));
}
const garde = [
  ...C.enteteOfficiel(),
  p(t(''), { after: 800 }),
  C.bandeau('RAPPORT DE PROJET', 'SmartGrid Analytics', "Du stockage NoSQL des compteurs intelligents à l'informatique décisionnelle"),
  p(t(''), { after: 700 }),
  C.infos([['RÉALISÉ PAR', ['DAKO Ulrich', 'SOMALON Marie-Grégory']], ['FILIÈRE', 'Master 2 Data Science · Système informatique et Big Data Analytics'],
           ['PÉRIMÈTRE', '2 000 compteurs intelligents, juillet 2024 – décembre 2025'], ['DATE', 'Décembre 2026']]),
  p(t(''), { after: 1700 }),
  p(t("Année académique 2026-2027", { size: 22, bold: true, color: NAVY }), { align: AlignmentType.CENTER, after: 0,
    border: { top: { style: BorderStyle.SINGLE, size: 4, color: 'D1D5DB', space: 8 } } }),
  new Paragraph({ children: [new PageBreak()] }),
];
const doc = new Document({
  creator: 'DAKO Ulrich, SOMALON Marie-Grégory', title: 'Rapport de projet SmartGrid Analytics',
  styles: { default: { document: { run: { font: C.F, size: 22 } } },
    paragraphStyles: [
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: C.F, size: 32, bold: true, color: NAVY }, paragraph: { spacing: { before: 360, after: 140 }, keepNext: true, outlineLevel: 0 } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: C.F, size: 25, bold: true, color: ACC }, paragraph: { spacing: { before: 220, after: 90 }, keepNext: true, outlineLevel: 1 } } ] },
  numbering: { config: [
    { reference: 'puce', levels: [{ level: 0, format: LevelFormat.BULLET, text: '▪', alignment: AlignmentType.LEFT, style: { run: { color: ACC }, paragraph: { indent: { left: 400, hanging: 260 } } } }] },
    { reference: 'liste', levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT, style: { run: { color: ACC, bold: true }, paragraph: { indent: { left: 400, hanging: 300 } } } }] } ] },
  sections: [{
    properties: { titlePage: true, page: { size: { width: 11906, height: 16838 }, margin: { top: 1000, bottom: 950, left: 1134, right: 1134, footer: 450 } } },
    footers: { first: new Footer({ children: [p(t(''))] }),
      default: new Footer({ children: [new Paragraph({ tabStops: [{ type: TabStopType.RIGHT, position: W }], spacing: { after: 0 },
        border: { top: { style: BorderStyle.SINGLE, size: 4, color: 'D1D5DB', space: 4 } }, children: [t('SmartGrid Analytics · Rapport de projet · DAKO U. & SOMALON M.-G.', { size: 16, color: GRIS }),
        new TextRun({ children: [new d.Tab()] }),
        new TextRun({ children: [PageNumber.CURRENT], font: C.F, size: 18, bold: true, color: NAVY })] })] }) },
    children: [...garde, ...som, new Paragraph({ children: [new PageBreak()] }), ...body] }],
});
fs.writeFileSync('heads.json', JSON.stringify(heads.map(h => h[1])));
Packer.toBuffer(doc).then(b => fs.writeFileSync('out/Rapport_SmartGrid_Analytics.docx', b));
