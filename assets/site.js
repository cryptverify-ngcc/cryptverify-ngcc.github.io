// CryptVerify's evaluation of the NGCC candidates. The page reads data/<family>.json (the harness writes it) and knows
// nothing about any particular source: sources, their order and their labels come with the data, CryptVerify first.
// Every finding has a class, which is what the page is about:
//   first  CryptVerify found it and nobody had reported it      ★
//   also   a peer reported it first, CryptVerify found it too   ◆
//   peer   only peers report it                                 ○

const $ = (id) => document.getElementById(id);

function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child !== null && child !== undefined && child !== false)
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

const CLASSES = {
  first: {mark: '★', label: 'CryptVerify 首次发现', short: '首次发现',
          note: 'CryptVerify 在验证中发现，此前没有任何公开来源报告过。'},
  also: {mark: '◆', label: 'CryptVerify 同样发现', short: '同样发现',
         note: '同行已先公开报告，CryptVerify 的验证也发现了同一项：不是首次，但说明它有能力发现。'},
  peer: {mark: '○', label: '同行发现', short: '同行发现',
         note: '只有同行报告，CryptVerify 未报告。属于验证范围的，逐项写明了未报告的原因。'},
};
const ORDER = ['first', 'also', 'peer'];
const RESPONSE_TONE = {confirmed: 'warn', fix_proposed: 'ok', disputed: 'fail', replied: '', none: 'quiet', unreported: 'quiet'};

const query = new URLSearchParams(location.search);
const view = {data: null, family: query.get('family') || 'hash', cls: ORDER.includes(query.get('class')) ? query.get('class') : 'all',
              source: '*', scope: '*', missed: '*', query: '', open: new Set(query.getAll('open'))};  // ?open=<algorithm>:<finding id>

const all = () => view.data.candidates.flatMap((row) => row.findings);
const count = (findings, cls) => findings.filter((finding) => finding.class === cls).length;
const percent = (part, whole) => (whole ? `${Math.round((part / whole) * 100)}%` : '—');
const slug = (name) => name.replace(/[^A-Za-z0-9]+/g, '-');
const sourceOf = (id) => view.data.sources.find((source) => source.id === id) || {id, label: id, short: id, role: 'peer'};
const groupOf = (id) => sourceOf(sourceOf(id).part_of || id);
const cvSource = () => view.data.sources.find((source) => source.role === 'cryptverify');
const peerGroups = () => view.data.sources.filter((source) => source.role !== 'cryptverify' && !source.part_of);
const mark = (cls) => el('span', {class: `mark ${cls}`, 'aria-hidden': 'true'}, CLASSES[cls].mark);
const dateTime = (value) => {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', {hour12: false, dateStyle: 'medium', timeStyle: 'short'});
};

function bar(findings, title) {
  const total = findings.length || 1;
  return el('div', {class: 'bar', role: 'img', 'aria-label': title || ORDER.map((cls) => `${CLASSES[cls].short} ${count(findings, cls)}`).join('，')},
    ORDER.map((cls) => el('i', {class: cls, style: `width:${(count(findings, cls) / total) * 100}%`})));
}

// A title with `code` in it.
function inline(text) {
  return String(text || '').split('`').map((part, index) => (index % 2 ? el('code', {}, part) : part));
}

function markdown(text, kind) {
  const box = el('div', {class: `md ${kind || ''}`});
  if (window.renderMarkdown) window.renderMarkdown(text || '', box);
  else box.textContent = text || '';
  return box;
}

// ---------------------------------------------------------------------------------------------------- filtering

function haystack(row, finding) {
  return [row.name, row.title, finding.title, finding.summary, finding.affected, finding.response_note,
          ...finding.items.flatMap((item) => [item.id, item.title, item.author, item.summary, item.text,
                                              ...(item.facts || []).map((fact) => fact[1])])].join('\n').toLowerCase();
}

function visible(row, finding) {
  if (view.cls !== 'all' && finding.class !== view.cls) return false;
  if (view.source !== '*' && !finding.found_by.includes(view.source)) return false;
  if (view.scope !== '*' && finding.scope !== view.scope) return false;
  if (view.missed !== '*') {
    const kind = finding.missed?.kind;
    if (view.missed === 'any' ? !kind : view.missed.startsWith('group:') ? view.data.missed[kind]?.group !== view.missed.slice(6) : kind !== view.missed)
      return false;
  }
  return !view.query || haystack(row, finding).includes(view.query.toLowerCase());
}

