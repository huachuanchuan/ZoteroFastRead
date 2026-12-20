function markFrontMatter(blocks) {
  // Group the first-page author band before splitting the main text into columns.
  const top = blocks.filter(r => !r.auxiliary && r.rect[1] < .4);
  const abstract = top.find(r => /^(abstract\b|摘要)/i.test(r.source.trim()));
  const title = top.find(r => {
    const [x, y, end] = r.rect;
    return r.isTitle || (!r.kind && y < .18 && (!abstract || y < abstract.rect[1]) &&
      end - x >= .5 && Math.abs(x + end - 1) < .1 &&
      !/[.!?。@]$/.test(r.source.trim()) && !/^(abstract\b|摘要)/i.test(r.source.trim()));
  });
  if (title) {
    title.style = "title";
    // Existing history can have one translation per centered title line.
    let last = title;
    for (const r of top.slice(top.indexOf(title) + 1, top.indexOf(title) + 3)) {
      const [x, y, end, bottom] = r.rect;
      const h = last.rect[3] - last.rect[1];
      if (r.kind || r === abstract || /[@\n]/.test(r.source) || Math.abs(x + end - 1) > .1 ||
          Math.abs(y - last.rect[3]) > h * .5 || Math.abs(bottom - y - h) > h * .22) break;
      r.style = "title";
      last = r;
    }
    const authors = top.filter(r => !r.kind && r.rect[1] >= last.rect[3] - .003 &&
      r.rect[1] < (abstract?.rect[1] ?? .28) - .004 && r !== last);
    if (authors.some(r => /@|university|institute|laboratory|大学|学院|研究所/i.test(r.source))) {
      for (const r of authors) {
        if (r.source.length < 250 && (abstract || /@|university|institute|laboratory|大学|学院|研究所/i.test(r.source))) {
          r.style = "author";
        }
      }
    }
  }
  for (let i = 0; i < blocks.length; i++) {
    const r = blocks[i];
    if (r.kind) continue;
    if (r.rect[1] > .5 && /^(?:[*∗†‡]\s*(?:also|corresponding|equal|now|work|亦|另|通讯)|also with\b)/i.test(r.source.trim())) {
      r.auxiliary = true;
    }
    if (/^ACM Reference Format\s*:/i.test(r.source.trim())) {
      r.auxiliary = true;
      const citation = blocks.slice(i + 1).find(b => Math.abs(b.rect[0] - r.rect[0]) < .04);
      if (citation && !citation.kind && citation.rect[1] - r.rect[3] < .03 &&
          /doi\.org|10\.\d{4,}\/|proceedings of/i.test(citation.source)) citation.auxiliary = true;
    }
  }
}

function paragraphReadingOrder(rows) {
  // Reconstruct the view from normalized coordinates, including pre-0.5.2 files.
  // Keep the source, translation and highlight rectangle together.
  const pages = new Map();
  const running = new Map();
  for (const row of rows) {
    if (!pages.has(row.page)) pages.set(row.page, []);
    const [, top, , bottom] = row.rect;
    const text = row.source.trim().replace(/\s+/g, " ");
    const edge = bottom <= .10 ? "top" : top >= .9 ? "bottom" : "";
    const copy = { ...row, column: 0, auxiliary: false };
    pages.get(row.page).push(copy);
    if (!row.kind && edge && bottom - top < .04) {
      const key = edge + ":" + text.replace(/\d+/g, "#");
      const previous = running.get(key);
      if (previous && previous.page !== row.page) previous.auxiliary = copy.auxiliary = true;
      else running.set(key, copy);
      if (/^(?:page\s*)?[-–—]?\s*\d{1,6}\s*[-–—]?$/i.test(text)) copy.auxiliary = true;
    }
    if (row.page === 1 && top > .55 && /^(?:permission to make digital or hard copies|©\s*\d{4}\b)/i.test(text)) {
      copy.auxiliary = true;
    }
  }

  const result = [];
  for (const page of [...pages.keys()].sort((a, b) => a - b)) {
    const blocks = pages.get(page);
    blocks.sort((a, b) => a.rect[1] - b.rect[1] || a.rect[0] - b.rect[0]);
    if (page === 1) markFrontMatter(blocks);
    if (blocks.every(r => r.auxiliary)) blocks.forEach(r => { r.auxiliary = false; });

    // Score candidate gutters by paragraphs with overlapping vertical ranges.
    // Isolated indents, table cells and standalone headings are weak evidence.
    const prose = blocks.filter(({ rect: [x, , end], auxiliary, style }) =>
      !auxiliary && !style && end - x >= .17 && end - x <= .52);
    let split = .5, best = 0;
    for (const x of [.5, .48, .52, .46, .54, .44, .56, .42, .58]) {
      const left = prose.filter(r => r.rect[2] <= x);
      const right = prose.filter(r => r.rect[0] >= x);
      const score = left.filter(l => right.some(r => l.rect[1] < r.rect[3] && r.rect[1] < l.rect[3])).length
        + right.filter(r => left.some(l => l.rect[1] < r.rect[3] && r.rect[1] < l.rect[3])).length;
      if (score > best) { best = score; split = x; }
    }
    const left = [], right = [];
    function flush() {
      if (left.length && right.length) {
        for (const row of left) row.column = 1;
        for (const row of right) row.column = 2;
      }
      result.push(...left, ...right);
      left.length = right.length = 0;
    }
    result.push(...blocks.filter(r => r.style === "title"), ...blocks.filter(r => r.style === "author"));
    for (const row of blocks) {
      if (row.auxiliary || row.style) continue;
      if (best && row.rect[2] <= split) left.push(row);
      else if (best && row.rect[0] >= split) right.push(row);
      else {
        // A full-width heading or caption ends the current two-column band.
        flush();
        result.push(row);
      }
    }
    flush();
    result.push(...blocks.filter(r => r.auxiliary));
  }
  return result;
}

