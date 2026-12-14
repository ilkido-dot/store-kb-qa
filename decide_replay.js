// decide.js 重播：用 n8n-line-booking 的 decide.js 原程式，重播 Read Message 76 題 × 3 輪的輸出，
// 判斷每則訊息走哪一條路，再跟 route.py 逐筆對照。客人收到的模板內容也一起印出來。
// 用法：在 for rag 資料夾裡跑  node decide_replay.js <for rag 資料夾> <lb 資料夾>
//       （會呼叫 py route.py，所以要在 for rag 資料夾裡跑；找不到 py 就改用 python3、python）
// 設定：客人當成新客人（沒有草稿、沒有訂位），店家資料用 lb 的 test-data/store-data.json，
//       「今天」固定成 2026-12-09（跑 76 題的那一天），表演模板才每次都一樣。
// 載入 decide.js 的方式照 n8n-line-booking 的 local-tests/run.js。
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const [, , FOR_RAG, LB] = process.argv;
if (!FOR_RAG || !LB) {
  console.log('用法：node decide_replay.js <for rag 資料夾> <lb 資料夾>');
  process.exit(2);
}
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const DECIDE = fs.readFileSync(path.join(LB, 'nodes', 'decide.js'), 'utf8');
const STORE = JSON.parse(fs.readFileSync(path.join(LB, 'test-data', 'store-data.json'), 'utf8'));
const FILES = ['results_rm_r1.json', 'results_rm_r2.json', 'results_rm_r3.json'];

const NOW = '2026-12-09T12:00:00+08:00';
const today = new Date(Date.parse(NOW) + 8 * 3600e3).toISOString().slice(0, 10);
const last = new Date(Date.parse(today + 'T00:00:00Z') + 60 * 86400e3).toISOString().slice(0, 10);
const ctxBase = {   // 跟 Prepare 對新客人的輸出一樣：沒有草稿、沒有訂位
  source: 'test', kind: 'text', user_id: 'U_replay', reply_token: null, now_iso: NOW, is_test: true, event_id: null,
  draft: null, bookings: [],
  store_info: Object.fromEntries(STORE.store_info.map(r => [r.key, r.value])),
  menu: STORE.menu.map(r => ({ name: r.name, category: r.category, price: r.price, description: r.description || '', tags: r.tags || '' })),
  performances: STORE.performances.filter(r => r.date >= today && r.date <= last)
    .map(r => ({ date: r.date, start: r.start, end: r.end, performer: r.performer, style: r.style || '' })),
  known: '（還沒有任何資料）', asked_label: '（沒有）', booked_label: '（沒有）',
};

async function runDecide(raw, question) {
  const items = [{ json: { text: raw } }];
  const $input = { all: () => items, first: () => items[0] };
  const $ = name => {
    if (name !== 'Prepare') throw new Error('decide.js 讀了沒準備的節點：' + name);
    const ctx = { ...ctxBase, text: question };
    return { first: () => ({ json: ctx }), all: () => [{ json: ctx }] };
  };
  return (await new AsyncFunction('$input', '$', DECIDE).call({ helpers: {} }, $input, $))[0].json;
}

const BOOKING_ACTIONS = new Set(['save_draft', 'ask_room', 'create_booking', 'duplicate']);
function pathOf(o) {
  if (o.answer_mode === 'ai') return '第 9 步';
  if (o.answer_mode === 'template') return '模板';
  if (BOOKING_ACTIONS.has(o.action) && o.ai && o.ai.has_question === true) return '模板';   // 訂位回覆後面接模板
  return '沒接住';
}

function findPython() {
  for (const cmd of ['py', 'python3', 'python']) {
    const r = spawnSync(cmd, ['--version'], { encoding: 'utf8' });
    if (r.status === 0) return cmd;
  }
  return null;
}

(async () => {
  const mine = {};   // "results_rm_r1.json Q01" → 路
  const replies = {};
  const total = { '第 9 步': 0, '模板': 0, '沒接住': 0 };
  console.log('decide_replay.js：decide.js 重播 Read Message 的輸出（新客人，店家資料 test-data/store-data.json，今天固定 ' + today + '）');
  for (const f of FILES) {
    const rows = JSON.parse(fs.readFileSync(path.join(FOR_RAG, f), 'utf8'));
    const count = { '第 9 步': 0, '模板': 0, '沒接住': 0 };
    for (const x of rows) {
      const o = await runDecide(x.raw, x.question);
      const p = pathOf(o);
      mine[f + ' ' + x.id] = p;
      count[p] += 1;
      total[p] += 1;
      if (p === '模板') {
        if (!replies[x.id]) replies[x.id] = [];
        replies[x.id].push([f.slice(11, 13), String(o.reply).replace(/\n/g, '⏎')]);
      }
    }
    console.log(f + '｜' + rows.length + ' 筆｜第 9 步 ' + count['第 9 步'] + '｜模板 ' + count['模板'] + '｜沒接住 ' + count['沒接住']);
  }
  const n = Object.keys(mine).length;
  console.log('合計 ' + n + ' 筆｜第 9 步 ' + total['第 9 步'] + '｜模板 ' + total['模板'] + '｜沒接住 ' + total['沒接住']);

  const py = findPython();
  if (!py) {
    console.log('找不到 py、python3、python，沒辦法跟 route.py 對照');
    process.exit(2);
  }
  const r = spawnSync(py, ['route.py', ...FILES], { cwd: FOR_RAG, encoding: 'utf8' });
  if (r.status !== 0) {
    console.log('route.py 執行失敗：' + r.stderr);
    process.exit(2);
  }
  const theirs = {};
  for (const line of r.stdout.split(/\r?\n/)) {
    const m = line.match(/^(results_rm_r\d\.json) (Q\d+) (第 9 步|模板|沒接住) /);
    if (m) theirs[m[1] + ' ' + m[2]] = m[3];
  }
  const diff = Object.keys(mine).filter(k => mine[k] !== theirs[k]);
  console.log('跟 route.py 逐筆對照：route.py 印出 ' + Object.keys(theirs).length + ' 筆，一致 ' + (n - diff.length) + ' 筆，不一致 ' + diff.length + ' 筆' + (diff.length ? '：' + diff.join('、') : ''));

  console.log('--- 走模板的訊息，客人收到的回覆（⏎ 是換行）');
  for (const qid of Object.keys(replies).sort()) {
    const list = replies[qid];
    const same = list.every(([, t]) => t === list[0][1]);
    if (same) {
      console.log(qid + '｜' + list.map(([round]) => round).join('、') + '｜' + list[0][1]);
    } else {
      for (const [round, t] of list) console.log(qid + '｜' + round + '｜' + t);
    }
  }
  process.exit(diff.length ? 1 : 0);
})();