const filtering = () => view.cls !== 'all' || view.source !== '*' || view.scope !== '*' || view.missed !== '*' || view.query;

function reset(changes = {}) {
  Object.assign(view, {cls: 'all', source: '*', scope: '*', missed: '*', query: ''}, changes);
  $('search').value = view.query;
}

function show(changes) {
  reset(changes);
  renderFilters();
  renderDetails();
  $('details').scrollIntoView({behavior: 'smooth', block: 'start'});
}

// A count that filters the details when clicked; a zero is plain text.
function link(value, changes, title) {
  if (!value) return el('span', {class: 'zero'}, '0');
  return el('button', {type: 'button', class: 'link', title, onclick: () => show(changes)}, String(value));
}

// --------------------------------------------------------------------------------------------------------- hero

function renderHero() {
  const data = view.data;
  const findings = all();
  const empty = !data.candidates.length;
  const peers = peerGroups().map((source) => source.short).join('、');
  document.title = `CryptVerify 对 NGCC 候选算法的评估汇总 · ${data.label}`;
  $('eyebrow').textContent = `CryptVerify 评估报告 · NGCC 第一轮候选算法 · ${data.label}`;
  const proven = data.candidates.filter((row) => row.cryptverify?.status === 'done').length;
  $('lead').textContent = empty ? '' : 'CryptVerify 用大模型辅助形式化验证：大模型读懂设计文档、写出形式化规格并推进证明，证明器逐步机器检查参考实现与规格功能等价。'
    + '结论因此出自机器检查过的证明，对约束内的全部输入成立，而不是抽样测试或模型的判断；大模型则把这种原本依赖专家逐个手工完成的验证，'
    + `铺开到 NGCC 第一轮${proven === data.candidates.length ? `全部 ${proven} 个` : `的 ${proven} 个`}候选算法。`
    + `本页汇总验证结果，并与同行公开的发现（${peers}）逐项对照。`;
  $('pending').classList.toggle('hidden', !empty);
  $('pending').textContent = `${data.label}的候选算法尚未整理，后续更新。`;
  for (const block of document.querySelectorAll('main > .block, #headline, #classes, #split')) block.classList.toggle('hidden', empty);
  $('family-tabs').replaceChildren(...data.families.map((family) => el('button', {type: 'button', role: 'tab',
    'aria-selected': String(family.id === data.family), onclick: () => selectFamily(family.id)}, family.label)));
  $('family-tabs').classList.toggle('hidden', data.families.length < 2);
  $('built').textContent = data.built_at ? `数据生成于 ${dateTime(data.built_at)}` : '';
  if (empty) return;

  const verified = data.candidates.filter((row) => row.cryptverify?.status === 'done').length;
  const ours = findings.filter((finding) => finding.class !== 'peer').length;
  const theirs = findings.filter((finding) => finding.class !== 'first').length;
  const figure = (value, of, label) => el('div', {}, el('b', {}, String(value), of ? el('small', {}, ` / ${of}`) : null), el('span', {}, label));
  $('headline').replaceChildren(
    figure(verified, data.candidates.length, '个候选算法已由 CryptVerify 完成验证'),
    figure(ours, 0, '项 CryptVerify 的发现'),
    figure(theirs, 0, '项同行公开的发现'),
    figure(findings.length, 0, '项发现合计（同一项多方报告只算一条）'));
  const escaped = findings.filter((finding) => data.missed[finding.missed?.kind]?.group === 'escaped').length;
  $('classes').replaceChildren(...ORDER.map((cls) => {
    const number = count(findings, cls);
    const extra = cls === 'first' ? `占 CryptVerify 全部发现的 ${percent(number, ours)}`
      : cls === 'also' ? `同行的发现中 ${percent(number, theirs)} CryptVerify 也发现` : `其中 ${findings.filter((finding) => finding.missed).length} 项在验证范围内`;
    return el('button', {type: 'button', class: `class-card ${cls}`, onclick: () => show({cls})},
      el('span', {class: 'name'}, mark(cls), CLASSES[cls].label),
      el('span', {class: 'count'}, String(number)),
      el('span', {class: 'extra'}, extra),
      el('p', {}, CLASSES[cls].note),
      el('span', {class: 'go'}, '查看这些发现 →'));
  }),
  // Beside the three classes: what the verification missed inside what its proofs cover.
  el('button', {type: 'button', class: `class-card miss${escaped ? ' some' : ''}`,
                onclick: () => $('trust').scrollIntoView({behavior: 'smooth', block: 'center'})},
    el('span', {class: 'name'}, el('span', {class: 'mark', 'aria-hidden': 'true'}, escaped ? '!' : '✓'), 'CryptVerify 漏判'),
    el('span', {class: 'count'}, String(escaped)),
    el('span', {class: 'extra'}, '证明覆盖范围内，验证后仍出现的问题'),
    el('p', {}, escaped ? '验证通过之后，同行仍在证明覆盖的范围内找到了实现问题或实现与算法不一致。'
      : '凡是证明覆盖到的实现，同行没有再找出一处实现缺陷或实现与算法不一致。'),
    el('span', {class: 'go'}, '看逐项核查 →')));
  $('split').replaceChildren(bar(findings),
    el('div', {class: 'legend'}, ORDER.map((cls) => el('span', {}, mark(cls), `${CLASSES[cls].label} `, el('b', {}, count(findings, cls)),
      `（${percent(count(findings, cls), findings.length)}）`))));
}

