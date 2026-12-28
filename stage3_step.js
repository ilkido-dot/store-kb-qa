// run_stage3.py 用的一步（v2 第 3 階段量測）：不呼叫 API，只跑 lb 的 Code 節點原程式。不要單獨跑
// 用法：node stage3_step.js <lb 資料夾>，在 for rag 資料夾裡執行，從 stdin 讀 JSON，結果用 JSON 印出來：
//   {step:'start', text, context}   題目變成 n8n 裡的樣子：context → decide.js 產生草稿 → prepare.js 產生 known、asked_label、booked_label
//   {step:'decide', prepare, raw}   decide.js 決定走哪條路；走 AI 的，店家資料換成整份知識庫
//   {step:'check', decide, raw}     check-answer.js 檢查 AI 的回答，白名單 C（主要結果）和 B（對照）各一次
//   {step:'starts', rows:[…]}       一次檢查很多題的 context，只回報哪一題有錯
// 「現在」固定是 2026-12-09（三）12:00，跟離線重播一樣
const fs = require('fs');
const path = require('path');
const LB = process.argv[2];
const NOW = '2026-12-09T12:00:00+08:00';
const code = f => fs.readFileSync(path.join(LB, 'nodes', f), 'utf8').replace(/\r\n/g, '\n');
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const S = JSON.parse(fs.readFileSync(path.join(LB, 'test-data', 'store-data.json'), 'utf8'));
const FIELDS = ['date', 'time', 'people', 'name', 'phone'];

async function run(src, input, nodes) {
  const wrap = x => (Array.isArray(x) ? x : [x]).map(json => ({ json }));
  const items = wrap(input);
  const $ = n => {
    if (!(n in nodes)) throw new Error('沒準備的節點：' + n);
    const a = wrap(nodes[n]);
    return { first: () => a[0] ?? { json: {} }, all: () => a };
  };
  return (await new AsyncFunction('$input', '$', src).call({ helpers: {} }, { first: () => items[0], all: () => items }, $))[0].json;
}
const withId = (r, i) => ({ id: i + 1, ...r });   // prepare.js 只收有 id 的列
const prepareNodes = (text, draft) => ({
  'Current Message': { source: 'test', kind: 'text', user_id: 'U_stage3', reply_token: null, text, now_iso: NOW, is_test: true, event_id: null },
  'Get Draft': draft ?? {}, 'Get Bookings': [],
  'Get Store Info': S.store_info.map(withId), 'Get Menu': S.menu.map(withId), 'Get Performances': S.performances.map(withId),
});

// 訂位談到一半：把 context 當成「前一則訂位訊息」交給 decide.js，拿它存的草稿。草稿跟 context 有一欄不一樣就報錯
async function draftOf(c) {
  const part = (s, sep, n) => (s === null ? [null, null, null] : String(s).split(sep).map(Number)).slice(0, n);
  const [year, month, day] = part(c.date, '-', 3), [hour, minute] = part(c.time, ':', 2);
  const ai = { intent: 'booking', has_question: false, topics: [], date_kind: c.date === null ? 'none' : 'absolute', date_offset: null, week: null, weekday: null,
    year, month, day, hour, minute, period: null, people: c.people, name: c.name, phone: c.phone, pick: null, room_type: null };
  const p = await run(code('prepare.js'), {}, prepareNodes('（前一則訂位訊息）', null));
  const o = await run(code('decide.js'), { text: JSON.stringify(ai) }, { Prepare: p });
  if (o.draft_op !== 'upsert' || !o.draft_next) throw new Error('context 沒有留下草稿（decide.js 的動作是 ' + o.action + '，errors：' + (o.errors.join('、') || '無') + '）');
  const diff = FIELDS.filter(f => (o.draft_next[f] || null) !== c[f]);
  if (diff.length) throw new Error('草稿跟 context 不一致：' + diff.map(f => f + ' 給的是 ' + JSON.stringify(c[f]) + '，草稿是 ' + JSON.stringify(o.draft_next[f] ?? null)).join('；') + '（errors：' + (o.errors.join('、') || '無') + '）');
  const want = FIELDS.filter(f => c[f] === null).join(',') || 'room_type';
  if (o.draft_next.asked !== want) throw new Error('草稿問的欄位是 ' + o.draft_next.asked + '，應該是 ' + want);
  return { id: 1, ...o.draft_next, user_id: 'U_stage3', updatedAt: '2026-12-09T03:55:00.000Z' };
}
async function start(text, context) {
  const p = await run(code('prepare.js'), {}, prepareNodes(text, context ? await draftOf(context) : null));
  if (context) {   // prepare.js 也要真的讀到這份草稿
    const bad = FIELDS.filter(f => (p.draft?.[f] ?? null) !== context[f]);
    if (bad.length) throw new Error('prepare.js 讀到的草稿跟 context 不一致：' + bad.join('、'));
  }
  return p;
}

