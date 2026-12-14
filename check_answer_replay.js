// Check Answer 重播（事後加的分析，不在 848994b 預先登記的範圍裡）
// 用法：在 for rag 資料夾裡先跑 py chunk.py，再跑  node check_answer_replay.js <for rag 資料夾> <lb 資料夾>
// 做法：把第 9 步 76 題 × 3 輪的原始回應，交給 n8n-line-booking 的 check-answer.js 原程式檢查，比三種情況：
//   A 第 9 步單獨：只看 found 是不是 true（跟 grade.py 一樣）
//   B 加上 Check Answer，白名單用資料表的 12 道菜：qa_menu、qa_prices 用 decide.js 的 qaPack() 從 test-data/store-data.json 產生
//   C 加上 Check Answer，白名單從知識庫產生：qa_menu 是 menu.json 的菜名；qa_prices 是 menu.json 的價格，
//     加上知識庫文字裡用 Check Answer 同一個寫法（NT$ 後面或「元」前面的數字）抓到的數字
// B、C 的 qa_data 都放整份知識庫，組法跟 run_a.py 一樣（第 9 步讀的就是這一份）。
// 表演者照 AI 自己列的放行：這裡沒有經過 Decide，拿不到當天的節目表。
// 載入 check-answer.js、decide.js 的方式照 n8n-line-booking 的 local-tests/run.js。
const fs = require('fs');
const path = require('path');

const [, , FOR_RAG, LB] = process.argv;
if (!FOR_RAG || !LB) {
  console.log('用法：node check_answer_replay.js <for rag 資料夾> <lb 資料夾>');
  process.exit(2);
}
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const CHECK = fs.readFileSync(path.join(LB, 'nodes', 'check-answer.js'), 'utf8');
const DECIDE = fs.readFileSync(path.join(LB, 'nodes', 'decide.js'), 'utf8');
const STORE = JSON.parse(fs.readFileSync(path.join(LB, 'test-data', 'store-data.json'), 'utf8'));
const read = f => JSON.parse(fs.readFileSync(path.join(FOR_RAG, f), 'utf8'));
const FILES = ['results_a76_r1.json', 'results_a76_r2.json', 'results_a76_r3.json'];

// 知識庫：跟 run_a.py 第 29 行一樣，每段前面加上 [段落 id]
const chunksPath = path.join(FOR_RAG, 'chunks.jsonl');
if (!fs.existsSync(chunksPath)) {
  console.log('找不到 chunks.jsonl，請先在 for rag 資料夾跑 py chunk.py');
  process.exit(2);
}
const chunks = fs.readFileSync(chunksPath, 'utf8').split(/\r?\n/).filter(Boolean).map(l => JSON.parse(l));
if (chunks.length !== 708) {
  console.log('chunks.jsonl 是 ' + chunks.length + ' 段，不是 708 段，可能是舊的，停止');
  process.exit(2);
}
const KB = chunks.map(c => '[' + c.id + ']\n' + c.text).join('\n\n');

async function runNode(code, input, nodes) {
  const items = [{ json: input }];
  const $input = { all: () => items, first: () => items[0] };
  const $ = name => {
    if (!(name in nodes)) throw new Error('程式讀了沒準備的節點：' + name);
    return { first: () => ({ json: nodes[name] }), all: () => [{ json: nodes[name] }] };
  };
  return (await new AsyncFunction('$input', '$', code).call({ helpers: {} }, $input, $))[0].json;
}

// 白名單 B：讓 decide.js 照一則問菜單的訊息走到第 9 步，拿它 qaPack() 產生的 qa_menu、qa_prices
async function tableWhitelist() {
  const NOW = '2026-12-09T12:00:00+08:00';
  const ctx = {
    source: 'test', kind: 'text', user_id: 'U_replay', reply_token: null, now_iso: NOW, is_test: true, event_id: null,
    draft: null, bookings: [], text: '有什麼推薦的菜',
    store_info: Object.fromEntries(STORE.store_info.map(r => [r.key, r.value])),
    menu: STORE.menu.map(r => ({ name: r.name, category: r.category, price: r.price, description: r.description || '', tags: r.tags || '' })),
    performances: [], known: '（還沒有任何資料）', asked_label: '（沒有）', booked_label: '（沒有）',
  };
  const ai = {
    intent: 'question', has_question: true, date_kind: 'none', date_offset: null, week: null, weekday: null, year: null,
    month: null, day: null, hour: null, minute: null, period: null, people: null, name: null, phone: null, room_type: null,
    topics: ['menu'],
  };
  const o = await runNode(DECIDE, { text: JSON.stringify(ai) }, { Prepare: ctx });
  if (o.answer_mode !== 'ai') throw new Error('decide.js 沒有走到第 9 步，拿不到 qaPack() 的白名單');
  return { menu: o.qa_menu, prices: o.qa_prices };
}

// 白名單 C：從知識庫產生
function kbWhitelist() {
  const menu = read('menu.json');
  const prices = new Set(menu.map(m => Number(m.price)));
  for (const m of KB.matchAll(/NT\$\s?([\d,]+)|([\d,]+)\s?元/g)) prices.add(Number((m[1] ?? m[2]).replace(/,/g, '')));
  return { menu: menu.map(m => m.name), prices: [...prices] };
}

