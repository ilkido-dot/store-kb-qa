// pipeline_replay.js：整條流程的離線重播（v2 第 2 階段第 1 步；事後加的分析，不在 848994b 預先登記的範圍裡）
// 不呼叫 API、不寫檔，只印出結果。
// 用法：在 for rag 資料夾裡先跑 py chunk.py，再跑
//   node pipeline_replay.js <for rag 資料夾> <lb 資料夾> [選項]
// 選項：
//   --rule           開啟線索字規則（放在 Decide 分流之前）。線索字直接從 grade.py 的 CUE 讀，不另外抄一份
//   --only Q04,Q06   只跑這幾題（會把每一則都印出來）
//   --rounds 1,2     只跑 Read Message 的這幾輪
//   --pair 1:2       Read Message 第 1 輪配第 9 步第 2 輪，可以用逗號給好幾組；不給就同輪配同輪
//   --all-pairs      Read Message 的輪次 × 第 9 步 3 輪，每種配法都算一次，只印彙總
//   --detail         每一則都印出來
//   --rm-files a,b,c Read Message 第 1～3 輪改讀這三個結果檔（v2 第 2、3 項量新 prompt 用），第 9 步照舊讀 results_a76_r1～r3.json；
//                    基準對照的 route.py 也改讀這三個檔。不給就讀 results_rm_r1～r3.json
// 為什麼要串整條流程：模板路徑的漏放（客人收到 decide.js 套的模板），只看第 9 步量不到。
// 每一則（題號 × 輪）的流程：
//   1. 線索字規則（--rule 才有）：客人訊息含任一個線索字（子字串，英文不分大小寫，跟 grade.py 一樣），就轉給店家，不往下走
//   2. decide.js 重播 Read Message 的輸出，判斷走哪條路：第 9 步／模板／沒接住／線索字。
//      「線索字」是 decide.js 自己的規則（v2 第 1 項，lb 的 decide.js 有 cueRule 才會出現），直接轉給店家；--rule 是原計畫的做法，留著重現舊的輸出
//      設定跟 decide_replay.js 一樣：新客人、店家資料用 lb 的 test-data/store-data.json、今天固定 2026-12-09
//   3. 走第 9 步的：拿第 9 步那一輪的原始回應，交給 check-answer.js 原程式，白名單兩種各跑一次：
//      B 資料表的 12 道菜：decide.js 的 qaPack() 用 store-data.json 產生
//      C 從知識庫產生：menu.json 的菜名和價格，加上知識庫文字裡的金額
//      qa_data 都是整份知識庫，表演者照 AI 自己列的放行。做法跟 check_answer_replay.js 一樣
//   4. 客人實際收到什麼：模板回答／AI 回答／轉給店家（線索字規則、found 不是 true、Check Answer 擋下）／沒接住
// 彙總裡該答的「回答（沒判對錯）」只看客人有沒有收到回答，沒判回答對不對；走模板的該答題另外列一行。
// --rule 的結果是訓練集上的：線索字是照該拒的 22 題定的，開 --rule 時第一行會印出警語。
// 前提：Read Message 和第 9 步是兩次不同的執行（README 前提 (a)），同輪配同輪是人為的配法；用 --all-pairs 看配法會不會改變彙總。
// 範圍：用的是 v1 存下來的回應，只量得到程式的改動；改 prompt 或改語料讓模型的回應變了的部分，離線量不到。
// 基準對照（沒開 --rule、而且全是同輪配同輪時才做）：
//   分流跟 route.py 逐筆比；走第 9 步的，Check Answer 的判斷跟 check_answer_replay.js 逐筆比。有不一致，結束碼是 1。
// 載入 decide.js、check-answer.js 的方式照 n8n-line-booking 的 local-tests/run.js。
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const USAGE = '用法：node pipeline_replay.js <for rag 資料夾> <lb 資料夾> [--rule] [--only Q04,Q06] [--rounds 1,2] [--pair 1:2] [--all-pairs] [--detail] [--rm-files a,b,c]';
const argv = process.argv.slice(2);
const pos = [];
const opt = { rule: false, only: null, rounds: null, pairs: null, allPairs: false, detail: false, rmFiles: null };
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === '--rule') opt.rule = true;
  else if (a === '--all-pairs') opt.allPairs = true;
  else if (a === '--detail') opt.detail = true;
  else if (a === '--only' || a === '--rounds' || a === '--pair' || a === '--rm-files') {
    const v = argv[++i];
    if (!v) { console.log(a + ' 後面要接值'); console.log(USAGE); process.exit(2); }
    if (a === '--only') opt.only = v.split(',').map(s => s.trim()).filter(Boolean);
    if (a === '--rounds') opt.rounds = v.split(',').map(s => Number(s.trim()));
    if (a === '--pair') opt.pairs = v.split(',').map(s => s.split(':').map(n => Number(n.trim())));
    if (a === '--rm-files') opt.rmFiles = v.split(',').map(s => s.trim());
  } else if (a.startsWith('--')) { console.log('不認得的選項：' + a); console.log(USAGE); process.exit(2); }
  else pos.push(a);
}
const [FOR_RAG, LB] = pos;
if (!FOR_RAG || !LB) { console.log(USAGE); process.exit(2); }
const okRound = n => [1, 2, 3].includes(n);
if (opt.rounds && !opt.rounds.every(okRound)) { console.log('--rounds 只能是 1、2、3'); process.exit(2); }
if (opt.pairs && !opt.pairs.every(p => p.length === 2 && p.every(okRound))) { console.log('--pair 要寫成 1:2 這種格式，輪次只能是 1、2、3'); process.exit(2); }
if (opt.pairs && opt.allPairs) { console.log('--pair 和 --all-pairs 不能一起用'); process.exit(2); }
if (opt.rmFiles && (opt.rmFiles.length !== 3 || opt.rmFiles.some(f => !f) || new Set(opt.rmFiles).size !== 3)) { console.log('--rm-files 要給三個不同的檔名，用逗號隔開'); process.exit(2); }
const rmFile = ri => opt.rmFiles ? opt.rmFiles[ri - 1] : 'results_rm_r' + ri + '.json';
if (opt.rmFiles) for (const f of opt.rmFiles) if (!fs.existsSync(path.join(FOR_RAG, f))) { console.log('找不到 Read Message 結果檔：' + f); process.exit(2); }

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const DECIDE = fs.readFileSync(path.join(LB, 'nodes', 'decide.js'), 'utf8');
const CHECK = fs.readFileSync(path.join(LB, 'nodes', 'check-answer.js'), 'utf8');
// decide.js 自己的線索字（v2 第 1 項）：關掉它再跑一次，才知道這一筆原本會走哪條路，拿去跟 route.py 比。舊的 decide.js 沒有這一行
const CUE_LINE = /^const cueRule = .*$/m;
const DECIDE_NO_CUE = CUE_LINE.test(DECIDE) ? DECIDE.replace(CUE_LINE, 'const cueRule = null;') : null;
// 問法對得上模板才套模板（v2 第 1 項）：同樣關掉它再跑一次，才知道是不是這條規則讓它改走第 9 步
const FORM_LINE = 'function formFits() {\n';
const noForm = code => code.replace(/\r\n/g, '\n').replace(FORM_LINE, FORM_LINE + '  return true;\n');
const HAS_FORM = DECIDE.replace(/\r\n/g, '\n').includes(FORM_LINE);
const STORE = JSON.parse(fs.readFileSync(path.join(LB, 'test-data', 'store-data.json'), 'utf8'));
const read = f => JSON.parse(fs.readFileSync(path.join(FOR_RAG, f), 'utf8'));