function paragraphView(rows) {
  const ordered = paragraphReadingOrder(rows);
  const item = /^(?:[•●▪◦‣]|[-*]\s|\d{1,2}(?:[.)]\s|、)|[（(](?:\d{1,2}|[a-z])[）)])/i;
  const caption = /^(?:(?:fig(?:ure)?\.?|table|algorithm)\s*\d|[图表]\s*\d)/i;
  const heading = /^(?:\d+(?:\.\d+)*\s+)?[A-Z][\w-]*(?:\s+[A-Z][\w-]*){0,5}$|^(?:摘要|引言|相关工作|实验结果|结论|参考文献)$/;
  function continues(a, b) {
    if (a.style === "title" && b.style === "title") return true;
    if (a.style !== "body" || b.style !== "body") return false;
    const end = a.source, start = b.source;
    if (item.test(start) || heading.test(end) || caption.test(start) || caption.test(end) ||
        /[.!?。！？:：;；]["'”’）)\]]*$/.test(end) || /^[A-Z\d\s.-]+$/.test(end)) return false;
    // Require a plausible continuation as well as adjacent lines in reading order.
    if (!/^[\p{Ll}\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(start) &&
        !/[,，、\-]$/.test(end)) return false;
    if (a.page !== b.page) {
      return b.page === a.page + 1 && a.rect[3] > .65 && b.rect[1] < .3;
    }
    if (a.column !== b.column) {
      return a.column === 1 && b.column === 2 && a.rect[3] > b.rect[1];
    }
    const gap = b.rect[1] - a.rect[3];
    const indent = b.rect[0] - a.rect[0];
    return gap >= -.008 && gap <= .018 && indent >= -.045 && indent <= .012;
  }

  function space(a, b) {
    return /[\s(\[“‘\-]$/.test(a) || /^[,.;:!?，。；：！？、）]/.test(b) ||
      /[\u3000-\u30ff\u3400-\u9fff，：；！？]$/.test(a) || /^[\u3040-\u30ff\u3400-\u9fff]/.test(b) ? "" : " ";
  }
  function listBreaks(text, hasTail) {
    const bullets = /[•●▪◦‣]/g;
    if ((text.match(bullets) || []).length > 1 || /[:：]\s*[•●▪◦‣]/.test(text)) {
      text = text.replace(/\s*([•●▪◦‣])/g, "\n$1").trim();
    }
    if (/^(?:1[.)、]|[（(]1[）)])/.test(text.trim())) {
      text = text.replace(/[ \t]+(?=(?:\d{1,2}[.)]\s|\d{1,2}、|[（(]\d{1,2}[）)]))/g, "\n");
    }
    // Translation providers often collapse all whitespace in a single PDF block.
    // Only detach prose when the original last question actually ends a line.
    if (hasTail) {
      const last = Math.max(text.lastIndexOf("?"), text.lastIndexOf("？"));
      if (last >= 0 && text.slice(last + 1).trim()) {
        text = text.slice(0, last + 1) + "\n\n" + text.slice(last + 1).trimStart();
      }
    }
    return text;
  }

  function reflow(text) {
    return text.trim().split(/\r?\n/).reduce((a, line) => {
      const b = line.trim();
      return a + (!b || a.endsWith("\n") || item.test(b) ? "\n" : space(a, b)) + b;
    });
  }

  // Only join the display text. Each inline fragment keeps its original PDF target.
  let previous;
  for (const [index, row] of ordered.entries()) {
    const lastItem = row.source.trim().split(/\n(?=\s*[•●▪◦‣])/).at(-1);
    const hasTail = item.test(lastItem.trim()) && /[?？]\s*\n\s*\S/.test(lastItem);
    row.source = reflow(listBreaks(row.source, hasTail));
    row.translation = reflow(listBreaks(row.translation, hasTail));
    row.style ||= row.auxiliary ? "note" : row.kind ? "visual" : caption.test(row.source) ? "caption" :
      heading.test(row.source) || /^(?:\d+(?:\.\d+)*\s+)?[A-Z][A-Z\s-]{2,}$/.test(row.source) ? "heading" :
      item.test(row.source) || row.translation.split("\n").some(line => item.test(line)) ? "list" :
      /^(keywords?|关键词)$/i.test(previous?.source) ? "keywords" : "body";
    if (!row.auxiliary && previous && continues(previous, row)) {
      const paragraph = previous.paragraph;
      row.paragraph = paragraph;
      row.source = space(paragraph.source, row.source) + row.source;
      paragraph.source += row.source;
      row.translation = space(paragraph.translation, row.translation) + row.translation;
      paragraph.translation += row.translation;
    }
    else {
      row.paragraph = { index, source: row.source, translation: row.translation };
    }
    if (!row.auxiliary) previous = row;
  }
  return ordered;
}

function createFastReadSidebar() {
  const modes = { translation: "原版排版", paragraph: "段落对照" };
  const languages = { en: "英语", zh: "简体中文", "zh-TW": "繁体中文", ja: "日语", de: "德语", fr: "法语", es: "西班牙语", ko: "韩语" };
  const views = new Map();
  const jobs = [];
  const directory = joinPath(PathUtils.profileDir, "fastread");
  const indexFile = joinPath(directory, "history.json");
  let history = [], writes = Promise.resolve(), closed = false;
  const ready = (async () => {
    await IOUtils.makeDirectory(directory, { ignoreExisting: true });
    if (await IOUtils.exists(indexFile)) history = await IOUtils.readJSON(indexFile);
  })();

  const pending = job => ["queued", "processing", "saving"].includes(job.status);
  const refresh = () => { for (const view of views.values()) view.render(); };

  async function signature(config) {
    const win = Zotero.getMainWindow();
    const format = config.taskType === "paragraph" ? "0.5.4" : "0.5.0";
    const data = JSON.stringify([format, config.taskType, config.providerConfigId, config.sourceLang,
      config.targetLang, config.modelConfig]);
    const bytes = new win.TextEncoder().encode(data);
    const hash = await win.crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, "0")).join("");
  }

  async function fileInfo(item) {
    if (!isPdfAttachmentItem(item)) return null;
    const filePath = await getBatchAttachmentFilePath(item);
    if (!filePath || !await IOUtils.exists(filePath)) return null;
    const fileName = getFileNameFromPath(filePath);
    if (isTranslatedFileName(fileName)) return null;
    const stat = await IOUtils.stat(filePath);
    return { itemID: item.id, filePath, fileName, stamp: `${item.libraryID}:${item.key}:${stat.size}:${stat.lastModified}` };
  }

  async function open(record, index = 0) {
    const file = await fileInfo(Zotero.Items.get(record.itemID));
    if (!file || file.stamp !== record.stamp || !await IOUtils.exists(record.path)) {
      throw new Error("原文已更改或译文文件不存在，请检查附件。");
    }
    const rows = record.mode === "paragraph" ? paragraphView(await IOUtils.readJSON(record.path)) : null;
    const reader = await Zotero.Reader.open(record.itemID) || await waitForReaderByItemID(record.itemID);
    if (!reader) throw new Error("无法打开 PDF 阅读器。");
    await reader._initPromise;
    await Zotero.FastRead.openReading(reader, reader._iframeWindow.document, { rows, path: record.path, index });
  }

  async function save(job, result) {
    const { file, mode, config } = job;
    let path;
    if (mode === "paragraph") {
      const url = buildBatchCreateTaskURL(config.baseURL).replace(/\/api\/tasks$/, "") +
        `/files/${encodeURIComponent(job.taskID)}/paragraphs.json`;
      const response = await fetchWithTimeout(url, { method: "GET" }, 60000);
      if (!response.ok || !result.paragraphOutputUrl) throw new Error("无法下载段落译文。");
      const rows = await response.json();
      if (!Array.isArray(rows) || !rows.length || !rows.every(r => typeof r.translation === "string"
        && typeof r.source === "string" && Number.isInteger(r.page) && r.page > 0 &&
        Array.isArray(r.rect) && r.rect.length === 4 && r.rect.every(n => Number.isFinite(n) && n >= 0 && n <= 1))) {
        throw new Error("段落数据不完整。");
      }
      path = joinPath(directory, `${job.key}.json`);
      await IOUtils.writeJSON(path, rows, { tmpPath: path + ".tmp" });
    }
    else {
      const dir = getParentDirectory(file.filePath);
      const standard = joinPath(dir, TRANSLATED_PDF_FILE_NAME);
      const linked = Zotero.Items.get(file.itemID).attachmentLinkMode === Zotero.Attachments.LINK_MODE_LINKED_FILE;
      path = linked ? joinPath(dir, `[fastRead 译文] ${file.fileName}`) : standard;
      if (await IOUtils.exists(path)) path = joinPath(dir, `[fastRead 译文] ${job.key}.pdf`);
      await downloadBatchTaskOutput(config, file, result, path);
    }
    const record = { ...file, path, mode, key: job.key, label: job.label, date: Date.now() };
    history = history.filter(previous => previous.key !== record.key);
    history.unshift(record);
    writes = writes.catch(() => {}).then(() => IOUtils.writeJSON(indexFile, history, { tmpPath: indexFile + ".tmp" }));
    await writes;
    return record;
  }

  function cancel(job) {
    if (!pending(job) || job.status === "saving") return;
    job.cancelled = true;
    if (job.taskID && !job.stopping) {
      job.stopping = cancelBatchTranslationTask(job).then(outcome => {
        job.message = { detached: "已退出共享任务", unconfirmed: "后端未确认停止，请检查服务版本", finished: "任务已结束" }[outcome] || "已取消";
        refresh();
      });
    }
    if (job.status === "queued" && !job.started) job.status = "cancelled";
    refresh();
    return job.stopping;
  }

  async function run(job) {
    job.started = true;
    const { config, file } = job;
    beginBackendUse();
    try {
      if (!config.apiKey) throw new Error("请先在 fastRead 设置中配置模型密钥。");
      config.baseURL = await resolveBatchRemoteBaseURL(config);
      if (!config.baseURL) throw new Error("无法连接翻译服务。");
      if (job.mode === "paragraph") {
        const meta = buildBatchCreateTaskURL(config.baseURL).replace(/tasks$/, "meta");
        const response = await fetchWithTimeout(meta, { method: "GET" }, 8000);
        if (!response.ok || !(await response.json()).capabilities?.includes("paragraph_translation")) {
          throw new Error("当前后端不支持段落对照，请升级后端并重启 Zotero。");
        }
      }
      if (job.cancelled) return;
      const task = await submitBatchTranslationTask(config, file);
      job.taskID = task.taskID;
      job.cancelToken = task.cancelToken;
      if (job.cancelled) return await cancel(job);
      const result = await pollBatchTaskUntilComplete(config, task.taskID, () => job.cancelled, state => {
        if (job.cancelled) return;
        if (state.status === "processing") job.status = "processing";
        job.progress = state.progress;
        refresh();
      });
      if (job.cancelled) return;
      job.status = "saving";
      refresh();
      job.record = await save(job, result);
      job.status = "completed";
    }
    catch (error) {
      if (!job.cancelled) {
        job.status = "failed";
        job.message = error.message;
      }
    }
    finally {
      endBackendUse();
      if (job.cancelled) job.status = "cancelled";
      job.config = null;
      refresh();
      schedule();
    }
  }

  function schedule() {
    if (closed) return;
    const slots = 2 - jobs.filter(job => job.started && pending(job)).length;
    for (const job of jobs.filter(job => !job.started && job.status === "queued").slice(0, slots)) void run(job);
    refresh();
  }

  function enqueue(file, config, hash) {
    const key = `${file.stamp.replaceAll(":", "-")}-${hash}`;
    if (jobs.some(job => job.key === key && pending(job))) return;
    const label = `${modes[config.taskType]}  ${config.sourceLang} → ${config.targetLang}  ${JSON.parse(config.modelConfig).model}`;
    jobs.push({ key, label, file, mode: config.taskType, config: { ...config }, status: "queued",
      profileID: config.profileID, sourceLang: config.sourceLang, targetLang: config.targetLang });
  }


  function sample(mode){
   const pdf=mode==='pdf';
   const text=(x,y,w,c)=>'<rect x="'+x+'" y="'+y+'" width="'+w+'" height="2.8" rx="1.4" fill="'+c+'"/>';
   const mini=(x,color)=>'<g transform="translate('+x+' 3)"><rect x=".5" y=".5" width="39" height="51" rx="3" fill="white" stroke="#b3c1d2"/>'+text(5,7,22,color)+text(5,14,29,'#cdd5de')+text(5,20,26,'#cdd5de')+'<path d="M5 37L13 30 19 34 28 25 34 29V38H5Z" fill="'+color+'" opacity=".42"/>'+text(5,43,26,'#cdd5de')+'</g>';
   return '<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" class="sample" viewBox="0 0 104 58">'+mini(4,'#5f79cd')+(pdf?mini(60,'#2aab89'):'<rect x="7" y="14" width="34" height="14" rx="2" fill="#81dec1" opacity=".55"/><path d="M42 21H59" stroke="#219777" stroke-width="1.5" stroke-dasharray="3 2"/><rect x="59" y="9" width="42" height="22" rx="3" fill="#cbf2e6"/>'+text(64,15,31,'#309b81')+text(64,22,23,'#309b81')+text(60,37,39,'#abbdd2')+text(60,44,32,'#abbdd2'))+'</svg>';
  }

  const styles = `
    .fr-sidebar {--brand:#304ad5;--border:#d7dfeb;--muted:#546683;padding:0 6px 14px;display:flex;flex-direction:column;gap:10px;font:13px/1.55 system-ui;color:#1a2a4b;overflow-wrap:anywhere;min-width:0}
    .fr-sidebar {box-sizing:border-box;width:100%;max-width:100%;contain:inline-size}
    .fr-sidebar * {box-sizing:border-box;min-width:0}
    .fr-sidebar button,.fr-sidebar select {appearance:none;font:inherit;margin:0;border:0;background:transparent;color:var(--brand);padding:4px;cursor:pointer}
    /* Zotero's default button height clips multi-line controls in the item pane. */
    .fr-sidebar button {height:auto;max-height:none;white-space:normal;overflow-wrap:anywhere;line-height:1.5}
    .fr-sidebar button:focus-visible {outline:2px solid var(--brand);outline-offset:2px}
    .fr-sidebar button:hover {background:#e9efff;border-radius:5px}
    .fr-sidebar button:disabled {opacity:.55;cursor:default}
    .fr-sidebar .fr-nav,.fr-sidebar .fr-row,.fr-sidebar .fr-line,.fr-sidebar .fr-file,.fr-sidebar label {display:flex;align-items:center;gap:8px}
    .fr-sidebar .fr-row {justify-content:space-between;flex-wrap:wrap}
    .fr-sidebar .fr-file b {flex:none;white-space:nowrap;font-size:10px;color:#bf3741;border:1px solid currentColor;padding:3px 4px;border-radius:3px}
    .fr-sidebar .fr-file strong {overflow-wrap:anywhere}
    .fr-sidebar .fr-nav {border-bottom:1px solid var(--border);gap:8px;padding:0;margin-bottom:3px;flex-wrap:wrap}
    .fr-sidebar .fr-nav button {padding:9px 4px;color:var(--muted);border-radius:0}
    .fr-sidebar .fr-nav button:last-child {margin-left:auto}
    .fr-sidebar .fr-nav [aria-pressed=true] {font-weight:bold;border-bottom:2px solid var(--brand);color:var(--brand)}
    .fr-sidebar small {display:block;font:12px/1.6 system-ui;color:var(--muted)}
    .fr-sidebar hr {border:0;border-top:1px solid var(--border);margin:5px 0;width:100%}
    .fr-sidebar .fr-options {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,100px),1fr));gap:8px}
    .fr-sidebar .fr-mode {position:relative;border:1px solid var(--border);border-radius:8px;padding:10px 4px;color:inherit;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;min-height:124px}
    .fr-sidebar .fr-mode[aria-pressed=true] {border-color:var(--brand);box-shadow:inset 0 0 0 .5px var(--brand);background:#f1f5ff}
    .fr-sidebar .fr-mode[aria-pressed=true]::after {content:"✓";position:absolute;right:4px;top:4px;background:var(--brand);color:white;width:16px;line-height:16px;border-radius:50%}
    .fr-sidebar .fr-mode img {display:block;flex:none;width:min(90%,98px);height:54px;object-fit:contain}
    .fr-sidebar .fr-line>span:first-child {width:34px;flex:none}
    .fr-sidebar select {appearance:auto;flex:1 1 0;width:100%;min-height:32px;border:1px solid var(--border);border-radius:6px;color:inherit;background:Canvas}
    .fr-sidebar .fr-start,.fr-sidebar .fr-start:hover {background:var(--brand);color:white;font-weight:600;padding:9px;border-radius:6px}
    .fr-sidebar .fr-block {padding:8px 0;border-bottom:1px solid var(--border);display:grid;grid-template-columns:minmax(0,1fr);gap:5px}
    .fr-sidebar .fr-ready {color:#178266}
    .fr-sidebar .fr-error {color:#b43f3f}
    .fr-sidebar .fr-list {max-height:175px;overflow:auto}
    .fr-sidebar label {cursor:pointer;padding:5px 0}
    .fr-sidebar input {flex:none;accent-color:var(--brand)}
    .fr-sidebar progress {width:100%}
    .fr-sidebar .fr-excerpt {color:inherit;text-align:left;line-height:1.9}
    @media(prefers-color-scheme: dark) {
      .fr-sidebar {color:#edf2ff;--muted:#b4bfd5;--brand:#94aaff;--border:#49566d}
      .fr-sidebar button:hover,.fr-sidebar .fr-mode[aria-pressed=true] {background:#283551}
      .fr-sidebar .fr-start,.fr-sidebar .fr-start:hover {color:#112248}
      .fr-sidebar .fr-error {color:#ffadad}
    }
  `;

  function mount(body, item, doc) {
    const root = doc.createElementNS("http://www.w3.org/1999/xhtml", "div");
    root.className = "fr-sidebar";
    body.replaceChildren(root);
    const defaults = getBatchTranslateConfig();
    let profile = defaults.profileID, from = defaults.sourceLang, to = defaults.targetLang;
    let mode = "translation", tab = "翻译", file, legacy, error = "", loading = true;
    let batch = false, sources, source, files = [], generation = 0, token = 0;
    const selected = new Set();
    function node(parent, tag, text, cls) {
      const elem = doc.createElementNS("http://www.w3.org/1999/xhtml", tag);
      if (cls) elem.className = cls;
      if (text) elem.textContent = text;
      parent.appendChild(elem);
      return elem;
    }
    function handle(fn) {
      return async event => {
        error = "";
        try { await fn(event); }
        catch (e) { error = e.message || String(e); render(); }
      };
    }
    function button(parent, label, fn, cls = "") {
      const b = node(parent, "button", label, cls);
      b.type = "button";
      b.addEventListener("click", handle(fn));
      return b;
    }
    function select(parent, label, values, value, change) {
      const field = node(parent, "select");
      field.setAttribute("aria-label", label);
      for (const [key, title] of values) node(field, "option", title).value = key;
      field.value = value;
      field.addEventListener("change", handle(() => change(field.value)));
      return field;
    }
    async function loadBatch(key) {
      const id = ++token;
      source = key;
      files = [];
      selected.clear();
      loading = true;
      render();
      try {
        const entries = await listBatchPdfFilesBySource(sources.find(s => s.key === key));
        if (id === token) files = entries.filter(f => !isTranslatedFileName(f.fileName));
      }
      finally {
        if (id === token) { loading = false; render(); }
      }
    }
    function settings() {
      return { ...getBatchTranslateConfig(profile), taskType: mode, sourceLang: from, targetLang: to };
    }
    function title(text) {
      const row = node(root, "div", "", "fr-row");
      node(row, "strong", text);
      return row;
    }
    function recordCard(record) {
      const block = node(root, "div", "", "fr-block");
      node(block, "strong", record.fileName);
      node(block, "small", record.label);
      const row = node(block, "div", "", "fr-row");
      node(row, "small", new Date(record.date).toLocaleDateString());
      button(row, "打开阅读", () => open(record), "fr-open");
    }
    function tasks() {
      const head = title("翻译任务");
      if (!jobs.length) node(root, "small", "本次启动后还没有翻译任务。");
      if (jobs.some(pending)) button(head, "全部取消", () => jobs.forEach(cancel));
      for (const job of [...jobs].reverse()) {
        const block = node(root, "div", "", "fr-block");
        node(block, "strong", job.file.fileName);
        node(block, "small", job.label);
        const row = node(block, "div", "", "fr-row");
        const labels = { queued: "排队中", processing: "翻译中", saving: "保存中", completed: "已完成", failed: "失败", cancelled: "已取消" };
        node(row, "span", job.cancelled && pending(job) ? "正在取消" : labels[job.status]);
        if (pending(job)) {
          if (!job.cancelled && job.status !== "saving") button(row, "取消", () => cancel(job));
          const progress = node(block, "progress");
          progress.max = 100;
          if (job.progress) progress.value = job.progress;
        }
        else if (job.record) button(row, "打开阅读", () => open(job.record), "fr-open");
        else button(row, "重试", async () => {
          const config = { ...getBatchTranslateConfig(job.profileID), taskType: job.mode, sourceLang: job.sourceLang, targetLang: job.targetLang };
          const current = await fileInfo(Zotero.Items.get(job.file.itemID));
          if (!current) throw new Error("未找到原始附件。");
          enqueue(current, config, await signature(config));
          schedule();
        });
        if (job.message) node(block, "small", job.message, "fr-error");
      }
    }
    function choose() {
      const head = title(batch ? "批量选择" : "当前文献");
      button(head, batch ? "返回单篇" : "批量选择 →", async () => {
        batch = !batch;
        if (batch) {
          sources = getBatchSources();
          const win = Zotero.getMainWindow();
          const collection = win.ZoteroPane.getSelectedCollection?.();
          await loadBatch(collection ? `collection:${collection.id}` : getBatchPreferredSourceKey(win, sources));
        }
        else { token++; loading = false; render(); }
      }, "fr-batch").disabled = loading && !batch;
      if (batch) {
        select(root, "文献库或分类", sources.map(s => [s.key, s.label]), source, loadBatch);
        if (!loading) {
          const line = node(root, "div", "", "fr-row");
          node(line, "small", `已选 ${selected.size} / ${files.length} 篇`);
          button(line, selected.size ? "清空" : "全选", () => {
            if (selected.size) selected.clear();
            else files.filter(f => f.filePath).forEach(f => selected.add(f));
            render();
          });
          const list = node(root, "div", "", "fr-list");
          for (const f of files) {
            const entry = node(list, "label");
            const check = node(entry, "input");
            check.type = "checkbox";
            check.checked = selected.has(f);
            check.disabled = !f.filePath;
            node(entry, "span", f.fileName + (!f.filePath ? "（未下载）" : ""));
            check.addEventListener("change", () => {
              if (check.checked) selected.add(f);
              else selected.delete(f);
              const pos = list.scrollTop;
              render();
              root.querySelector(".fr-list").scrollTop = pos;
            });
          }
        }
      }
      else if (file) {
        const row = node(root, "div", "", "fr-file");
        node(row, "b", "PDF");
        node(row, "strong", file.fileName);
      }
      else if (!loading) node(root, "small", "请选择已下载的 PDF 附件，或使用批量选择。");
      if (loading) node(root, "small", "正在读取附件…");
    }

    async function translation(id) {
      choose();
      node(root, "hr");
      title("翻译模式");
      const options = node(root, "div", "", "fr-options");
      for (const [key, label] of Object.entries(modes)) {
        const b = button(options, "", () => { mode = key; render(); }, "fr-mode");
        b.dataset.mode = key;
        b.setAttribute("aria-pressed", mode === key ? "true" : "false");
        const img = node(b, "img");
        img.alt = "";
        img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(sample(key === "translation" ? "pdf" : "ocr"));
        node(b, "strong", label);
        node(b, "small", key === "translation" ? "生成译文 PDF" : "文本提取 / OCR");
      }
      node(root, "small", mode === "paragraph"
        ? "正文按段翻译，保留图表和公式。扫描页使用本地 OCR。点击译文可定位原文。"
        : "生成独立译文 PDF，保留图表和公式，支持双栏同步阅读。");
      const lang = node(root, "div", "", "fr-line");
      node(lang, "span", "语言");
      select(lang, "原文语言", Object.entries({ [from]: from, auto: "自动检测", ...languages }), from, v => { from = v; render(); });
      node(lang, "span", "→");
      select(lang, "译文语言", Object.entries({ [to]: to, ...languages }), to, v => { to = v; render(); });
      const model = node(root, "div", "", "fr-line");
      node(model, "span", "模型");
      const config = settings();
      select(model, "模型", config.options.map(o => [o.id, o.id === config.profileID ?
        JSON.parse(config.modelConfig).model || o.label : o.label]), config.profileID, v => { profile = v; render(); });
      if (loading) return;
      const hash = await signature(config);
      if (id !== generation) return;
      const match = f => history.find(r => r.stamp === f.stamp && r.key.endsWith(hash));
      const busy = f => jobs.some(j => j.file.stamp === f.stamp && j.key.endsWith(hash) && pending(j));
      const saved = !batch && file && match(file);
      const record = saved && await IOUtils.exists(saved.path) ? saved : null;
      if (id !== generation) return;
      const active = !batch && file && busy(file);
      if (mode === "paragraph" && !record && !active) {
        const candidates = batch ? Array.from(selected) : file ? [file] : [];
        if (candidates.some(f => !match(f) && history.some(r => r.mode === mode && r.stamp === f.stamp))) {
          node(root, "small", "已有其他版本或配置的段落译文，可从历史打开。重新翻译会调用当前模型，可能产生费用。");
        }
      }
      const label = batch ? `开始翻译 ${selected.size} 篇` : record ? "打开对照阅读" : active ? "查看翻译进度" : "开始翻译";
      const start = button(root, label, async () => {
        if (record) return open(record);
        start.disabled = true;
        if (!active) {
          const candidates = batch ? Array.from(selected) : [file];
          let skipped = 0;
          for (const entry of candidates) {
            const current = await fileInfo(Zotero.Items.get(entry.itemID));
            if (!current || busy(current) || (match(current) && await IOUtils.exists(match(current).path))) {
              skipped++;
              continue;
            }
            enqueue(current, config, hash);
          }
          if (skipped) error = `已跳过 ${skipped} 篇已译、处理中或不可用的附件。`;
        }
        tab = "任务";
        schedule();
      }, "fr-start");
      start.disabled = batch ? !selected.size : !file;
      if (record) {
        node(root, "hr");
        node(title("译文预览"), "span", "✓ 已译", "fr-ready");
        if (mode === "paragraph") {
          const rows = paragraphView(await IOUtils.readJSON(record.path));
          if (generation !== id) return;
          let count = 0;
          for (const [i, row] of rows.entries()) {
            if (row.kind || row.auxiliary || row.style === "author" || row.paragraph.index !== i) continue;
            const text = row.paragraph.translation.replace(/\[\[FR\d+\]\]/g, "〔公式〕");
            button(root, text.slice(0, 280), () => open(record, i), "fr-excerpt");
            if (++count === 3) break;
          }
        }
        else node(root, "small", record.fileName + " · " + record.label);
      }
      if (legacy && !batch && mode === "translation" && !record) {
        button(root, "打开已有译文 PDF（旧版）", () => open(legacy), "fr-legacy");
      }
    }

    function render() {
      fit?.();
      const id = ++generation;
      root.replaceChildren();
      node(root, "style", styles);
      const nav = node(root, "div", "", "fr-nav");
      for (const name of ["翻译", "任务", "历史"]) {
        const count = jobs.filter(pending).length;
        const b = button(nav, name + (name === "任务" && count ? ` ${count}` : ""), () => { tab = name; render(); });
        b.dataset.tab = name;
        b.setAttribute("aria-pressed", name === tab ? "true" : "false");
      }
      button(nav, "设置", () => Zotero.Utilities.Internal.openPreferences(pane));
      if (error) node(root, "small", error, "fr-error");
      if (tab === "翻译") translation(id).catch(e => {
        if (id === generation) node(root, "small", e.message, "fr-error");
      });
      else if (tab === "任务") tasks();
      else {
        title("已保存译文");
        if (!history.length) node(root, "small", "完成翻译后可在这里重新打开。");
        history.forEach(recordCard);
      }
    }

    // The reader can keep a wider item-details section than its visible scrollport.
    views.get(body)?.observer?.disconnect();
    const viewport = body.closest("#zotero-view-item");
    const context = body.closest("#zotero-context-pane-inner");
    let observer, fit;
    if (viewport && context) {
      fit = () => {
        const edge = Math.min(viewport.getBoundingClientRect().left + viewport.clientWidth,
          context.getBoundingClientRect().right);
        const available = Math.floor(edge - body.getBoundingClientRect().left - 8);
        root.style.maxWidth = available > 0 ? available + "px" : "";
      };
      observer = new doc.defaultView.ResizeObserver(fit);
      for (const element of [context, viewport, body]) observer.observe(element);
    }
    views.set(body, { render, itemID: item.id, observer });
    render();
    handle(async () => {
      await ready;
      const tabID = body.closest("item-details")?.tabID;
      const current = tabID && Zotero.Reader.getByTabID?.(tabID);
      const attachment = current && Zotero.Items.get(current.itemID || current._item?.id);
      const target = isPdfAttachmentItem(attachment) ? attachment :
        isPdfAttachmentItem(item) ? item : await item.getBestAttachment?.();
      file = await fileInfo(target);
      if (file) {
        const path = await Zotero.FastRead.findExistingTranslatedPdfPath(getParentDirectory(file.filePath), file.filePath);
        if (path && !history.some(r => r.path === path)) legacy = { ...file, path, mode: "translation" };
      }
      loading = false;
      render();
    })().finally(() => {
      if (loading && !batch) { loading = false; render(); }
    });
  }

  const section = Zotero.ItemPaneManager.registerSection({
    paneID: "fastread", pluginID: addonID,
    header: { l10nID: "fastread-pane", icon },
    sidenav: { l10nID: "fastread-pane", icon },
    onInit: ({ doc, body, paneID }) => {
      // Both native surfaces center the SVG at intrinsic size unless explicitly sized.
      const style = doc.createElementNS("http://www.w3.org/1999/xhtml", "style");
      const pane = `[data-pane="${doc.defaultView.CSS.escape(paneID)}"]`;
      style.textContent = `
        item-pane-sidenav .btn[custom]${pane} { background-size: 22px 22px }
        item-pane-custom-section${pane} collapsible-section[custom] > .head .title::before { background-size: contain }
        /* A wide child must not push all reader sections beyond the icon rail. */
        #zotero-context-pane-inner :is(#zotero-view-item-container, .zotero-view-item-main) {
          min-width: 0; max-width: 100%;
        }
        #zotero-context-pane-inner translator-plugin-panel {
          container: fastread-translation / inline-size;
        }
        #zotero-context-pane-inner translator-plugin-panel .lang-menulist,
        #zotero-context-pane-inner translator-plugin-panel #zoteropdftranslate-copy-container button {
          min-width: 0;
        }
        @container fastread-translation (max-width: 355px) {
          #zoteropdftranslate-language {
            display: grid; grid-template-columns: minmax(0, 1fr) auto;
          }
          #zoteropdftranslate-swap-language { grid-column: 2; grid-row: 1 / 3; }
          #zoteropdftranslate-language .lang-menulist { grid-column: 1; }
        }
      `;
      body.closest("item-pane-custom-section").appendChild(style);
      doc.defaultView.MozXULElement.insertFTLIfNeeded("fastread.ftl");
    },
    onItemChange: ({ item, setEnabled }) => setEnabled(!!item && (isPdfAttachmentItem(item) || item.isRegularItem?.())),
    onRender: ({ body, item, doc }) => {
      if (!item) return;
      const header = body.closest("collapsible-section");
      if (header && !header.label) header.label = "fastRead";
      if (views.get(body)?.itemID === item.id) views.get(body).render();
      else mount(body, item, doc);
    },
    onDestroy: ({ body }) => {
      views.get(body)?.observer?.disconnect();
      views.delete(body);
    }
  });
  if (!section) throw new Error("无法注册 fastRead 侧栏。");
  return {
    async destroy() {
      closed = true;
      for (const view of views.values()) view.observer?.disconnect();
      views.clear();
      Zotero.ItemPaneManager.unregisterSection(section);
      await Promise.allSettled(jobs.map(cancel));
      await writes;
    }
  };
}