// ------------------------------------------------------------------------------------------------------ sources

function renderSources() {
  const data = view.data;
  const findings = all();
  const verified = data.candidates.filter((row) => row.cryptverify).length;
  const done = data.candidates.filter((row) => row.cryptverify?.status === 'done').length;
  // A source that is part of another (ngcc-harness's pseudocode.md, of ngcc.dev) is not listed on its own: what it
  // says, links to and counts goes into the source it belongs to.
  $('source-list').replaceChildren(...data.sources.filter((source) => !source.part_of).map((source) => {
    const cv = source.role === 'cryptverify';
    const parts = [source, ...data.sources.filter((other) => other.part_of === source.id)];
    const found = findings.filter((finding) => finding.found_by.includes(source.id)).length;
    const links = [...new Map(parts.flatMap((part) => part.links || []).map((item) => [item.url, item])).values()];
    const updated = parts.map((part) => part.updated_at).filter(Boolean).sort().pop();
    return el('div', {class: `source-row${cv ? ' cv' : ''}`},
      el('div', {class: 'who'}, el('b', {}, source.label), el('span', {class: `role ${cv ? 'cv' : 'peer'}`}, cv ? '评估对象' : '同行')),
      el('div', {class: 'what'}, parts.map((part) => part.description).filter(Boolean).join(''),
        cv ? ` 已验证 ${verified} 个算法，其中 ${done} 个的发现已整理完成。` : '',
        links.length ? el('div', {class: 'links'}, links.map((item) =>
          el('a', {href: item.url, target: '_blank', rel: 'noopener'}, `${item.label} ↗`))) : null),
      el('div', {class: 'when'}, el('b', {}, `${found} 项发现`), `${parts.reduce((sum, part) => sum + part.items, 0)} 条原始记录`, el('br'),
        updated ? `更新于 ${dateTime(updated)}` : ''));
  }));
}

// --------------------------------------------------------------------------------------------------- capability

