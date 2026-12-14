const fs = require('fs');
const d = require('docx');
const { Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType, AlignmentType, BorderStyle, ImageRun, VerticalAlign } = d;
const NAVY = "1F2A37", ACC = "2563EB", GRIS = "6B7280", CLAIR = "EEF2F7", F = "Calibri";
const W = 9638;
const t = (text, o = {}) => new TextRun({ text, font: o.font || F, size: o.size || 22, bold: o.bold, italics: o.it, color: o.color, characterSpacing: o.sp });
const p = (runs, o = {}) => new Paragraph({ children: Array.isArray(runs) ? runs : [runs], alignment: o.align,
  spacing: o.noLine ? { before: o.before || 0, after: o.after ?? 0 } : { before: o.before || 0, after: o.after ?? 80, line: o.line || 264 }, border: o.border, keepNext: o.keepNext, keepLines: o.keepLines,
  numbering: o.num ? { reference: o.num, level: 0, instance: o.inst } : undefined, indent: o.indent, heading: o.heading, pageBreakBefore: o.pbb, shading: o.shading });
const none = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
const noBorders = { top: none, bottom: none, left: none, right: none, insideHorizontal: none, insideVertical: none };
const img = (path, wcm, type) => { const buf = fs.readFileSync(path); const { w, h } = dims(path);
  const wpx = wcm / 2.54 * 96; return new ImageRun({ type, data: buf, transformation: { width: wpx, height: wpx * h / w } }); };
function dims(path) { const b = fs.readFileSync(path);
  if (b[0] === 0x89) return { w: b.readUInt32BE(16), h: b.readUInt32BE(20) };
  let i = 2; while (i < b.length) { const m = b[i + 1], len = b.readUInt16BE(i + 2);
    if (m >= 0xC0 && m <= 0xC3) return { h: b.readUInt16BE(i + 5), w: b.readUInt16BE(i + 7) }; i += 2 + len; } }

// En-tête officiel : logo UAC | textes | logo IMSP
function enteteOfficiel() {
  const LW = 1700, MW = W - 2 * LW;
  const c = (txt, sz, col, after = 30) => p(t(txt, { size: sz, bold: true, color: col }), { align: AlignmentType.CENTER, after, line: 240 });
  const sep = p(t("★ ★ ★", { size: 14, color: "9CA3AF" }), { align: AlignmentType.CENTER, after: 30, line: 240 });
  const cellImg = (path, type) => new TableCell({ width: { size: LW, type: WidthType.DXA }, borders: noBorders, verticalAlign: VerticalAlign.CENTER,
    children: [p(img(path, 2.6, type), { align: AlignmentType.CENTER, noLine: true })] });
  return [new Table({ width: { size: W, type: WidthType.DXA }, columnWidths: [LW, MW, LW], borders: noBorders,
    rows: [new TableRow({ children: [
      cellImg(__dirname + "/img/logo_uac.jpg", "jpg"),
      new TableCell({ width: { size: MW, type: WidthType.DXA }, borders: noBorders, verticalAlign: VerticalAlign.CENTER, children: [
        c("RÉPUBLIQUE DU BÉNIN", 30, NAVY), sep,
        c("MINISTÈRE DE L'ENSEIGNEMENT SUPÉRIEUR, DE LA RECHERCHE SCIENTIFIQUE ET DE LA TECHNOLOGIE", 22, NAVY), sep,
        c("UNIVERSITÉ D'ABOMEY-CALAVI", 28, NAVY), sep,
        c("INSTITUT DE MATHÉMATIQUES ET DE SCIENCES PHYSIQUES", 25, ACC, 0) ] }),
      cellImg(__dirname + "/img/logo_imsp.png", "png") ] })] }),
    p(t(""), { after: 0, border: { bottom: { style: BorderStyle.SINGLE, size: 8, color: ACC, space: 6 } } }) ];
}
function bandeau(sur, titre, sous) {
  return new Table({ width: { size: W, type: WidthType.DXA }, columnWidths: [W], borders: noBorders,
    rows: [new TableRow({ children: [new TableCell({ width: { size: W, type: WidthType.DXA }, shading: { type: ShadingType.CLEAR, fill: NAVY, color: "auto" },
      margins: { top: 500, bottom: 500, left: 500, right: 500 }, children: [
        p(t(sur, { size: 22, bold: true, color: "93C5FD", sp: 40 }), { after: 280 }),
        p(t(titre, { size: 56, bold: true, color: "FFFFFF" }), { after: 160, line: 240 }),
        p(t(sous, { size: 26, color: "E5E7EB" }), { after: 0, line: 300 }) ] })] })] });
}
function infos(lignes) {
  const ligne = (lab, val) => new TableRow({ children: [
    new TableCell({ width: { size: 2600, type: WidthType.DXA }, borders: noBorders, margins: { top: 60, bottom: 60 },
      children: [p(t(lab, { size: 20, bold: true, color: GRIS }), { after: 0 })] }),
    new TableCell({ width: { size: W - 2600, type: WidthType.DXA }, borders: noBorders, margins: { top: 60, bottom: 60 },
      children: (Array.isArray(val) ? val : [val]).map(v => p(t(v, { size: 22, color: NAVY, bold: true }), { after: 0 })) }) ] });
  return new Table({ width: { size: W, type: WidthType.DXA }, columnWidths: [2600, W - 2600], borders: noBorders, rows: lignes.map(([a, b]) => ligne(a, b)) });
}
function pied() { return [
  p(t("Projet SmartGrid Analytics : du stockage NoSQL des compteurs intelligents à l'informatique décisionnelle", { size: 18, it: true, color: GRIS }),
    { align: AlignmentType.CENTER, after: 40, border: { top: { style: BorderStyle.SINGLE, size: 4, color: "D1D5DB", space: 8 } } }),
  p(t("Année académique 2026-2027", { size: 20, bold: true, color: NAVY }), { align: AlignmentType.CENTER, after: 0 }) ]; }
module.exports = { d, t, p, img, none, noBorders, enteteOfficiel, bandeau, infos, pied, NAVY, ACC, GRIS, CLAIR, F, W };
