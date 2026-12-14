const fs = require('fs');
const C = require('./common');
const { d, t, p, noBorders, none, NAVY, ACC, GRIS, W } = C;
const { Document, Packer, Paragraph, Table, TableRow, TableCell, WidthType, ShadingType, AlignmentType, BorderStyle, PageBreak, Footer, LevelFormat, VerticalAlign } = d;

const garde = [
  ...C.enteteOfficiel(),
  p(t(""), { after: 900 }),
  C.bandeau("NOTE DE SYNTHÈSE", "SmartGrid Analytics", "Demande, recettes, qualité de service et pertes : bilan 2025 et recommandations"),
  p(t(""), { after: 800 }),
  C.infos([["RÉALISÉE PAR", ["DAKO Ulrich", "SOMALON Marie-Grégory"]], ["PÉRIMÈTRE", "2 000 compteurs intelligents, juillet 2024 – décembre 2025"],
           ["DATE", "Décembre 2026"], ["FILIÈRE", "Master 2 Data Science · Système informatique et Big Data Analytics"]]),
  p(t(""), { after: 2000 }),
  ...C.pied(),
  new Paragraph({ children: [new PageBreak()] }),
];

const titre = (txt) => p(t(txt.toUpperCase(), { size: 21, bold: true, color: ACC, sp: 20 }),
  { before: 200, after: 80, keepNext: true, border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: "D1D5DB", space: 2 } } });
const message = new Table({ width: { size: W, type: WidthType.DXA }, columnWidths: [W], borders: noBorders,
  rows: [new TableRow({ children: [new TableCell({ width: { size: W, type: WidthType.DXA },
    shading: { type: ShadingType.CLEAR, fill: NAVY, color: "auto" }, margins: { top: 120, bottom: 120, left: 200, right: 200 },
    children: [p([t("En bref. ", { bold: true, color: "93C5FD" }),
      t("La demande progresse et les recettes suivent, mais chaque client a perdu 22,4 h de courant en 2025, au-dessus de l'objectif de 20 h. Trois leviers ciblés peuvent corriger la trajectoire : maintenance de six quartiers, tarif du soir pour les ménages, contrôle de 58 compteurs.", { color: "FFFFFF" })], { after: 0, line: 276 })] })] })] });
const COL = [3100, 2350, 1700, 2488];
const statut = { ok: ["Conforme", "15803D", "DCFCE7"], warn: ["À surveiller", "B45309", "FEF3C7"], act: ["À traiter", "B91C1C", "FEE2E2"], na: ["—", GRIS, "FFFFFF"] };
const cell = (txt, w, o = {}) => new TableCell({ width: { size: w, type: WidthType.DXA }, verticalAlign: VerticalAlign.CENTER,
  shading: { type: ShadingType.CLEAR, fill: o.fill || "FFFFFF", color: "auto" }, margins: { top: 50, bottom: 50, left: 100, right: 100 },
  borders: { top: none, left: none, right: none, bottom: { style: BorderStyle.SINGLE, size: 4, color: "E5E7EB" } },
  children: [p(t(txt, { size: 19, bold: o.bold, color: o.color || "111827" }), { after: 0, align: o.align })] });
const lignes = [
  ["Consommation", "14 727 MWh (+4,6 %)", "+2 à +8 %", "ok"],
  ["Chiffre d'affaires estimé", "1 672 M FCFA", "—", "na"],
  ["SAIDI : heures de coupure par client", "22,4 h", "20 h", "warn"],
  ["SAIFI : coupures par client", "14,7", "12", "warn"],
  ["Part des heures creuses", "17,5 %", "20 %", "warn"],
  ["Compteurs à contrôler", "58 en 18 mois (2,9 %)", "< 0,5 % par mois", "act"],
];
const kpi = new Table({ width: { size: W, type: WidthType.DXA }, columnWidths: COL,
  rows: [ new TableRow({ tableHeader: true, children: ["Indicateur 2025", "Valeur", "Objectif", "Statut"].map((h, i) =>
      cell(h, COL[i], { bold: true, color: "FFFFFF", fill: NAVY, align: i ? AlignmentType.CENTER : undefined })) }),
    ...lignes.map(([a, b, c, s]) => new TableRow({ children: [
      cell(a, COL[0]), cell(b, COL[1], { bold: true, align: AlignmentType.CENTER }), cell(c, COL[2], { align: AlignmentType.CENTER, color: GRIS }),
      cell(statut[s][0], COL[3], { bold: true, color: statut[s][1], fill: statut[s][2], align: AlignmentType.CENTER }) ] })) ] });