function renderCapability() {
  const data = view.data;
  const findings = all();
  const inScope = findings.filter((finding) => data.in_scope.includes(finding.scope));
  const ours = inScope.filter((finding) => finding.class !== 'peer').length;
  const theirs = inScope.filter((finding) => finding.class !== 'first');
  const scopeNames = data.in_scope.map((scope) => data.scopes[scope]).join('与');
  $('capability-lead').textContent = `CryptVerify 做的是功能等价验证，目标是${scopeNames}层面的发现。在这个范围内共有 ${inScope.length} 项发现，`
    + `CryptVerify 报告了 ${ours} 项（${percent(ours, inScope.length)}），其中 ${count(inScope, 'first')} 项是首次发现；`
    + `同行在该范围内公开的 ${theirs.length} 项里，CryptVerify 同样发现 ${count(theirs, 'also')} 项（${percent(count(theirs, 'also'), theirs.length)}）。`;
  const cell = (found, cls, changes) => el('td', {class: `num c-${cls}${count(found, cls) ? '' : ' zero'}`},
    link(count(found, cls), {...changes, cls}, `看这 ${count(found, cls)} 项`));
  $('by-scope').replaceChildren(...Object.entries(data.scopes).map(([scope, label]) => {
    const found = findings.filter((finding) => finding.scope === scope);
    const target = data.in_scope.includes(scope);
    return el('tr', {},
      el('th', {}, label, el('span', {class: `tag${target ? '' : ' out'}`}, target ? '验证范围' : '范围之外')),
      el('td', {class: 'num'}, link(found.length, {scope})),
      ORDER.map((cls) => cell(found, cls, {scope})),
      el('td', {class: 'bar-col'}, bar(found)),
      el('td', {class: 'num rate'}, percent(found.length - count(found, 'peer'), found.length)));
  }));
  $('scope-note').textContent = `设计层面的密码分析和侧信道不是功能等价验证的目标；CryptVerify 在“设计”下的发现，是它在文档中发现的未定义之处，被同行归为设计层面的那几项。`;
  $('by-source').replaceChildren(...peerGroups().map((source) => {
    const found = findings.filter((finding) => finding.found_by.includes(source.id));
    const too = count(found, 'also');
    return el('tr', {},
      el('th', {}, source.short),
      el('td', {class: 'num'}, link(found.length, {source: source.id})),
      el('td', {class: `num c-also${too ? '' : ' zero'}`}, link(too, {source: source.id, cls: 'also'})),
      el('td', {class: 'bar-col'}, el('div', {class: 'bar', role: 'img', 'aria-label': `${percent(too, found.length)} CryptVerify 同样发现`},
        el('i', {class: 'also', style: `width:${found.length ? (too / found.length) * 100 : 0}%`})),
        el('span', {class: 'note'}, percent(too, found.length))));
  }));
  const cv = cvSource();
  const types = new Map();
  for (const item of findings.flatMap((finding) => finding.items))
    if (cv && item.source === cv.id && item.type_label) types.set(item.type_label, (types.get(item.type_label) || 0) + 1);
  $('cv-types').replaceChildren(...[...types].sort((a, b) => b[1] - a[1]).map(([label, number]) =>
    el('span', {class: 'chip'}, label, el('b', {}, number))));

  const missed = findings.filter((finding) => finding.missed);
  const kinds = Object.entries(data.missed).map(([kind, entry]) => [kind, entry, missed.filter((finding) => finding.missed.kind === kind).length])
    .filter(([, , number]) => number).sort((a, b) => b[2] - a[2]);
  // The verification's verdicts against what peers found in its scope: found too, outside what the proof covers,
  // text that does not change the algorithm, right but not written down, and the misses.
  const groups = Object.entries(data.missed_groups || {}).map(([name, entry]) =>
    [name, entry, missed.filter((finding) => data.missed[finding.missed.kind]?.group === name).length]);
  const escaped = groups.find(([name]) => name === 'escaped')?.[2] || 0;
  const unknown = groups.find(([name]) => name === 'unknown')?.[2] || 0;
  $('trust').classList.toggle('hidden', !theirs.length);
  $('trust').classList.toggle('clean', !escaped);
  $('trust-number').textContent = String(escaped);
  $('trust-claim').textContent = escaped ? '证明覆盖范围内，验证通过后仍被同行发现的问题。'
    : `凡是 CryptVerify 证明覆盖到的实现，同行没有再找出一处实现缺陷或实现与算法不一致${unknown ? `（另有 ${unknown} 项新增发现尚未分析）` : ''}。`;
  $('trust-lead').textContent = `形式化验证是否可信，要看验证通过之后还会不会出问题。同行在${scopeNames}层面一共公开了 ${theirs.length} 项发现，逐项对照 CryptVerify 的验证结论：`;
  const row = (cls, label, number, hint, changes) => el('tr', {class: cls},
    el('th', {}, label), el('td', {class: 'num'}, changes && number ? link(number, changes) : String(number)), el('td', {}, hint));
  $('trust-rows').replaceChildren(
    row('found', [mark('also'), 'CryptVerify 同样发现'], count(theirs, 'also'), '验证过程中发现了同一项。', null),
    ...groups.filter(([name, , number]) => name !== 'escaped' && (number || name !== 'unknown'))
      .map(([name, entry, number]) => row('', entry.label, number, entry.hint, {missed: `group:${name}`})),
    row('escaped', '漏判', escaped, data.missed_groups?.escaped?.hint || '', {missed: 'group:escaped'}));
  $('missed-panel').classList.toggle('hidden', !missed.length);
  $('missed-count').textContent = `验证范围内 ${missed.length} 项，逐项有说明`;
  $('missed-lead').textContent = `同行发现、而 CryptVerify 的验证没有报告的${scopeNames}层面发现共 ${missed.length} 项。每一项的具体原因写在它的明细里，按原因归类如下；点数字看对应的发现。`;
  $('missed').replaceChildren(...kinds.map(([kind, entry, number]) => el('tr', {},
    el('th', {}, entry.label), el('td', {class: 'num'}, link(number, {missed: kind})), el('td', {}, entry.hint))));
}

