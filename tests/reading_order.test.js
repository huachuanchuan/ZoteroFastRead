const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const scope = {};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../sidebar.js"), "utf8"), scope);
const order = rows => Array.from(scope.paragraphReadingOrder(rows));
const body = rows => order(rows).filter(row => !row.auxiliary).map(row => row.source);
function row(source, left, top, right, bottom, page = 1) {
  return { source, translation: "译文 " + source, page, rect: [left, top, right, bottom] };
}

test("legacy interleaved blocks stay paired and read down each column across pages", () => {
  const rows = [
    row("Research conference", .08, .04, .7, .06),
    row("Title", .17, .1, .86, .14),
    row("R1", .52, .2, .92, .39),
    row("L1", .08, .21, .48, .3),
    row("R2", .52, .42, .92, .85),
    row("L2", .08, .32, .47, .65),
    row("Permission to make digital or hard copies of this paper", .08, .7, .47, .89),
    row("4381", .48, .94, .52, .96),
    row("Research conference", .08, .04, .7, .06, 2),
    row("L3", .08, .1, .48, .2, 2),
    row("R3", .53, .1, .92, .24, 2),
    row("• list", .1, .25, .45, .5, 2),
    row("R4", .53, .3, .92, .55, 2)
  ];
  const snapshot = JSON.stringify(rows);
  assert.deepEqual(body(rows), ["Title", "L1", "L2", "R1", "R2", "L3", "• list", "R3", "R4"]);
  const result = order(rows);
  assert.equal(result.length, rows.length);
  for (const r of result) {
    assert.equal(r.translation, "译文 " + r.source);
    assert.equal(r.rect, rows.find(x => x.source === r.source && x.page === r.page).rect);
  }
  assert.equal(JSON.stringify(rows), snapshot);
});

test("spanning blocks split the reading flow, including OCR and off-center gutters", () => {
  const rows = [
    row("R1", .47, .12, .91, .4), row("L1", .06, .13, .43, .26),
    row("L2", .06, .28, .41, .37), row("Caption", .1, .42, .9, .48),
    row("L3", .06, .51, .42, .7), row("R2", .47, .51, .92, .82),
    row("L4", .06, .72, .41, .79)
  ].map(r => ({ ...r, ocr: true }));
  assert.deepEqual(body(rows), ["L1", "L2", "R1", "Caption", "L3", "L4", "R2"]);
});

test("single-column paragraphs, numbers and isolated headings keep their place", () => {
  const rows = [
    row("Title", .16, .04, .8, .07), row("Intro", .08, .09, .25, .12),
    row("Body", .08, .14, .87, .55), row("123", .44, .59, .5, .62),
    row("Inset", .55, .66, .92, .75), row("Conclusion", .08, .8, .4, .86)
  ];
  assert.deepEqual(body([...rows].reverse()), rows.map(r => r.source));
});

const view = rows => Array.from(scope.paragraphView(rows));
const displayed = rows => view(rows).filter((r, i) => r.paragraph.index === i && !r.auxiliary)
  .map(r => r.paragraph.translation);

test("wrapped lines and close fragments form prose without losing individual targets", () => {
  const rows = [
    row("Repeated practice improves\nretention when", .1, .2, .88, .24),
    row("the review is spaced out.", .1, .245, .7, .27),
    row("A second paragraph.", .13, .275, .8, .29)
  ];
  rows[0].translation = "如果把复习\n间隔拉开，";
  rows[1].translation = "记忆能保持更久。";
  rows[2].translation = "另起一段。";
  const before = JSON.stringify(rows);
  assert.deepEqual(displayed(rows), ["如果把复习间隔拉开，记忆能保持更久。", "另起一段。"]);
  const parts = view(rows);
  assert.equal(parts[0].paragraph.source, "Repeated practice improves retention when the review is spaced out.");
  assert.equal(parts[0].paragraph, parts[1].paragraph);
  assert.equal(parts[1].rect, rows[1].rect);
  assert.equal(parts[2].paragraph.index, 2);
  assert.equal(JSON.stringify(rows), before);
});

test("unfinished sentences flow across columns and pages past notes", () => {
  const rows = [
    row("The study collects data", .08, .2, .47, .81),
    row("about each review and", .52, .2, .92, .88),
    row("4381", .48, .94, .52, .96),
    row("uses them to plan the next one.", .08, .12, .47, .23, 2),
    row("Another paragraph.", .52, .12, .93, .3, 2)
  ];
  for (const r of rows) r.translation = r.source;
  assert.deepEqual(displayed(rows), ["The study collects data about each review and uses them to plan the next one.", "Another paragraph."]);
  assert.equal(view(rows)[2].auxiliary, true);
});

test("headings, separate list items, captions, indents and large gaps remain boundaries", () => {
  const rows = ["1 INTRODUCTION", "reading helps", "• first item", "• second item",
    "Figure 2. Example", "another line", "indented text", "after a gap"].map((s, i) =>
      row(s, i === 6 ? .14 : .08, .1 + i * .025 + (i === 7 ? .1 : 0), .48,
        .12 + i * .025 + (i === 7 ? .1 : 0)));
  assert.deepEqual(displayed(rows), rows.map(r => r.translation));
  const list = row("List:", .1, .2, .7, .4);
  list.translation = "要点如下：\n• 第一项\n• 第二项\n\n下一段。";
  assert.deepEqual(displayed([list]), [list.translation]);
});