const puce = (gras, reste, ref) => p([t(gras, { bold: true, color: NAVY, size: 21 }), t(reste, { size: 21 })], { num: ref, after: 50, line: 259 });

const note = [
  p([t("SmartGrid Analytics", { size: 30, bold: true, color: NAVY })], { after: 0 }),
  p(t("Note de synthèse à l'attention du Directeur général", { size: 21, color: GRIS }), { after: 160 }),
  message,
  titre("Chiffres clés 2025"), kpi,
  p(t("Comparaison sur un an : second semestre 2025 par rapport au second semestre 2024. Objectifs et seuils proposés comme hypothèses de travail.", { size: 17, it: true, color: GRIS }), { before: 40, after: 0 }),
  titre("Constats"),
  puce("Coupures concentrées. ", "Six quartiers (Attakè, Fidjrossè, Jéricho, Tankpè, Ganhi, Vèdoko) cumulent 41 % des minutes de coupure. Le Littoral pèse 39 % de la consommation, avec le SAIDI le plus élevé (24,8 h).", "constats"),
  puce("Effet de la saison des pluies. ", "Environ 1 700 coupures par mois en saison sèche, près de 3 000 en mai, juin et octobre.", "constats"),
  puce("Pointe du soir portée par les ménages. ", "Vers 20 h, un ménage consomme 1,9 fois sa moyenne ; seules 17,5 % de l'énergie passent en heures creuses.", "constats"),
  puce("Pertes repérables. ", "58 compteurs voient leur consommation s'effondrer alors que la tension reste normale : fraude ou compteur défaillant. La règle de détection retenue repère 96,7 % des cas tests sans fausse alerte.", "constats"),
  titre("Décisions proposées"),
  puce("Maintenance préventive ", "des six quartiers fragiles avant chaque saison des pluies (mars, septembre), pour ramener le SAIDI vers 20 h.", "reco"),
  puce("Offre tarifaire « soir » pour les ménages ", "et campagne d'information, pour atteindre 20 % de consommation en heures creuses.", "reco"),
  puce("Tournée de contrôle des 58 compteurs, ", "par ordre de baisse, puis suivi hebdomadaire sur le tableau de bord opérationnel.", "reco"),
  puce("Validation des seuils ", "(20 h, 12 coupures, 20 % d'heures creuses), proposés comme hypothèses de travail.", "reco"),
  titre("Limites de l'analyse"),
  p(t("Données simulées : elles valident la méthode, pas l'état réel du réseau. La comparaison sur un an ne couvre que le second semestre. 419 coupures ont une durée estimée (± 30 min) et 0,3 % des mesures sont interpolées. Le chiffre d'affaires est estimé hors abonnements et taxes.", { size: 19, color: "374151" }), { after: 0, line: 252 }),
];

const doc = new Document({
  creator: "DAKO Ulrich, SOMALON Marie-Grégory", title: "Note de synthèse SmartGrid Analytics",
  styles: { default: { document: { run: { font: C.F, size: 22 } } } },
  numbering: { config: [
    { reference: "constats", levels: [{ level: 0, format: LevelFormat.BULLET, text: "▪", alignment: AlignmentType.LEFT,
      style: { run: { color: ACC }, paragraph: { indent: { left: 360, hanging: 260 } } } }] },
    { reference: "reco", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
      style: { run: { color: ACC, bold: true }, paragraph: { indent: { left: 360, hanging: 300 } } } }] } ] },
  sections: [{
    properties: { titlePage: true, page: { size: { width: 11906, height: 16838 }, margin: { top: 900, bottom: 850, left: 1134, right: 1134, footer: 420 } } },
    footers: { first: new Footer({ children: [p(t(""))] }),
      default: new Footer({ children: [p(t("SmartGrid Analytics · Note de synthèse · DAKO U. & SOMALON M.-G. · IMSP 2026-2027", { size: 16, color: GRIS }), { align: AlignmentType.CENTER, after: 0 })] }) },
    children: [...garde, ...note] }],
});
Packer.toBuffer(doc).then(b => fs.writeFileSync("out/Note_synthese_DG_SmartGrid.docx", b));