function renderAlgorithms() {
  const rows = view.data.candidates;
  const most = Math.max(1, ...rows.map((row) => row.findings.length));
  const numbers = (findings, changes) => ORDER.map((cls) => el('td', {class: `num c-${cls}${count(findings, cls) ? '' : ' zero'}`},
    changes ? link(count(findings, cls), {...changes, cls}) : String(count(findings, cls))));
  $('by-algo').replaceChildren(...rows.map((row) => {
    const state = row.cryptverify;
    return el('tr', {},
      el('th', {}, el('a', {href: `#algo-${slug(row.name)}`, title: row.title, onclick: () => {
        if (filtering()) { reset(); renderFilters(); renderDetails(); }
      }}, row.name)),
      el('td', {class: `state${state?.status === 'done' ? ' done' : ''}`}, !state ? '尚未验证' : state.status === 'done' ? '已验证' : '发现整理中'),
      numbers(row.findings, {query: row.name}),
      el('td', {class: `num${row.findings.length ? '' : ' zero'}`}, String(row.findings.length)),
      el('td', {class: 'bar-col'}, el('div', {style: `width:${(row.findings.length / most) * 100}%`}, row.findings.length ? bar(row.findings) : null)));
  }));
  const findings = all();
  $('by-algo-total').replaceChildren(el('tr', {}, el('th', {}, '合计'),
    el('td', {class: 'state'}, `${rows.filter((row) => row.cryptverify?.status === 'done').length} / ${rows.length} 已验证`),
    numbers(findings), el('td', {class: 'num'}, String(findings.length)), el('td', {class: 'bar-col'}, bar(findings))));
}

// ------------------------------------------------------------------------------------------------------ filters

function renderFilters() {
  const data = view.data;
  const findings = all();
  $('class-filter').replaceChildren(
    el('button', {type: 'button', role: 'tab', 'aria-selected': String(view.cls === 'all'), onclick: () => choose({cls: 'all'})},
      '全部', el('b', {}, findings.length)),
    ...ORDER.map((cls) => el('button', {type: 'button', role: 'tab', 'aria-selected': String(view.cls === cls), onclick: () => choose({cls})},
      mark(cls), CLASSES[cls].label, el('b', {}, count(findings, cls)))));
  const options = (id, key, entries, every) => {
    $(id).replaceChildren(el('option', {value: '*'}, every), ...entries.filter(([, , number]) => number)
      .map(([value, label, number]) => el('option', {value}, `${label}（${number}）`)));
    $(id).value = view[key];
  };
  options('source-filter', 'source', data.sources.filter((source) => !source.part_of).map((source) =>
    [source.id, `来源：${source.short}`, findings.filter((finding) => finding.found_by.includes(source.id)).length]), '全部来源');
  options('scope-filter', 'scope', Object.entries(data.scopes).map(([scope, label]) =>
    [scope, `类型：${label}`, findings.filter((finding) => finding.scope === scope).length]), '全部类型');
  const missed = findings.filter((finding) => finding.missed);
  options('missed-filter', 'missed', [['any', 'CryptVerify 未报告（验证范围内）', missed.length],
    ...Object.entries(data.missed_groups || {}).map(([name, entry]) =>
      [`group:${name}`, `核查结论：${entry.label}`, missed.filter((finding) => data.missed[finding.missed.kind]?.group === name).length]),
    ...Object.entries(data.missed).map(([kind, entry]) => [kind, `未报告原因：${entry.label}`, missed.filter((finding) => finding.missed.kind === kind).length])],
    '不按未报告原因筛选');
}

function choose(changes) {
  Object.assign(view, changes);
  renderFilters();
  renderDetails();
}

