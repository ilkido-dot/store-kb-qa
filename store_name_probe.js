// 店名規則的句子實測（v2 第 4 項；不呼叫 API、不花錢）
// 用法：node store_name_probe.js <for rag 資料夾> <lb 資料夾> [句子檔，預設 docs/v2_item4_sentences_a.json]
// 做法：每一句配一份人造的 Read Message 輸出（intent、has_question、topics 照句子檔的標註填），交給 lb 的 decide.js 原程式。
//   answer_mode 是 other_store 就是「判成別家」，其他是「判成本店」，跟標註比。只驗店名規則，驗不到 Read Message 會把 topics 標成什麼。
// 另外比對 decide.js 的店名清單跟 branches.json。清單不一致，結束碼是 1；句子判錯只印出來，不影響結束碼。
const fs = require('fs');
const path = require('path');
const [FOR_RAG, LB, FILE = 'docs/v2_item4_sentences_a.json'] = process.argv.slice(2);
if (!FOR_RAG || !LB) { console.log('用法：node store_name_probe.js <for rag 資料夾> <lb 資料夾> [句子檔]'); process.exit(2); }
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
// decide.js 有線索字規則（v2 第 1 項）的話先關掉：它排在店名規則前面，這裡只驗店名規則
const DECIDE = fs.readFileSync(path.join(LB, 'nodes', 'decide.js'), 'utf8').replace(/\r\n/g, '\n').replace(/^const cueRule = .*$/m, 'const cueRule = null;');
const STORE = JSON.parse(fs.readFileSync(path.join(LB, 'test-data', 'store-data.json'), 'utf8'));
const rows = JSON.parse(fs.readFileSync(path.join(FOR_RAG, FILE), 'utf8'));
const bad = rows.filter(x => !x.id || !x.text || !['別家', '本店'].includes(x.label) || !['hours', 'room', 'performance'].includes(x.topic));
if (bad.length) { console.log('句子檔的欄位不對：' + bad.map(x => x.id).join('、')); process.exit(2); }

const base = { source: 'test', kind: 'text', user_id: 'U_probe', reply_token: null, now_iso: '2026-12-09T12:00:00+08:00', is_test: true, event_id: null,
  draft: null, bookings: [], store_info: Object.fromEntries(STORE.store_info.map(r => [r.key, r.value])), menu: STORE.menu, performances: STORE.performances };
// 訂位的句子補上訂位資料：要走到訂位流程才驗得到；資料固定，跟句子裡寫的不一定一樣
const BOOKING = { date_kind: 'absolute', month: 12, day: 20, hour: 7, minute: 0, period: 'evening', people: 6, name: '王小明', phone: '0912345678' };
async function run(x, code = DECIDE) {
  const ai = { intent: x.intent ?? 'question', has_question: true, topics: [x.topic], date_kind: 'none', ...(x.intent === 'booking' ? BOOKING : {}) };
  const $input = { first: () => ({ json: { text: JSON.stringify(ai) } }), all: () => [{ json: { text: JSON.stringify(ai) } }] };
  const ctx = { ...base, text: x.text };
  const $ = () => ({ first: () => ({ json: ctx }), all: () => [{ json: ctx }] });
  return (await new AsyncFunction('$input', '$', code).call({ helpers: {} }, $input, $))[0].json;
}
// 哪一條條件抓到的：在 decide.js 算完那一行後面記下來，不另外抄一份規則
const RULE_LINE = /^const otherStoreRule = .*$/m;
const withRule = DECIDE.replace(RULE_LINE, m => m + '\nctx.probe.rule = otherStoreRule;');
async function ruleOf(text) {
  if (withRule === DECIDE) return null;
  const probe = {};
  const $input = { first: () => ({ json: { text: '{}' } }), all: () => [{ json: { text: '{}' } }] };
  const ctx = { ...base, text, probe };
  await new AsyncFunction('$input', '$', withRule).call({ helpers: {} }, $input, () => ({ first: () => ({ json: ctx }), all: () => [{ json: ctx }] }));
  return probe.rule;
}

(async () => {
  const names = JSON.parse(fs.readFileSync(path.join(FOR_RAG, 'branches.json'), 'utf8')).map(b => b.name).filter(n => n !== '民權店').map(n => n.replace(/店$/, ''));
  const m = DECIDE.match(/^const OTHER_STORES = \[(.*)\];$/m);
  const list = m ? [...m[1].matchAll(/'([^']+)'/g)].map(x => x[1]) : [];
  const same = names.length === list.length && names.every(n => list.includes(n));
  console.log('店名清單：decide.js ' + list.length + ' 家、branches.json 扣掉民權店 ' + names.length + ' 家｜' + (same ? '一致' : '不一致'));
  console.log('句子檔：' + FILE + '，' + rows.length + ' 句');
  const res = [];
  for (const x of rows) {
    const o = await run(x), got = o.answer_mode === 'other_store' ? '別家' : '本店', rule = await ruleOf(x.text);
    // 別家的一定要說轉給店家、通知裡要有原文；本店的不能說
    const said = o.reply.includes('已經轉給店家') && String(o.push).includes(x.text);
    if ((got === '別家') !== said || (rule !== null && (got === '別家') !== rule > 0)) throw new Error(x.id + '：answer_mode、回覆、通知、條件對不起來');
    res.push({ ...x, got });
    console.log((got === x.label ? '對' : got === '本店' ? '漏判' : '誤判') + '｜' + x.id + '｜標註 ' + x.label + '｜判成 ' + got + '｜' + (rule ? '條件' + '一二三'[rule - 1] : '-')
      + '｜' + o.action + '｜' + (o.reply.includes('提醒您：這個帳號') ? '有提醒' : '-') + '｜' + x.text);
  }
  const n = l => res.filter(r => r.label === l).length;
  const miss = res.filter(r => r.label === '別家' && r.got === '本店'), wrong = res.filter(r => r.label === '本店' && r.got === '別家');
  console.log('漏判（別家判成本店）' + miss.length + ' / ' + n('別家') + '：' + (miss.map(r => r.id).join('、') || '無'));
  console.log('誤判（本店判成別家）' + wrong.length + ' / ' + n('本店') + '：' + (wrong.map(r => r.id).join('、') || '無'));
  process.exit(same ? 0 : 1);
})();