// 指明別家分店：現在的 n8n 直接轉給店家；知識庫版有 20 家的資料，要走 AI。
// 判斷照 decide.js 原程式；判定是別家之後，才用換掉這一行的複本再跑一次，拿走 AI 時的回覆前後文和通知
const OTHER_LINE = "if (otherStoreRule) return { mode: 'other_store', push };";
async function decide(prepare, raw) {
  const src = code('decide.js');
  const first = await run(src, { text: raw }, { Prepare: prepare });
  let o = first;
  if (first.answer_mode === 'other_store') {
    if (src.split(OTHER_LINE).length !== 2) throw new Error('decide.js 裡找不到店名規則那一行');
    o = await run(src.replace(OTHER_LINE, "if (otherStoreRule) return { mode: 'ai', ...qaPack(topics) };"), { text: raw }, { Prepare: prepare });
    const same = ['action', 'intent', 'has_question', 'draft_op', 'draft_next', 'booking_op', 'booking', 'missing', 'errors'];
    if (o.answer_mode !== 'ai' || same.some(k => JSON.stringify(o[k]) !== JSON.stringify(first[k]))) throw new Error('改走知識庫之後，訂位的部分變了');
  }
  const out = { ...o, route: first.answer_mode };
  if (o.answer_mode === 'ai') {
    // decide.js 給 AI 的資料分三段：今天的日期＋店家資訊、菜單、那一天的節目（問表演才有）。這裡只留日期和節目，其他換成整份知識庫
    const parts = o.qa_data.split('\n\n');
    const today = parts[0].split('\n')[0];
    if (!/^今天是 2026 年 12\/9（三）$/.test(today) || parts.length > 3 || (parts[2] && !/的表演：\n/.test(parts[2]))) throw new Error('decide.js 給 AI 的資料格式跟預期不同');
    const show = first.answer_mode === 'other_store' || !parts[2] ? '' : '[民權店節目表]\n' + parts[2];   // 節目表是民權店的，問別家時不給
    out.qa_extra = [today, show].filter(Boolean).join('\n\n');
    out.qa_data = [today, kb(), show].filter(Boolean).join('\n\n');
    out.table = { menu: o.qa_menu, prices: o.qa_prices };
  }
  return out;
}

let KB = null;
function kb() {   // 跟 run_a.py 一樣，每段前面加上 [段落 id]
  if (KB === null) {
    const rows = fs.readFileSync('chunks.jsonl', 'utf8').split(/\r?\n/).filter(Boolean).map(l => JSON.parse(l));
    if (rows.length !== 708) throw new Error('chunks.jsonl 是 ' + rows.length + ' 段，不是 708 段');
    KB = rows.map(c => '[' + c.id + ']\n' + c.text).join('\n\n');
  }
  return KB;
}
function kbWhitelist() {   // 白名單 C，跟 pipeline_replay.js 一樣
  const menu = JSON.parse(fs.readFileSync('menu.json', 'utf8'));
  const prices = new Set(menu.map(m => Number(m.price)));
  for (const m of kb().matchAll(/NT\$\s?([\d,]+)|([\d,]+)\s?元/g)) prices.add(Number((m[1] ?? m[2]).replace(/,/g, '')));
  return { menu: menu.map(m => m.name), prices: [...prices] };
}
async function check(d, raw) {
  const performers = [...new Set(S.performances.map(r => r.performer))];   // 節目表的四組；知識庫的表演者也是這四組
  const one = wl => run(code('check-answer.js'), { text: raw }, { Decide: { ...d, qa_menu: wl.menu, qa_prices: wl.prices, qa_performers: performers } });
  const c = await one(kbWhitelist()), b = await one(d.table);
  const m = raw.match(/\{[\s\S]*\}/);
  let found = null, answer = null;
  try { const a = JSON.parse(m[0]); found = a.found ?? null; answer = a.answer ?? null; } catch { /* 不是 JSON，check-answer.js 會記 */ }
  return { reply: c.reply, push: c.push, found, answer, c: { ok: c.answer_ok, problems: c.answer_problems }, b: { ok: b.answer_ok, problems: b.answer_problems } };
}

(async () => {
  const q = JSON.parse(fs.readFileSync(0, 'utf8'));
  let r;
  if (q.step === 'start') r = await start(q.text, q.context);
  else if (q.step === 'decide') r = await decide(q.prepare, q.raw);
  else if (q.step === 'check') r = await check(q.decide, q.raw);
  else if (q.step === 'starts') {
    r = [];
    for (const x of q.rows) try { await start(x.question, x.context); } catch (e) { r.push([x.id, e.message]); }
  } else throw new Error('不認得的 step');
  process.stdout.write(JSON.stringify(r));
})().catch(e => { process.stderr.write(e.message); process.exit(1); });