// ----------------------------------------------------------------------------------------------------- findings

function facts(rows) {
  const kept = rows.filter(([, value]) => value);
  return kept.length ? el('dl', {class: 'facts'}, kept.flatMap(([label, value]) => [el('dt', {}, label), el('dd', {}, value)])) : null;
}

function itemBlock(item, row) {
  const source = sourceOf(item.source);
  const cv = source.role === 'cryptverify';
  const named = /^[a-z]+-\d/i.test(item.id) && !cv;  // an id people cite (hash-02-1), not a digest
  const title = item.author || (item.title ? `${named ? `${item.id}：` : ''}${item.title}` : item.id);
  const long = !cv && (item.text || '').length > 900 && (item.summary || item.facts?.length);
  return el('article', {class: `item${cv ? ' cv' : ''} level-${Math.min(item.level || 1, 4)}`},
    el('header', {}, el('span', {class: 'kind'}, groupOf(item.source).short), item.type_label ? el('span', {class: 'badge ok'}, item.type_label) : null,
      el('b', {}, inline(title)),
      el('span', {class: 'meta'}, [item.date, item.repeats > 1 ? `同一内容发了 ${item.repeats} 次` : '', item.parent && item.level > 1 ? '回复' : '',
        item.elsewhere ? `发在 ${item.elsewhere} 的讨论串` : ''].filter(Boolean).join(' · ')),
      item.url ? el('a', {href: item.url, target: '_blank', rel: 'noopener'}, `${source.part_of ? source.short : '原文'} ↗`) : null,
      (item.links || []).map(([label, url]) => el('a', {href: url, target: '_blank', rel: 'noopener'}, `${label} ↗`))),
    item.match_note ? el('p', {class: 'remark same'}, `归并说明：${item.match_note}`) : null,
    item.attachments?.length ? el('p', {class: 'remark'}, '附件：', item.attachments.map((file, index) =>
      [index ? '、' : '', el('a', {href: file.url, target: '_blank', rel: 'noopener'}, file.name)])) : null,
    facts(item.facts || []),
    item.summary && !cv ? markdown(item.summary, 'summary') : null,
    item.text ? el('details', {class: 'original', open: !long}, el('summary', {}, cv ? '发现报告' : '原文'), markdown(item.text, 'text')) : null,
    item.remark ? el('p', {class: 'remark'}, item.remark) : null);
}

function verdict(finding) {
  const sources = finding.found_by.filter((id) => sourceOf(id).role !== 'cryptverify').map((id) => sourceOf(id).short).join('、');
  const text = finding.class === 'first'
    ? (sources ? `CryptVerify 于 ${finding.cv_date} 发现，早于 ${sources} 的公开报告（${finding.first_date}）。` : '只有 CryptVerify 报告了这一项，各同行来源都没有。')
    : finding.class === 'also'
      ? `${sources} 已先公开报告${finding.first_date ? `（最早 ${finding.first_date}）` : ''}；CryptVerify 的验证${finding.cv_date ? `（${finding.cv_date}）` : ''}也发现了同一项。`
      : `由 ${sources} 报告，CryptVerify 未报告。${finding.missed ? '' : `${view.data.scopes[finding.scope]}层面的发现不在功能等价验证的范围内。`}`;
  return el('div', {class: `verdict ${finding.class}`}, el('b', {}, mark(finding.class), CLASSES[finding.class].label), el('span', {}, text));
}

function findingDetail(row, finding) {
  const data = view.data;
  const response = data.responses[finding.response] || finding.response;
  const groups = data.sources.filter((source) => !source.part_of)
    .map((source) => [source, finding.items.filter((item) => groupOf(item.source).id === source.id)]).filter(([, items]) => items.length);
  return el('div', {class: 'finding-detail'},
    el('section', {}, verdict(finding)),
    el('section', {}, finding.summary ? markdown(finding.summary, 'summary') : el('p', {class: 'note'}, '这一项还没有整理摘要，下面是原文。'),
      facts([['影响范围', finding.affected], ['类型', data.scopes[finding.scope]],
             ['设计方回应', finding.class === 'first' && finding.response === 'unreported' ? '尚未公开，设计方未知'
               : finding.response_note ? `${response}：${finding.response_note}` : response]])),
    finding.missed ? el('section', {}, el('h4', {}, 'CryptVerify 的验证为什么没有报告'),
      el('div', {class: 'missed'}, el('span', {class: `badge${finding.missed.kind === 'pending' ? ' warn' : ''}`}, data.missed[finding.missed.kind]?.label || finding.missed.kind),
        finding.missed.reason || '这一项是新出现的，原因还没有分析。')) : null,
    groups.map(([source, items]) => el('section', {},
      el('h4', {}, `${source.label}（${items.length} 条）`), items.map((item) => itemBlock(item, row)))));
}

