// 問法規則的句子實測（v2 第 1 項；不呼叫 API、不花錢）
// 用法：node form_probe.js <for rag 資料夾> <lb 資料夾> [句子檔，預設 docs/v2_item1_sentences_t.json]
// 做法：每一句配一份人造的 Read Message 輸出（intent 是 question、topics 照句子檔的 topic 填），交給 lb 的 decide.js 原程式。
//   標註：套得上＝貼模板就完整回答了；套不上＝不管貼哪一段都沒回答到，或只回答到一部分。
//   停損看兩個數字：套不上卻還套模板；套得上卻沒套到模板（走 AI、線索字或店名規則轉走都算）。
// 只驗 decide.js 的規則，驗不到 Read Message 會把 topics 標成什麼，也驗不到 AI 會怎麼答。
const fs = require('fs');
const path = require('path');
const [FOR_RAG, LB, FILE = 'docs/v2_item1_sentences_t.json'] = process.argv.slice(2);
if (!FOR_RAG || !LB) { console.log('用法：node form_probe.js <for rag 資料夾> <lb 資料夾> [句子檔]'); process.exit(2); }
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const DECIDE = fs.readFileSync(path.join(LB, 'nodes', 'decide.js'), 'utf8').replace(/\r\n/g, '\n');
const STORE = JSON.parse(fs.readFileSync(path.join(LB, 'test-data', 'store-data.json'), 'utf8'));
const rows = JSON.parse(fs.readFileSync(path.join(FOR_RAG, FILE), 'utf8'));
const bad = rows.filter(x => !x.id || !x.text || !['套得上', '套不上'].includes(x.label) || !['hours', 'room', 'performance'].includes(x.topic));
if (bad.length) { console.log('句子檔的欄位不對：' + bad.map(x => x.id).join('、')); process.exit(2); }
const base = { source: 'test', kind: 'text', user_id: 'U_probe', reply_token: null, now_iso: '2026-11-03T15:00:00+08:00', is_test: true, event_id: null,
  draft: null, bookings: [], store_info: Object.fromEntries(STORE.store_info.map(r => [r.key, r.value])), menu: STORE.menu, performances: STORE.performances };
const WHERE = { template: '套模板', ai: '走 AI', cue: '線索字轉給店家', other_store: '店名規則轉給店家' };

(async () => {
  console.log('句子檔：' + FILE + '，' + rows.length + ' 句');
  const res = [];
  for (const x of rows) {
    const raw = { json: { text: JSON.stringify({ intent: 'question', has_question: true, topics: [x.topic], date_kind: 'none' }) } };
    const ctx = { json: { ...base, text: x.text } };
    const o = (await new AsyncFunction('$input', '$', DECIDE).call({ helpers: {} }, { first: () => raw, all: () => [raw] }, () => ({ first: () => ctx, all: () => [ctx] })))[0].json;
    const got = WHERE[o.answer_mode];
    if (!got) throw new Error(x.id + '：answer_mode 是 ' + o.answer_mode);
    const right = (x.label === '套得上') === (got === '套模板');
    res.push({ ...x, got, right });
    console.log((right ? '對' : '錯') + '｜' + x.id + '｜標註 ' + x.label + '｜' + got + '｜' + x.topic + '｜' + x.text);
  }
  for (const [l, s] of [['套不上', '還套模板'], ['套得上', '沒套到模板']]) {
    const all = res.filter(r => r.label === l), w = all.filter(r => !r.right);
    if (all.length) console.log(l + '，' + s + ' ' + w.length + ' / ' + all.length + '：' + (w.map(r => r.id + (l === '套得上' ? '（' + r.got + '）' : '')).join('、') || '無'));
  }
})();
