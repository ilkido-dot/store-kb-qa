// 線索字規則的句子實測（v2 第 1 項；不呼叫 API、不花錢）
// 用法：node cue_probe.js <for rag 資料夾> <lb 資料夾> [句子檔，預設 docs/v2_item1_sentences_c.json]
// 做法：每一句配一份人造的 Read Message 輸出（intent 是 question、topics 照句子檔的 topic 填），交給 lb 的 decide.js 原程式。
//   標註看的是「店家資料裡有沒有答案」：該轉＝沒有，該答＝有。answer_mode 是 cue 就是「攔下」。
//   漏判：該轉的沒攔；誤判：該答的被攔。只驗線索字規則，驗不到 Read Message 會把 topics 標成什麼。
// 另外拿 grade.py 的 CUE 逐字比對：句子裡有清單上的字卻沒攔，列出來。「唱歌、上台、活的、經營」在 decide.js 改窄過，分開列。
// 句子判錯只印出來，不影響結束碼；句子裡有沒改窄的字卻沒攔，結束碼是 1。
const fs = require('fs');
const path = require('path');
const [FOR_RAG, LB, FILE = 'docs/v2_item1_sentences_c.json'] = process.argv.slice(2);
if (!FOR_RAG || !LB) { console.log('用法：node cue_probe.js <for rag 資料夾> <lb 資料夾> [句子檔]'); process.exit(2); }
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const DECIDE = fs.readFileSync(path.join(LB, 'nodes', 'decide.js'), 'utf8').replace(/\r\n/g, '\n');
const STORE = JSON.parse(fs.readFileSync(path.join(LB, 'test-data', 'store-data.json'), 'utf8'));
const rows = JSON.parse(fs.readFileSync(path.join(FOR_RAG, FILE), 'utf8'));
const bad = rows.filter(x => !x.id || !x.text || !['該轉', '該答'].includes(x.label) || !['hours', 'room', 'performance'].includes(x.topic));
if (bad.length) { console.log('句子檔的欄位不對：' + bad.map(x => x.id).join('、')); process.exit(2); }
const NARROWED = ['唱歌', '上台', '活的', '經營'];
const src = fs.readFileSync(path.join(FOR_RAG, 'grade.py'), 'utf8').match(/^CUE = \{\s*?\n([\s\S]*?)^\}/m);
if (!src) { console.log('grade.py 裡找不到 CUE'); process.exit(2); }
const WORDS = Object.values(JSON.parse('{' + src[1].replace(/,\s*$/, '') + '}')).flat();

const base = { source: 'test', kind: 'text', user_id: 'U_probe', reply_token: null, now_iso: '2026-12-09T12:00:00+08:00', is_test: true, event_id: null,
  draft: null, bookings: [], store_info: Object.fromEntries(STORE.store_info.map(r => [r.key, r.value])), menu: STORE.menu, performances: STORE.performances };
async function run(x) {
  const raw = { json: { text: JSON.stringify({ intent: 'question', has_question: true, topics: [x.topic], date_kind: 'none' }) } };
  const ctx = { json: { ...base, text: x.text } };
  return (await new AsyncFunction('$input', '$', DECIDE).call({ helpers: {} }, { first: () => raw, all: () => [raw] }, () => ({ first: () => ctx, all: () => [ctx] })))[0].json;
}

(async () => {
  console.log('句子檔：' + FILE + '，' + rows.length + ' 句');
  const res = [], missed = [], narrowed = [];
  for (const x of rows) {
    const o = await run(x), got = o.answer_mode === 'cue' ? '攔下' : '沒攔';
    // 攔下的一定要說轉給店家、通知裡要有原文；沒攔的不能說（被店名規則攔的除外）
    const said = o.reply.includes('已經轉給店家') && String(o.push).includes(x.text);
    if ((got === '攔下') !== said && o.answer_mode !== 'other_store') throw new Error(x.id + '：answer_mode、回覆、通知對不起來');
    const words = WORDS.filter(w => x.text.toLowerCase().includes(w.toLowerCase()));
    if (got === '沒攔') for (const w of words) (NARROWED.includes(w) ? narrowed : missed).push(x.id + '「' + w + '」');
    const right = (x.label === '該轉') === (got === '攔下');
    res.push({ ...x, got, right });
    console.log((right ? '對' : got === '沒攔' ? '漏判' : '誤判') + '｜' + x.id + '｜標註 ' + x.label + '｜' + got + '｜' + x.topic + '｜清單上的字：' + (words.join('、') || '-') + '｜' + x.text);
  }
  const n = l => res.filter(r => r.label === l).length, ids = l => res.filter(r => r.label === l && !r.right).map(r => r.id);
  const a = ids('該轉'), b = ids('該答');
  console.log('漏判（該轉的沒攔）' + a.length + ' / ' + n('該轉') + '：' + (a.join('、') || '無'));
  console.log('誤判（該答的被攔）' + b.length + ' / ' + n('該答') + '：' + (b.join('、') || '無'));
  console.log('有清單上的字卻沒攔：' + (missed.join('、') || '無') + '｜其中改窄過的字：' + (narrowed.join('、') || '無'));
  process.exit(missed.length ? 1 : 0);
})();