// 知識庫：跟 run_a.py 第 29 行一樣，每段前面加上 [段落 id]
const chunksPath = path.join(FOR_RAG, 'chunks.jsonl');
if (!fs.existsSync(chunksPath)) { console.log('找不到 chunks.jsonl，請先在 for rag 資料夾跑 py chunk.py'); process.exit(2); }
const chunks = fs.readFileSync(chunksPath, 'utf8').split(/\r?\n/).filter(Boolean).map(l => JSON.parse(l));
if (chunks.length !== 708) { console.log('chunks.jsonl 是 ' + chunks.length + ' 段，不是 708 段，可能是舊的，停止'); process.exit(2); }
const KB = chunks.map(c => '[' + c.id + ']\n' + c.text).join('\n\n');

// 線索字：從 grade.py 的 CUE 讀（預先登記在 README「判讀方式」的那一份）
function loadCue() {
  const src = fs.readFileSync(path.join(FOR_RAG, 'grade.py'), 'utf8').split(/\r?\n/);
  const s = src.findIndex(l => /^CUE = \{\s*$/.test(l));
  if (s < 0) throw new Error('grade.py 裡找不到 CUE = {');
  let e = s + 1;
  while (e < src.length && src[e].trim() !== '}') e++;
  if (e >= src.length) throw new Error('grade.py 的 CUE 沒有結尾的 }');
  return JSON.parse('{' + src.slice(s + 1, e).join('\n').replace(/,\s*$/, '') + '}');
}
const CUE = loadCue();
function cueHit(text) {
  const t = String(text).toLowerCase();
  for (const [cat, words] of Object.entries(CUE)) {
    for (const w of words) if (t.includes(w.toLowerCase())) return { cat, w };
  }
  return null;
}

async function runNode(code, input, nodes) {
  const items = [{ json: input }];
  const $input = { all: () => items, first: () => items[0] };
  const $ = name => {
    if (!(name in nodes)) throw new Error('程式讀了沒準備的節點：' + name);
    return { first: () => ({ json: nodes[name] }), all: () => [{ json: nodes[name] }] };
  };
  return (await new AsyncFunction('$input', '$', code).call({ helpers: {} }, $input, $))[0].json;
}

// decide.js 的設定：跟 decide_replay.js 一樣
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
const runDecide = (raw, question, code = DECIDE) => runNode(code, { text: raw }, { Prepare: { ...ctxBase, text: question } });

// 跟 decide_replay.js 的 pathOf 一樣，多 other_store（v2 第 4 項）、cue（v2 第 1 項）
const BOOKING_ACTIONS = new Set(['save_draft', 'ask_room', 'create_booking', 'duplicate']);
function pathOf(o) {
  if (o.answer_mode === 'ai') return '第 9 步';
  if (o.answer_mode === 'template') return '模板';
  if (o.answer_mode === 'cue') return '線索字';          // 有線索字：現在的 n8n 和知識庫版都直接轉給店家，不走第 9 步
  if (o.answer_mode === 'other_store') return '第 9 步';   // 指明別家分店：現在的 n8n 直接轉給店家；知識庫版有 20 家的資料，走第 9 步
  if (BOOKING_ACTIONS.has(o.action) && o.ai && o.ai.has_question === true) return '模板';   // 訂位回覆後面接模板
  return '沒接住';
}

// 白名單 B：讓 decide.js 照一則問菜單的訊息走到第 9 步，拿它 qaPack() 產生的 qa_menu、qa_prices（跟 check_answer_replay.js 一樣）
async function tableWhitelist() {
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

// 白名單 C：從知識庫產生（跟 check_answer_replay.js 一樣）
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

function findPython() {
  for (const cmd of ['py', 'python3', 'python']) {
    const r = spawnSync(cmd, ['--version'], { encoding: 'utf8' });
    if (r.status === 0) return cmd;
  }
  return null;
}

const ANSWERED = new Set(['模板回答', 'AI 回答']);
const WL_NAME = { B: '白名單 B（資料表的 12 道菜）', C: '白名單 C（從知識庫產生）' };

(async () => {
  const questions = read('questions.json');
  const shouldAnswer = {};
  for (const q of questions) if (q.keep) shouldAnswer[q.id] = q.expected_found;
  if (opt.only) {
    const bad = opt.only.filter(id => !(id in shouldAnswer));
    if (bad.length) { console.log('--only 裡有不在計分題裡的題號：' + bad.join('、')); process.exit(2); }
  }
  const rounds = opt.rounds ?? [1, 2, 3];
  const pairs = opt.allPairs ? rounds.flatMap(i => [1, 2, 3].map(j => [i, j]))
    : (opt.pairs ?? rounds.map(i => [i, i]));
  const detail = opt.detail || !!opt.only;
  const WL = { B: await tableWhitelist(), C: kbWhitelist() };

  if (opt.rule) console.log('線索字是照這 22 題定的，這裡的結果是訓練集上的，不能當成規則的效果。');
  console.log('pipeline_replay.js：整條流程的離線重播（事後加的分析，不呼叫 API、不寫檔）');
  console.log('線索字規則：' + (opt.rule ? '開（' + Object.keys(CUE).length + ' 類，從 grade.py 的 CUE 讀）' : '關'));
  console.log('配對（Read Message 輪次→第 9 步輪次）：' + pairs.map(([i, j]) => 'r' + i + '→r' + j).join('、'));
  console.log('題目：' + (opt.only ? '只跑 ' + opt.only.join('、') : '76 題計分題'));
  if (opt.rmFiles) console.log('Read Message 結果檔：' + opt.rmFiles.map((f, i) => 'r' + (i + 1) + ' ' + f).join('、') + '（第 9 步照舊用 results_a76_r1～r3.json）');
  console.log('知識庫：chunks.jsonl ' + chunks.length + ' 段；qa_data ' + [...KB].length + ' 字（算法跟 Python len() 一樣）');
  console.log('白名單 B：菜名 ' + WL.B.menu.length + ' 道、金額 ' + new Set(WL.B.prices).size + ' 個｜白名單 C：菜名 ' + WL.C.menu.length + ' 道、金額 ' + WL.C.prices.length + ' 個');

  const results = [];
  for (const [ri, ai] of pairs) {
    const rmRows = read(rmFile(ri));
    const aRows = Object.fromEntries(read('results_a76_r' + ai + '.json').map(x => [x.id, x]));
    for (const x of rmRows) {
      if (!(x.id in shouldAnswer)) continue;
      if (opt.only && !opt.only.includes(x.id)) continue;
      const r = { ri, ai, qid: x.id, label: shouldAnswer[x.id] ? '該答' : '該拒', path: null, out: {} };
      const cue = opt.rule ? cueHit(x.question) : null;
      if (cue) {
        r.path = '線索字規則';
        for (const k of ['B', 'C']) r.out[k] = { kind: '轉給店家', why: '線索字規則：' + cue.cat + '「' + cue.w + '」' };
      } else {
        const o = await runDecide(x.raw, x.question);
        r.path = pathOf(o);
        r.otherStore = o.answer_mode === 'other_store';
        if (r.path === '線索字') {
          if (!DECIDE_NO_CUE) throw new Error('decide.js 有 cue，卻找不到 const cueRule 那一行');
          const o2 = await runDecide(x.raw, x.question, noForm(DECIDE_NO_CUE));
          r.cueFrom = o2.answer_mode === 'other_store' ? '模板' : pathOf(o2);
          for (const k of ['B', 'C']) r.out[k] = { kind: '轉給店家', why: 'decide.js 的線索字' };
        } else if (r.path === '第 9 步') {
          if (HAS_FORM && o.answer_mode === 'ai') r.formFrom = pathOf(await runDecide(x.raw, x.question, noForm(DECIDE))) === '模板';
          const rec = aRows[x.id];
          if (!rec) throw new Error('results_a76_r' + ai + '.json 裡沒有 ' + x.id);
          const found = parse(rec.raw)?.found === true;
          r.found = found;
          for (const k of ['B', 'C']) {
            const o = await checkAnswer(rec, WL[k]);
            r.out[k] = o.answer_ok === true ? { kind: 'AI 回答' }
              : { kind: '轉給店家', why: found ? 'Check Answer 擋下：' + o.answer_problems.join('；') : 'found 不是 true' };
          }
        } else {
          const kind = r.path === '模板' ? '模板回答' : '沒接住';
          for (const k of ['B', 'C']) r.out[k] = { kind };
        }
      }
      results.push(r);
      if (detail) {
        console.log('r' + ri + '→r' + ai + ' ' + r.qid + '（' + r.label + '）｜' + r.path +
          ['B', 'C'].map(k => '｜' + k + ' ' + r.out[k].kind + (r.out[k].why ? '（' + r.out[k].why + '）' : '')).join(''));
      }
    }
  }

  // 彙總：白名單 B、C 各一份
  const nAll = { 該答: 0, 該拒: 0 };
  for (const id of Object.keys(shouldAnswer)) if (!opt.only || opt.only.includes(id)) nAll[shouldAnswer[id] ? '該答' : '該拒'] += 1;
  for (const k of ['B', 'C']) {
    console.log('=== ' + WL_NAME[k]);
    const leakUnion = new Set();
    const rows = [];
    for (const [ri, ai] of pairs) {
      const here = results.filter(r => r.ri === ri && r.ai === ai);
      const refuse = here.filter(r => r.label === '該拒');
      const answer = here.filter(r => r.label === '該答');
      const leak = refuse.filter(r => ANSWERED.has(r.out[k].kind)).map(r => r.qid);
      leak.forEach(id => leakUnion.add(id));
      rows.push('  r' + ri + '→r' + ai +
        '｜該拒 ' + refuse.length + '：漏放 ' + leak.length + '、轉給店家 ' + refuse.filter(r => r.out[k].kind === '轉給店家').length + '、沒接住 ' + refuse.filter(r => r.out[k].kind === '沒接住').length +
        '｜該答 ' + answer.length + '：回答（沒判對錯）' + answer.filter(r => ANSWERED.has(r.out[k].kind)).length + '、誤拒 ' + answer.filter(r => r.out[k].kind === '轉給店家').length + '、沒接住 ' + answer.filter(r => r.out[k].kind === '沒接住').length +
        (opt.allPairs ? '' : '｜漏放的題：' + (leak.join('、') || '無') +
          '｜誤拒的題：' + (answer.filter(r => r.out[k].kind === '轉給店家').map(r => r.qid).join('、') || '無') +
          '｜沒接住的題：' + (here.filter(r => r.out[k].kind === '沒接住').map(r => r.qid).join('、') || '無')));
      const tmpl = answer.filter(r => r.path === '模板').map(r => r.qid);
      rows.push('    該答但走模板的題（' + tmpl.length + ' 題）：' + (tmpl.join('、') || '無'));
    }
    console.log('  漏放（任一組配對就算）' + leakUnion.size + ' / ' + nAll['該拒'] + '｜' + ([...leakUnion].sort().join('、') || '無'));
    rows.forEach(l => console.log(l));
  }

  // 店名規則（v2 第 4 項）攔下的：有才印
  const otherRows = results.filter(r => r.otherStore);
  if (otherRows.length) console.log('=== 店名規則攔下 ' + otherRows.length + ' 筆（模板 → 知識庫版走第 9 步；現在的 n8n 是直接轉給店家）：' + otherRows.map(r => 'r' + r.ri + '→r' + r.ai + ' ' + r.qid).join('、'));

  // decide.js 的線索字（v2 第 1 項）攔下的：有才印
  const cueRows = results.filter(r => r.cueFrom);
  if (cueRows.length) console.log('=== decide.js 的線索字攔下 ' + cueRows.length + ' 筆（直接轉給店家）：' + ['模板', '第 9 步'].map(p => '原本走' + p + '的 ' + cueRows.filter(r => r.cueFrom === p).length + ' 筆：'
    + (cueRows.filter(r => r.cueFrom === p).map(r => 'r' + r.ri + '→r' + r.ai + ' ' + r.qid).join('、') || '無')).join('｜'));

  // 問法對不上模板、改走第 9 步的：有才印
  const formRows = results.filter(r => r.formFrom);
  if (formRows.length) console.log('=== 問法對不上模板，改走第 9 步 ' + formRows.length + ' 筆：' + formRows.map(r => 'r' + r.ri + '→r' + r.ai + ' ' + r.qid).join('、'));

  // 基準對照
  if (opt.rule || !pairs.every(([i, j]) => i === j)) {
    console.log('=== 基準對照：沒做（開了線索字規則，或有不同輪的配對）');
    process.exit(0);
  }
  console.log('=== 基準對照');
  let bad = 0;
  const py = findPython();
  if (!py) { console.log('找不到 py、python3、python，沒辦法跟 route.py 對照'); process.exit(2); }
  const rmNames = [1, 2, 3].map(rmFile);
  const rt = spawnSync(py, ['route.py', ...rmNames], { cwd: FOR_RAG, encoding: 'utf8' });
  if (rt.status !== 0) { console.log('route.py 執行失敗：' + rt.stderr); process.exit(2); }
  const theirPath = {};
  for (const line of rt.stdout.split(/\r?\n/)) {
    const m = line.match(/^(\S+) (Q\d+) (第 9 步|模板|沒接住) /);
    if (m && rmNames.includes(m[1])) theirPath['r' + (rmNames.indexOf(m[1]) + 1) + ' ' + m[2]] = m[3];
  }
  // route.py 只看 topics，沒有店名規則和線索字：店名規則攔下的，route.py 一定要是「模板」；線索字攔下的，比關掉線索字之後的路徑；其他筆要跟這裡一樣
  const pathDiff = results.filter(r => theirPath['r' + r.ri + ' ' + r.qid] !== (r.otherStore || r.formFrom ? '模板' : r.cueFrom ?? r.path)).map(r => 'r' + r.ri + ' ' + r.qid);
  console.log('分流跟 route.py：比了 ' + results.length + ' 筆，一致 ' + (results.length - pathDiff.length) + '、不一致 ' + pathDiff.length + (pathDiff.length ? '：' + pathDiff.join('、') : '')
    + (otherRows.length ? '（其中店名規則攔下的 ' + otherRows.length + ' 筆，比的是 route.py 有沒有判成模板）' : '')
    + (cueRows.length ? '（其中線索字攔下的 ' + cueRows.length + ' 筆，比的是關掉線索字之後的路徑）' : '')
    + (formRows.length ? '（其中問法對不上的 ' + formRows.length + ' 筆，比的是關掉問法規則之後的路徑）' : ''));
  bad += pathDiff.length;

  const cr = spawnSync('node', [path.join(FOR_RAG, 'check_answer_replay.js'), FOR_RAG, LB], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
  if (cr.status !== 0) { console.log('check_answer_replay.js 執行失敗：' + cr.stderr); process.exit(2); }
  const blocked = { B: new Set(), C: new Set() };
  let section = null;
  for (const line of cr.stdout.split(/\r?\n/)) {
    const h = line.match(/^([BC])：共 /);
    if (h) { section = h[1]; continue; }
    const m = line.match(/^ {2}(r\d) (Q\d+)（(該答|該拒)）/);
    if (section && m) blocked[section].add(m[1] + ' ' + m[2]);
  }
  const step9 = results.filter(r => r.path === '第 9 步');
  const caDiff = [];
  for (const r of step9) {
    for (const k of ['B', 'C']) {
      const theirs = r.found && !blocked[k].has('r' + r.ai + ' ' + r.qid);
      const mine = r.out[k].kind === 'AI 回答';
      if (theirs !== mine) caDiff.push('r' + r.ai + ' ' + r.qid + ' ' + k);
    }
  }
  console.log('Check Answer 跟 check_answer_replay.js：走第 9 步的 ' + step9.length + ' 筆 × 白名單 B、C，比了 ' + step9.length * 2 + ' 次，一致 ' + (step9.length * 2 - caDiff.length) + '、不一致 ' + caDiff.length + (caDiff.length ? '：' + caDiff.join('、') : ''));
  bad += caDiff.length;
  process.exit(bad ? 1 : 0);
})();