function findingRow(row, finding) {
  const id = `${row.name}:${finding.id}`;
  const open = view.open.has(id);
  const response = finding.response === 'unreported' ? null : finding.response;
  const node = el('div', {class: `finding${open ? ' open' : ''}`, 'data-id': id});
  const toggle = () => {
    if (view.open.has(id)) view.open.delete(id); else view.open.add(id);
    node.replaceWith(findingRow(row, finding));
  };
  node.append(el('button', {type: 'button', class: 'finding-row', 'aria-expanded': String(open), onclick: toggle},
    el('span', {class: 'clsbox'}, el('span', {class: `cls ${finding.class}`, title: CLASSES[finding.class].note}, mark(finding.class), CLASSES[finding.class].short)),
    el('span', {class: 'title'}, el('b', {}, inline(finding.title)), finding.pending ? el('span', {class: 'badge todo'}, '新增，待归并') : null,
      finding.affected ? el('span', {class: 'sub'}, finding.affected) : null,
      finding.missed ? el('span', {class: 'sub'}, `CryptVerify 未报告：${view.data.missed[finding.missed.kind]?.label || finding.missed.kind}`) : null),
    el('span', {class: 'scope'}, view.data.scopes[finding.scope] || finding.scope),
    el('span', {class: 'by'}, finding.found_by.map((source) => el('span', {class: `src${sourceOf(source).role === 'cryptverify' ? ' cv' : ''}`}, sourceOf(source).short))),
    el('span', {class: 'date', title: finding.class === 'first' ? 'CryptVerify 发现的日期' : '最早公开报告的日期'},
      finding.class === 'first' ? finding.cv_date : finding.first_date || '—'),
    el('span', {class: 'resp'}, response ? el('span', {class: `badge ${RESPONSE_TONE[response] || ''}`, title: finding.response_note || undefined},
      view.data.responses[response] || response) : el('span', {class: 'badge quiet'}, '尚未公开')),
    el('span', {class: 'chev', 'aria-hidden': 'true'}, '›')));
  if (open) node.append(findingDetail(row, finding));
  return node;
}

function candidateSection(row) {
  const findings = row.findings.filter((finding) => visible(row, finding));
  if (filtering() && !findings.length) return null;
  const state = row.cryptverify;
  const notes = [];
  if (!state) notes.push('CryptVerify 尚未验证这个算法');
  else if (state.status !== 'done') notes.push(`CryptVerify 对这个算法的发现还没有整理完成${state.records ? `（各环节有 ${state.records} 条原始记录，未经核对）` : ''}，暂未列入`);
  if (row.findings.some((finding) => finding.pending)) notes.push('有新增的条目尚未与已有发现归并，暂时单独列出');
  return el('section', {class: 'candidate', id: `algo-${slug(row.name)}`},
    el('header', {class: 'candidate-head'},
      el('h3', {}, row.name), row.title !== row.name ? el('span', {class: 'full'}, row.title) : null,
      el('span', {class: 'tally'}, ORDER.map((cls) => el('span', {title: CLASSES[cls].label}, mark(cls), count(row.findings, cls)))),
      el('span', {class: 'ext'}, row.links.map((item) => el('a', {href: item.url, target: '_blank', rel: 'noopener'}, `${item.label} ↗`)))),
    notes.length ? el('p', {class: 'candidate-note'}, notes.join('；')) : null,
    findings.length ? findings.map((finding) => findingRow(row, finding)) : el('p', {class: 'none'}, '各来源都没有发现。'),
    !filtering() && row.other.length ? el('details', {class: 'other'},
      el('summary', {}, `不计为发现的条目（${row.other.reduce((sum, group) => sum + group.items.length, 0)} 条）`),
      row.other.map((group) => el('div', {class: 'group'}, el('p', {}, group.note), group.items.map((item) => itemBlock(item, row))))) : null);
}

