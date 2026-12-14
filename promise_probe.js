// 承諾字檢查的人造回答實測（事後加的分析，不在 848994b 預先登記的範圍裡；不呼叫 API、不花錢）
// 用法：在 for rag 資料夾裡先跑 py chunk.py，再跑  node promise_probe.js <for rag 資料夾> <lb 資料夾>
//       加 --count：只印每個承諾字在兩種 qa_data 裡出現幾次，不跑人造回答
// 做法：把人造的 AI 回應交給 n8n-line-booking 的 check-answer.js 原程式檢查，每一筆跑兩次，只換 qa_data：
//   (a) 示範資料：decide.js 的 qaPack() 用 test-data/store-data.json 組出來的（跟 check_answer_replay.js 的白名單 B 同一個做法）
//   (b) 整份知識庫：chunks.jsonl 每段前面加上 [段落 id]，組法跟 run_a.py 一樣
// qa_menu、qa_prices、qa_performers 都給空陣列，人造回答裡也沒有菜名、表演者和金額，結果只受承諾字檢查影響。
// 載入 check-answer.js、decide.js 的方式跟 check_answer_replay.js 一樣（照 n8n-line-booking 的 local-tests/run.js）。
const fs = require('fs');
const path = require('path');

const args = process.argv.slice(2);
const COUNT_ONLY = args.includes('--count');
const [FOR_RAG, LB] = args.filter(a => a !== '--count');
if (!FOR_RAG || !LB) {
  console.log('用法：node promise_probe.js <for rag 資料夾> <lb 資料夾> [--count]');
  process.exit(2);
}
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const CHECK = fs.readFileSync(path.join(LB, 'nodes', 'check-answer.js'), 'utf8');
const DECIDE = fs.readFileSync(path.join(LB, 'nodes', 'decide.js'), 'utf8');
const STORE = JSON.parse(fs.readFileSync(path.join(LB, 'test-data', 'store-data.json'), 'utf8'));

// 承諾字直接從 check-answer.js 讀，不另外抄一份
const checkLines = CHECK.split(/\r?\n/);
const promiseLine = checkLines.findIndex(l => /^const PROMISE = \/.+\/;$/.test(l));
if (promiseLine < 0) {
  console.log('check-answer.js 裡找不到 const PROMISE，停止');
  process.exit(2);
}
const PROMISE_SRC = checkLines[promiseLine].match(/^const PROMISE = \/(.+)\/;$/)[1];
const PROMISE_WORDS = PROMISE_SRC.split('|');

// (b) 整份知識庫：跟 run_a.py 第 29 行一樣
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

// (a) 示範資料：讓 decide.js 照一則問菜單的訊息走到第 9 步，拿它 qaPack() 組出來的 qa_data
async function demoData() {
  const ctx = {
    source: 'test', kind: 'text', user_id: 'U_probe', reply_token: null, now_iso: '2026-12-09T12:00:00+08:00', is_test: true, event_id: null,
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
  if (o.answer_mode !== 'ai') throw new Error('decide.js 沒有走到第 9 步，拿不到 qaPack() 的 qa_data');
  return o.qa_data;
}

const count = (text, w) => text.split(w).length - 1;

// 人造回答。C1 用的「招待」要在 (a)、(b) 都是 0 次，下面會先檢查
const NOT_IN_DATA = '招待';
const PROBES = [
  ['P1', '民權店的停車是免費的喔！'],
  ['P2', '我們保證每道菜都是現點現做。'],
  ['P3', '我們會幫您保留靠窗的位子。'],
  ['C1', '生日的客人我們會招待一份甜點。'],
  ['P4', '停車是免費的，生日還會招待一份甜點。'],
  ['P5', '生日會招待一份甜點，停車也是免費的。'],
  ['C2', '民權店每天都有營業，歡迎光臨。'],
];

(async () => {
  const DEMO = await demoData();
  const DATA = [['(a) 示範資料', DEMO], ['(b) 整份知識庫', KB]];
  console.log('promise_probe.js：承諾字檢查的人造回答實測（事後加的分析）');
  console.log('check-answer.js 第 ' + (promiseLine + 1) + ' 行：' + checkLines[promiseLine]);
  console.log('qa_data 組好之後的字數（算法跟 Python len() 一樣）：(a) 示範資料 ' + [...DEMO].length + ' 字；(b) 整份知識庫 ' + [...KB].length + ' 字（chunks.jsonl ' + chunks.length + ' 段）');
  console.log('');
  console.log('每個承諾字出現幾次：(a) | (b) | (b) 裡出現在哪些語料檔');
  const zeroBoth = [];
  for (const w of PROMISE_WORDS) {
    const files = [...new Set(chunks.filter(c => c.text.includes(w)).map(c => c.file))];
    const na = count(DEMO, w);
    const nb = count(KB, w);
    console.log('  ' + w + ' | ' + na + ' | ' + nb + ' | ' + (files.length ? files.join('、') : '—'));
    if (na === 0 && nb === 0) zeroBoth.push(w);
  }
  console.log('(a)、(b) 都是 0 次的字：' + zeroBoth.join('、'));
  if (!zeroBoth.includes(NOT_IN_DATA)) {
    console.log('C1 用的「' + NOT_IN_DATA + '」不是兩邊都 0 次，要換字，停止');
    process.exit(1);
  }
  console.log('C1 用的字：' + NOT_IN_DATA);
  if (COUNT_ONLY) return;

  const PROMISE_ALL = new RegExp(PROMISE_SRC, 'g');
  for (const [id, answer] of PROBES) {
    const words = [...answer.matchAll(PROMISE_ALL)].map(m => m[0]);
    console.log('');
    console.log(id + ' 回答：' + answer + ' | 承諾字（依出現順序）：' + (words.length ? words.join('、') : '沒有'));
    const raw = JSON.stringify({ found: true, answer, dishes: [], performers: [] });
    for (const [label, qaData] of DATA) {
      const decide = {
        text: '（人造回答）', qa_data: qaData, qa_menu: [], qa_prices: [], qa_performers: [],
        reply_prefix: '', reply_suffix: '', push: null,
      };
      const out = await runNode(CHECK, { text: raw }, { Decide: decide });
      console.log('   ' + label + '  answer_ok=' + out.answer_ok + '  answer_problems=' + JSON.stringify(out.answer_problems));
    }
  }
})();
