// 產生 docs/stage3_v1_baseline.json：v1 那 76 題 × 3 輪，整條流程離線重播的逐題結果（同輪配同輪，白名單 C）。不呼叫 API
// 給第 3 階段對照組逐題比用。lb 要用 v4（2be2387），結果檔用 v1 存下來的 results_rm_r1～r3、results_a76_r1～r3。
// 用法（在 for rag 資料夾）：node stage3_v1_baseline.js <lb v4 資料夾> <輸出檔>
// 合計要跟 docs/pipeline_replay_baseline.txt 的白名單 C 一樣，不一樣就不寫檔
const fs = require('fs');
const path = require('path');
const [LB, OUT] = process.argv.slice(2);
if (!LB || !OUT) { console.log('用法：node stage3_v1_baseline.js <lb v4 資料夾> <輸出檔>'); process.exit(2); }
if (fs.existsSync(OUT)) { console.log(OUT + ' 已經存在，不覆蓋，停止'); process.exit(2); }
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const read = f => JSON.parse(fs.readFileSync(f, 'utf8'));
const code = f => fs.readFileSync(path.join(LB, 'nodes', f), 'utf8');
const S = read(path.join(LB, 'test-data', 'store-data.json'));
const run = async (src, text, node, json) => (await new AsyncFunction('$input', '$', src).call({ helpers: {} },
  { first: () => ({ json: { text } }), all: () => [{ json: { text } }] },
  n => { if (n !== node) throw new Error('沒準備的節點：' + n); return { first: () => ({ json }), all: () => [{ json }] }; }))[0].json;
const base = { source: 'test', kind: 'text', user_id: 'U_replay', now_iso: '2026-12-09T12:00:00+08:00', is_test: true, draft: null, bookings: [],
  store_info: Object.fromEntries(S.store_info.map(r => [r.key, r.value])),
  menu: S.menu.map(r => ({ name: r.name, category: r.category, price: r.price, description: r.description || '', tags: r.tags || '' })),
  performances: S.performances.filter(r => r.date >= '2026-12-09').map(r => ({ date: r.date, start: r.start, end: r.end, performer: r.performer, style: r.style || '' })) };
const KB = fs.readFileSync('chunks.jsonl', 'utf8').split(/\r?\n/).filter(Boolean).map(l => JSON.parse(l)).map(c => '[' + c.id + ']\n' + c.text).join('\n\n');
const menu = read('menu.json');
const prices = new Set(menu.map(m => Number(m.price)));
for (const m of KB.matchAll(/NT\$\s?([\d,]+)|([\d,]+)\s?元/g)) prices.add(Number((m[1] ?? m[2]).replace(/,/g, '')));
const parse = s => { const m = String(s).match(/\{[\s\S]*\}/); try { return JSON.parse(m[0]); } catch { return null; } };
(async () => {
  const Q = read('questions.json').filter(q => q.keep), out = {};
  for (const r of [1, 2, 3]) {
    const rm = Object.fromEntries(read(`results_rm_r${r}.json`).map(x => [x.id, x])), a76 = Object.fromEntries(read(`results_a76_r${r}.json`).map(x => [x.id, x]));
    for (const q of Q) {
      const o = await run(code('decide.js'), rm[q.id].raw, 'Prepare', { ...base, text: q.question });
      let kind, answer = null;
      if (o.answer_mode === 'ai') {
        const a = parse(a76[q.id].raw);
        const c = await run(code('check-answer.js'), a76[q.id].raw, 'Decide', { text: q.question, qa_data: KB, qa_menu: menu.map(m => m.name), qa_prices: [...prices], qa_performers: a?.performers ?? [], reply_prefix: '', reply_suffix: '', push: null });
        kind = c.answer_ok ? 'AI 回答' : '轉給店家';
        if (c.answer_ok) answer = a.answer;
      } else if (o.answer_mode === 'template' || (['save_draft', 'ask_room', 'create_booking', 'duplicate'].includes(o.action) && o.ai?.has_question === true)) { kind = '模板回答'; answer = o.reply; }
      else kind = '沒接住';
      const t = String(answer ?? '').replace(/,/g, '');
      (out[q.id] ??= []).push({ round: r, kind, missing: answer === null || !q.expected_found ? [] : q.expected_contains.filter(w => !t.includes(w.replace(/,/g, ''))) });
    }
  }
  // 跟 pipeline_replay_baseline.txt 第 1 節的白名單 C 對
  const txt = fs.readFileSync('docs/pipeline_replay_baseline.txt', 'utf8').split('=== 白名單 C')[1].split('===')[0];
  let bad = 0;
  for (const r of [1, 2, 3]) {
    const want = txt.match(new RegExp(`r${r}→r${r}｜該拒 22：漏放 (\\d+)、轉給店家 (\\d+)、沒接住 (\\d+)｜該答 54：回答（沒判對錯）(\\d+)、誤拒 (\\d+)、沒接住 (\\d+)`)).slice(1, 7).map(Number);
    const n = (found, kinds) => Q.filter(q => q.expected_found === found && kinds.includes(out[q.id][r - 1].kind)).length, A = ['AI 回答', '模板回答'];
    const got = [n(false, A), n(false, ['轉給店家']), n(false, ['沒接住']), n(true, A), n(true, ['轉給店家']), n(true, ['沒接住'])];
    console.log('第 ' + r + ' 輪｜該拒：漏放、轉給店家、沒接住｜該答：回答、誤拒、沒接住｜這裡 ' + got.join('、') + '｜baseline.txt ' + want.join('、'));
    if (got.join() !== want.join()) bad += 1;
  }
  if (bad) { console.log('跟 baseline.txt 不一樣，不寫檔'); process.exit(1); }
  fs.writeFileSync(OUT, '{\n' + Object.entries(out).map(([k, v]) => JSON.stringify(k) + ': ' + JSON.stringify(v)).join(',\n') + '\n}\n');
  console.log('寫出 ' + OUT + '，' + Object.keys(out).length + ' 題');
})();