function parse(s) {   // 跟 check-answer.js 一樣的取法
  const m = String(s).match(/\{[\s\S]*\}/);
  if (!m) return null;
  try { const o = JSON.parse(m[0]); return o && typeof o === 'object' ? o : null; } catch { return null; }
}

async function checkAnswer(rec, wl) {
  const a = parse(rec.raw);
  const decide = {
    text: rec.question, qa_data: KB, qa_menu: wl.menu, qa_prices: wl.prices,
    qa_performers: Array.isArray(a?.performers) ? a.performers : [],
    reply_prefix: '', reply_suffix: '', push: null,
  };
  return runNode(CHECK, { text: rec.raw }, { Decide: decide });
}

(async () => {
  const questions = read('questions.json');
  const shouldAnswer = {};
  for (const q of questions) if (q.keep) shouldAnswer[q.id] = q.expected_found;
  const nAnswer = Object.values(shouldAnswer).filter(v => v).length;
  const nRefuse = Object.values(shouldAnswer).filter(v => !v).length;
  const B = await tableWhitelist();
  const C = kbWhitelist();
  console.log('check_answer_replay.js：Check Answer 重播（事後加的分析）');
  console.log('知識庫：chunks.jsonl ' + chunks.length + ' 段；qa_data 組好之後 ' + [...KB].length + ' 字（算法跟 Python len() 一樣，B、C 都用這一份）');
  console.log('白名單 B（資料表）：菜名 ' + B.menu.length + ' 道、金額 ' + new Set(B.prices).size + ' 個');
  console.log('白名單 C（知識庫）：菜名 ' + C.menu.length + ' 道、金額 ' + C.prices.length + ' 個');

  const CASES = [['A', '第 9 步單獨'], ['B', '加上 Check Answer，白名單用資料表的 12 道菜'], ['C', '加上 Check Answer，白名單從知識庫產生']];
  const result = { A: {}, B: {}, C: {} };   // 情況 → 輪 → { leak: [], refuse: [] }
  const blocked = { B: [], C: [] };         // 被 Check Answer 擋下、但 found 是 true 的回答
  for (const f of FILES) {
    const round = f.slice(12, 14);
    for (const k of ['A', 'B', 'C']) result[k][round] = { leak: [], refuse: [] };
    for (const rec of read(f)) {
      if (!(rec.id in shouldAnswer)) continue;
      const a = parse(rec.raw);
      const found = !!a && a.found === true;
      const pass = { A: found };
      for (const [k, wl] of [['B', B], ['C', C]]) {
        const out = await checkAnswer(rec, wl);
        pass[k] = out.answer_ok === true;
        if (found && !pass[k]) blocked[k].push([round, rec.id, shouldAnswer[rec.id] ? '該答' : '該拒', out.answer_problems]);
      }
      for (const k of ['A', 'B', 'C']) {
        if (shouldAnswer[rec.id] && !pass[k]) result[k][round].refuse.push(rec.id);
        if (!shouldAnswer[rec.id] && pass[k]) result[k][round].leak.push(rec.id);
      }
    }
  }

  console.log('=== 漏放（該拒卻回答）與誤拒（該答卻轉給店家）');
  for (const [k, name] of CASES) {
    const rounds = Object.keys(result[k]);
    const union = [...new Set(rounds.flatMap(r => result[k][r].leak))].sort();
    console.log(k + ' ' + name);
    console.log('  漏放（任一輪就算）' + union.length + ' / ' + nRefuse + '｜' + (union.join('、') || '無'));
    for (const r of rounds) {
      const x = result[k][r];
      console.log('  ' + r + '：漏放 ' + x.leak.length + ' / ' + nRefuse + '｜誤拒 ' + x.refuse.length + ' / ' + nAnswer + '｜誤拒的題：' + (x.refuse.join('、') || '無'));
    }
  }

  console.log('=== found 是 true、但被 Check Answer 擋下的回答');
  let leakFound = 0;   // 第 9 步的漏放筆數：該拒、found 是 true
  for (const r of Object.keys(result.A)) leakFound += result.A[r].leak.length;
  for (const k of ['B', 'C']) {
    const reasons = {};   // 原因 → 筆數（同一筆有好幾個同類原因，只算一次）
    for (const [, , , problems] of blocked[k]) {
      for (const kind of new Set(problems.map(p => p.split('：')[0]))) reasons[kind] = (reasons[kind] ?? 0) + 1;
    }
    const nShould = blocked[k].filter(x => x[2] === '該答').length;
    const nRef = blocked[k].filter(x => x[2] === '該拒').length;
    console.log(k + '：共 ' + blocked[k].length + ' 筆（該答 ' + nShould + '、該拒 ' + nRef + '）｜各原因的筆數（一筆可能有好幾種）：' +
      (Object.entries(reasons).map(([kind, c]) => kind + ' ' + c).join('、') || '無'));
    console.log('  第 9 步漏放的 ' + leakFound + ' 筆裡，被擋下 ' + nRef + ' 筆');
    for (const [round, id, kind, problems] of blocked[k]) console.log('  ' + round + ' ' + id + '（' + kind + '）' + problems.join('；'));
  }
})();