test("visual objects stay in their column and interrupt paragraph joining", () => {
  const rows = [
    row("The distribution follows", .08, .2, .46, .24),
    { ...row("formula", .1, .245, .45, .28), kind: "formula" },
    row("where x is a review", .08, .285, .45, .31),
    { ...row("table", .08, .315, .46, .4), kind: "table" },
    { ...row("figure", .55, .18, .93, .5), kind: "figure" },
    row("Figure 1: Distribution", .55, .51, .93, .55)
  ];
  const result = view(rows.reverse());
  assert.deepEqual(result.map(r => r.kind || "text"), ["text", "formula", "text", "table", "figure", "text"]);
  assert.deepEqual(result.map(r => r.paragraph.index), [0, 1, 2, 3, 4, 5]);
  assert.deepEqual(result.map(r => r.column), [1, 1, 1, 1, 2, 2]);
});

test("two-line titles, authors from both columns and footnotes stay out of the article", () => {
  const rows = [
    row("A Study of Review Schedules for Long-Term", .12, .08, .88, .11),
    row("Memory Retention", .35, .11, .65, .14),
    row("Alex Reed\nExample University", .16, .16, .4, .2),
    row("Robin Chen", .63, .16, .78, .18),
    row("robin@example.org", .6, .19, .82, .21),
    row("ABSTRACT", .08, .24, .22, .26),
    row("We record the number of reviews.", .08, .27, .47, .37),
    row("1 INTRODUCTION", .08, .46, .27, .48),
    row("We measured the interval between", .08, .51, .46, .68),
    row("*Also with the Example Research Center.", .08, .72, .46, .74),
    row("successive sessions.", .53, .25, .93, .32),
    row("• First group", .53, .35, .83, .38)
  ];
  rows[0].translation = "长期记忆保持的";
  rows[1].translation = "复习计划研究";
  const sorted = view(rows);
  assert.equal(sorted[0].paragraph.translation, "长期记忆保持的复习计划研究");
  assert.equal(sorted[1].rect, rows[1].rect);
  assert.deepEqual(sorted.slice(0, 8).map(r => r.style), ["title", "title", "author", "author", "author", "heading", "body", "heading"]);
  assert.equal(sorted[8].paragraph.source, "We measured the interval between successive sessions.");
  assert.equal(sorted[10].style, "list");
  assert.ok(sorted.at(-1).auxiliary);
});

test("unrelated first page prose stays visible and captions stay unindented", () => {
  const rows = [
    row("The first line opens the discussion.", .1, .11, .9, .15),
    row("Another sentence.", .1, .16, .53, .19),
    row("Figure 1: Performance.", .08, .28, .62, .31)
  ];
  assert.deepEqual(view(rows).map(r => r.style), ["body", "body", "caption"]);
});

test("an opposite-column heading cannot separate the reference label from its citation", () => {
  const rows = [
    row("ACM Reference Format:", .08, .43, .28, .45),
    row("2 METHODS", .53, .44, .81, .46),
    row("A. Reed, 2026. https://doi.org/10.0000/example", .08, .46, .46, .51),
    row("The next paragraph.", .08, .55, .46, .6)
  ];
  const result = view(rows);
  assert.deepEqual(result.filter(r => r.auxiliary).map(r => r.source), [rows[0].source, rows[2].source]);
});

test("a flat list of questions retains breaks, following prose and the PDF target", () => {
  const block = row("• First?\n• Second?\n• Which review\nschedule?\n• What changed?\nIn this section we compare models.", .1,.2,.5,.6);
  block.translation = "• 第一问？ • 第二问？ • 哪种复习计划？ • 有哪些变化？ 在本节中，我们比较模型。";
  const [r] = view([block]);
  assert.equal(r.translation, "• 第一问？\n• 第二问？\n• 哪种复习计划？\n• 有哪些变化？\n\n在本节中，我们比较模型。");
  assert.equal(r.source, "• First?\n• Second?\n• Which review schedule?\n• What changed?\n\nIn this section we compare models.");
  assert.equal(r.rect, block.rect);
  assert.equal(r.style, "list");
});

test("numbered and tight lists break without touching decimals, references or multiplication", () => {
  const pair = text => view([{...row(text,.1,.2,.45,.5), translation:text}])[0].translation;
  assert.equal(pair("问题：•甲？•乙？"), "问题：\n•甲？\n•乙？");
  assert.equal(pair("1. First 2. Second 3. Third"), "1. First\n2. Second\n3. Third");
  assert.equal(pair("（1）甲项 （2）乙项"), "（1）甲项\n（2）乙项");
  for (const s of ["We measured 3.14 and 2.71.", "See (1) and (2).", "x • y = 3", "2026. A study."]) {
    assert.equal(pair(s), s);
  }
});