function renderDetails() {
  const sections = view.data.candidates.map(candidateSection).filter(Boolean);
  $('candidates').replaceChildren(...sections);
  const total = all().length;
  const shown = view.data.candidates.reduce((sum, row) => sum + row.findings.filter((finding) => visible(row, finding)).length, 0);
  $('shown').replaceChildren(`显示 ${shown} / ${total} 项发现，${sections.length} 个算法。`,
    filtering() ? el('button', {type: 'button', class: 'link', onclick: () => { reset(); renderFilters(); renderDetails(); }}, '清除筛选') : '');
  $('empty').classList.toggle('hidden', sections.length > 0);
}

function renderMethod() {
  const data = view.data;
  const p = (...children) => el('p', {}, ...children);
  $('method-text').replaceChildren(
    p(el('b', {}, '怎样算一项发现。'), '每个来源的原始记录（一条论坛留言、清单里的一条、ePrint 论文的一条结论、CryptVerify 发现报告里的一条）先按算法归拢，再逐条阅读、按内容归并：'
      + '说的是同一个问题的并成一项发现，并写出中文标题和摘要；不报告任何问题的留言（致谢、版本公告），以及经核对不构成缺陷的条目（例如 ICCS 的 API 说明已有约定的字节内位序），单独列在算法末尾并写明原因，不计入统计。同一来源把同一处缺口分列成几条的，并为一项。归并是人工与模型阅读后的判断，每项发现都保留全部原文和链接可供核对。'),
    p(el('b', {}, '怎样判定归属。'), mark('first'), 'CryptVerify 首次发现：CryptVerify 报告了这一项，且没有任何同行来源报告，或同行的报告日期都晚于 CryptVerify。',
      mark('also'), 'CryptVerify 同样发现：同行先报告（或日期不明），CryptVerify 的验证也得到了同一项。',
      mark('peer'), '同行发现：只有同行报告。日期取各来源自己标注的日期；CryptVerify 的日期是该算法验证完成的日期。'),
    p(el('b', {}, '验证范围。'), `CryptVerify 验证的是参考实现与设计文档在功能上是否一致，目标是${data.in_scope.map((scope) => data.scopes[scope]).join('与')}层面的发现；`
      + '设计层面的密码分析与侧信道不在其内。范围内而 CryptVerify 未报告的每一项，都写明了原因。'),
    p(el('b', {}, '漏判怎样统计。'), '同行在验证范围内发现而 CryptVerify 未报告的每一项，都对照 CryptVerify 实际证明的内容核查原因：'
      + '问题在证明覆盖之外（约束外的输入、未验证的优化实现等）、只是文档文字、或算法验证无误而文档歧义未单独记录的，分别计数；'
      + '只有问题落在证明覆盖范围之内、验证却没有发现的，才计为漏判。'),
    p(el('b', {}, '更新方式。'), '各同行来源由本仓库的 harness 重新抓取，CryptVerify 的结果是一个结果文件；新增的条目在归并前会单独列出并标注“新增，待归并”。本页不对发现评定严重程度。'));
}

function render() {
  renderHero();
  if (!view.data.candidates.length) return;
  renderSources();
  renderCapability();
  renderAlgorithms();
  renderFilters();
  renderDetails();
  renderMethod();
}

async function selectFamily(name) {
  const response = await fetch(`data/${encodeURIComponent(name)}.json`);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  view.data = await response.json();
  view.family = name;
  const params = new URLSearchParams(location.search);
  params.set('family', name);
  history.replaceState(null, '', `?${params}${location.hash}`);
  render();
}

$('source-filter').addEventListener('change', (event) => choose({source: event.target.value}));
$('scope-filter').addEventListener('change', (event) => choose({scope: event.target.value}));
$('missed-filter').addEventListener('change', (event) => choose({missed: event.target.value}));
let typing;
$('search').addEventListener('input', (event) => {
  clearTimeout(typing);
  typing = setTimeout(() => { view.query = event.target.value.trim(); renderDetails(); }, 150);
});

selectFamily(view.family).then(() => {
  const opened = [...view.open][0];
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  else if (opened) [...document.querySelectorAll('.finding')].find((node) => node.dataset.id === opened)?.scrollIntoView({block: 'center'});
}).catch((error) => { $('lead').textContent = `读取失败：${error.message}`; });
