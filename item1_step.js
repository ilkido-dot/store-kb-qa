// run_item1_paid.py 用的一步（v2 第 1 項付費測試）：不呼叫 API，只跑 lb 的 Code 節點原程式。不要單獨跑
// 從 stdin 讀 JSON：{step: 'decide', text, raw} → decide.js；{step: 'check', decide, raw} → check-answer.js。結果用 JSON 印出來
// 設定跟 n8n 的 39 個測試一樣：新客人，沒有草稿、沒有訂位，現在固定是 2026-11-03（二）15:00
const fs = require('fs');
const path = require('path');
const LB = process.argv[2];
const code = f => fs.readFileSync(path.join(LB, 'nodes', f), 'utf8').replace(/\r\n/g, '\n');
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const NOW = '2026-11-03T15:00:00+08:00';
(async () => {
  const q = JSON.parse(fs.readFileSync(0, 'utf8'));
  const S = JSON.parse(fs.readFileSync(path.join(LB, 'test-data', 'store-data.json'), 'utf8'));
  const last = new Date(Date.parse('2026-11-03T00:00:00Z') + 60 * 86400e3).toISOString().slice(0, 10);
  const prepare = { source: 'test', kind: 'text', user_id: 'U_paid', reply_token: null, now_iso: NOW, is_test: true, event_id: null, draft: null, bookings: [], text: q.text,
    store_info: Object.fromEntries(S.store_info.map(r => [r.key, r.value])),
    menu: S.menu.map(r => ({ name: r.name, category: r.category, price: r.price, description: r.description || '', tags: r.tags || '' })),
    performances: S.performances.filter(r => r.date >= '2026-11-03' && r.date <= last).map(r => ({ date: r.date, start: r.start, end: r.end, performer: r.performer, style: r.style || '' })) };
  const [file, nodes] = q.step === 'decide' ? ['decide.js', { Prepare: prepare }] : ['check-answer.js', { Decide: q.decide }];
  const item = { json: { text: q.raw } };
  const $ = n => { if (!(n in nodes)) throw new Error('沒準備的節點：' + n); return { first: () => ({ json: nodes[n] }), all: () => [{ json: nodes[n] }] }; };
  process.stdout.write(JSON.stringify((await new AsyncFunction('$input', '$', code(file)).call({ helpers: {} }, { first: () => item, all: () => [item] }, $))[0].json));
})();
