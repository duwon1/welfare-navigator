/* 대화 화면. 조건(state)은 이 화면이 들고 있다가 요청마다 보내고, 서버가 돌려준 값으로 바꾼다.
   버튼·조건 수정·더 보기는 message 없이 보낸다. 더 보기는 AI를 쓰지 않는다. */
const $ = id => document.getElementById(id);
const CONFIG = JSON.parse($('config').textContent);      // 대상, 조건 이름 (서버가 넣어 준다)
const messagesEl = $('messages'), resultsEl = $('results'), input = $('input'), sendBtn = $('send'), statusEl = $('status');
const EMPTY = { target: 'me', region: null, age: null, status: {}, household: null, earnings: null, income: null, percent: null, topic: '', terms: [], names: [], need: '', skipped: [], asked: 0 };
const INCOME = ['50% 이하', '51~75%', '76~100%', '101~200%', '200% 초과'];
const ERROR_TEXT = '문제가 생겼어요. 잠시 후 다시 시도해 주세요.';
const TOO_MANY_TEXT = '요청이 너무 많아요. 잠시 후 다시 시도해 주세요.';

let state = { ...EMPTY }, asked = null, shown = [], busy = false, cancel = null;

/* ---------- 작은 도구 ---------- */
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}
function button(cls, text, onClick) {
  const b = el('button', cls, text);
  b.type = 'button';
  b.addEventListener('click', onClick);
  return b;
}
function icon(name, size = 20) {
  const NS = 'http://www.w3.org/2000/svg', svg = document.createElementNS(NS, 'svg'), use = document.createElementNS(NS, 'use');
  svg.setAttribute('width', size); svg.setAttribute('height', size); svg.setAttribute('aria-hidden', 'true');
  use.setAttribute('href', '#i-' + name);
  svg.append(use);
  return svg;
}
const merge = (base, change) => ({ ...base, ...change, status: { ...base.status, ...(change.status || {}) } });
function without(base, field) {
  const next = { ...base, status: { ...base.status }, asked: 0 };
  if (field in next.status) delete next.status[field]; else next[field] = null;
  /* understand.py 의 without 과 같은 규칙이다 */
  if (field === 'earnings' || field === 'income') next.earnings = next.income = next.percent = null;
  if (['household', 'single_household'].includes(field) && (base.percent === null || base.earnings !== null)) next.income = next.percent = null;      // 가족 수에 맞춘 구간. 말한 비율은 남긴다
  if (base.status[field] && base.topic === CONFIG.situations[field]) Object.assign(next, { topic: '', terms: [], names: [], need: '' });      // 상황에서 만든 주제
  return next;
}
const statuses = s => ({ ...s.status, ...(s.household ? { single_household: s.household === 1 } : {}) });      // 가족 수를 알면 혼자 사는지도 안다
/* 알던 조건을 바꾸거나 지웠는가? 그러면 앞에서 한 말(need)에 옛 조건이 들어 있을 수 있어 버린다. conditions.py 의 contradicts 와 같은 규칙이다 */
function contradicts(before, after) {
  const { region, age } = before, r = after.region, a = after.age;
  return before.target !== after.target
    || !!region && (!r || region[0] !== r[0] || !!region[1] && region[1] !== r[1])
    || !!age && (!a || a[0] < age[0] || a[1] > age[1])
    || ['household', 'earnings', 'income'].some(name => before[name] !== null && before[name] !== after[name])
    || Object.entries(statuses(before)).some(([name, yes]) => statuses(after)[name] !== yes);
}
const ageText = ([low, high]) => low === high ? `${low}세` : high >= 120 ? `${low}세 이상` : low === 0 ? `${high}세 이하` : `${low}~${high}세`;

/* ---------- 조건 줄 ---------- */
function conditionList() {
  const list = [];
  if (state.region) list.push(['region', state.region[1] || state.region[0], '지역']);
  if (state.age) list.push(['age', ageText(state.age), '나이']);
  for (const [name, yes] of Object.entries(state.status)) list.push([name, CONFIG.statuses[name] + (yes ? '' : ' 아님'), CONFIG.statuses[name]]);
  if (state.household) list.push(['household', `가족 ${state.household}명`, '가족 수']);
  if (state.earnings !== null) list.push(['earnings', !state.earnings ? '소득 없음' : `월 ${state.earnings.toLocaleString()}만원` + (state.percent === null ? '' : ` · 중위소득 약 ${state.percent}%`), '소득']);
  else if (state.income) list.push(['income', '중위소득 ' + (state.percent === null ? INCOME[state.income - 1] : `${state.percent}%`), '소득']);
  return list;
}
function drawBar() {
  $('target').value = state.target;
  $('conditions').replaceChildren(...conditionList().map(([field, text, label]) => {
    const b = button('pill', text, () => ask({ state: without(state, field) }, `${label} 조건 지우기`));
    b.setAttribute('aria-label', `${text} 지우기`);
    b.append(icon('x', 16));
    return b;
  }));
}
$('target').addEventListener('change', e => {
  const target = e.target.value;
  ask({ state: { ...EMPTY, target, region: state.region, topic: state.topic, terms: state.terms, names: state.names } }, `${CONFIG.targets[target]}의 혜택 찾기`);
});
/* 닫힌 선택 칸에서 화살표를 누르면 윈도는 바로 다음 것을 고른다. 고르기도 전에 찾지 않게 목록부터 연다 */
$('target').addEventListener('keydown', e => {
  if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && !e.altKey && e.target.showPicker) { e.preventDefault(); e.target.showPicker(); }
});
$('restart').addEventListener('click', () => {
  if (cancel) cancel.abort();                               // 답을 기다리던 중이면 그만둔다
  state = { ...EMPTY }; asked = null; shown = [];
  started = false; current = null;
  messagesEl.replaceChildren(); resultsEl.replaceChildren();
  drawBar(); hello(); place();
  if (matchMedia('(hover: hover)').matches) input.focus();      // 휴대폰에서는 자판이 처음 화면을 가리지 않게 둔다
});

/* ---------- 혜택 카드 ---------- */
function fact(list, label, value) {
  if (!value || (typeof value === 'string' && !value.trim())) return;
  const row = el('div'), dd = el('dd');
  dd.append(value);
  row.append(el('dt', '', label), dd);
  list.append(row);
}
function makeCard(src) {
  const card = el('article', 'card'), mark = el('span', `icon ${src.kind}`), title = el('div');
  mark.append(icon(src.kind, 27));
  title.append(el('h3', '', src.name));
  if (src.summary) title.append(el('p', 'sum', src.summary));
  card.append(mark, title);
  if (src.amount) {
    const amount = el('p', 'amount');
    amount.append(el('small', '', src.amount.label), src.amount.value);
    card.append(amount);
  }

  const facts = el('div', 'facts');
  const flag = (cls, mark, text) => { const f = el('span', cls); f.append(icon(mark, 18), text); facts.append(f); };
  if (src.closed) flag('fit check', 'question', '지금은 접수가 끝났을 수 있어요');
  if (src.matched.length) flag('fit', 'check', src.matched.join(', ') + ' 맞음');
  if (src.to_check.length) flag('fit check', 'question', src.to_check.join(', ') + ' 확인 필요');
  const list = el('dl');
  let contact = src.contact.name;
  if (src.contact.tel) {
    contact = el('a', 'tel', src.contact.tel);
    contact.href = 'tel:' + src.contact.tel.replaceAll('-', '');
    contact.setAttribute('aria-label', `${src.contact.name || src.name} 전화 ${src.contact.tel}`);
  }
  fact(list, '기관', src.org);
  fact(list, '신청', src.how);
  fact(list, '기한', src.deadline);
  fact(list, '문의', contact);
  if (list.children.length) facts.append(list);
  if (src.link) {
    const go = el('a', 'go', '자세히 보기');
    go.href = src.link; go.target = '_blank'; go.rel = 'noopener noreferrer';
    go.setAttribute('aria-label', `${src.name} 자세히 보기 (새 창)`);
    go.append(icon('right', 18));
    card.append(facts, go);
  } else card.append(facts);
  return card;
}

/* ---------- 찾은 혜택: 넓은 화면은 오른쪽에 지금 것만, 좁은 화면은 대화 안에 ---------- */
const wide = matchMedia('(min-width: 62.5em)');
let current = null;        // { node: 지금 결과, home: 이 결과가 나온 대화 }
let started = false;       // 말하거나 누른 적이 있는가
function place() {
  if (current && wide.matches) resultsEl.replaceChildren(current.node);
  else if (current && current.node.parentNode !== current.home) current.home.append(current.node);
  $('examples').hidden = started && !(wide.matches && !current);
  document.body.classList.toggle('started', started);
}
wide.addEventListener('change', place);
function showResult(node, home) {
  if (current) current.home.append(current.node);
  current = { node, home };
  place();
  resultsEl.scrollTop = 0;
}

/* AI가 고른 혜택: 내용까지 읽고 확인한 것(hits)과 확실하지 않은 것(maybe) */
const picksOf = data => [...data.hits, ...data.maybe];
function foundTitle(data) {
  const title = el('h2');
  if (data.loose) title.textContent = '찾는 내용과 다를 수 있어요';
  else if (!picksOf(data).length) title.textContent = '관련 있을 수 있는 혜택';
  else title.append(`${data.total}개 중에서 AI가 `, el('em', '', `${picksOf(data).length}개`), '를 골랐어요');
  return title;
}
function cardList(hits) {
  const cards = el('div', 'cards');
  cards.append(...hits.map(makeCard));
  return cards;
}
function makeResult(data) {
  const found = el('div', 'found');
  found.append(foundTitle(data));
  if (data.hits.length) found.append(...(data.loose ? [] : [el('h2', 'part', '가장 맞는 혜택')]), cardList(data.hits));
  if (data.maybe.length) found.append(el('h2', 'part', '함께 살펴볼 혜택'), el('p', 'hint', '꼭 맞는지는 확실하지 않아요. 자세한 내용을 확인해 보세요.'), cardList(data.maybe));
  if (data.total > picksOf(data).length + data.dropped.length) addRelated(found, data);
  return found;
}
/* AI가 고르지 않은 혜택. 고른 것이 있으면 버튼을 눌러야 보이고, 하나도 없으면 처음부터 보인다 */
function addRelated(found, data) {
  const base = data.state, exclude = [...picksOf(data).map(h => h.id), ...data.dropped], left = data.total - exclude.length, cards = el('div', 'cards');
  let offset = 0;
  const more = button('more', '', async () => {
    if (busy) return;
    const next = await request({ state: base, offset, exclude });
    if (next.mode === 'cancelled') return;
    if (next.mode === 'unavailable') { addFailure(next); toBottom(); return; }
    const picks = picksOf(data).map(h => h.id);             // 고른 혜택은 늘 남겨, 더 본 뒤에도 물어볼 수 있게 한다
    shown = [...picks, ...[...shown, ...next.others.map(h => h.id)].filter(id => !picks.includes(id)).slice(picks.length - 12)];
    add(next.others)?.querySelector('a.go')?.focus({ preventScroll: true });
  });
  function add(hits) {
    if (!offset && hits.length) more.before(...(picksOf(data).length ? [el('h2', '', '관련 있을 수 있는 혜택')] : []), cards);
    const added = hits.map(makeCard);
    cards.append(...added);
    offset += hits.length;
    more.textContent = `관련 있을 수 있는 혜택 더 보기 (${left - offset}개)`;
    if (offset >= left || (offset && !hits.length)) more.remove();
    return added[0];
  }
  found.append(more);
  add(data.others);
}

/* ---------- 대화 ---------- */
function addMessage(role, text) {
  const wrap = el('div', `msg ${role}`);
  if (text) wrap.append(el('div', 'bubble', text));
  messagesEl.append(wrap);
  return wrap;
}
const toBottom = () => messagesEl.lastElementChild?.scrollIntoView({ block: 'end' });      // 휴대폰을 눕히면 대화 칸이 아니라 화면 전체가 움직인다
const hello = () => addMessage('bot', '안녕하세요! 복지 혜택을 함께 찾아 드릴게요.\n예) 부천 사는 28살인데 월세가 부담돼요\n가족 수와 한 달 소득을 말씀하시면 소득 기준도 함께 봐 드려요.');

/* 이유는 작게, 질문은 크게: "나이에 따라 달라져요. 나이가 어떻게 되세요?" */
function askBox(q) {
  const box = el('div', 'askbox'), cut = q.text.lastIndexOf('. ');
  if (cut > 0) box.append(el('p', 'why', q.text.slice(0, cut + 1)));
  box.append(el('h2', '', q.text.slice(cut > 0 ? cut + 2 : 0)));
  const answers = el('div', q.options.length < 3 ? 'answers few' : 'answers');
  answers.setAttribute('role', 'group');
  answers.setAttribute('aria-label', q.text);
  q.options.forEach(o => answers.append(button('answer', o.label, () => ask({ state: merge(state, o.set) }, o.label))));
  const skip = ['household', 'earnings'].includes(q.field) ? '잘 모르겠어요' : '건너뛰기';
  answers.append(button('answer skip', skip, () => ask({ state: { ...state, skipped: [...state.skipped, q.field] } }, skip)));
  box.append(answers);
  return box;
}
function showAnswer(data, changed) {
  const q = data.question, text = q && data.answer.endsWith(q.text) ? data.answer.slice(0, -q.text.length).trim() : data.answer;
  const wrap = addMessage('bot', text);
  data.notices.forEach(n => wrap.append(el('div', 'notice', n)));
  if (q) wrap.append(askBox(q));
  if (data.relax.length) {
    const box = el('div', 'answers');
    data.relax.forEach(r => box.append(button('answer', `${r.label} 조건 지우기 (${r.count}개)`, () => ask({ state: without(state, r.field) }, `${r.label} 조건 지우기`))));
    wrap.append(box);
  }
  if (picksOf(data).length || data.others.length) showResult(makeResult(data), wrap);
  else if (changed && current) { current.home.append(current.node); current = null; resultsEl.replaceChildren(); place(); }      // 지난 조건의 결과를 남기지 않는다
  return wrap;
}
/* 실패를 알리고, 다시 해 볼 만하면 버튼을 준다 */
function addFailure(data, again) {
  const wrap = addMessage('bot', data.answer);
  if (!again || !data.retry) return;
  const box = el('div', 'answers');
  box.append(button('answer retry', '다시 시도', () => { if (busy) return; wrap.remove(); again(); }));
  wrap.append(box);
}

/* 서버에 묻고 답을 돌려준다. 실패하면 mode가 unavailable이고, 다시 해 볼 만하면 retry가 true다 */
async function request(body) {
  busy = sendBtn.disabled = true;
  document.body.classList.add('busy');
  const loading = el('div', 'msg bot typing');
  loading.append(el('i'), el('i'), el('i'), el('span', '', '찾는 중이에요'));
  messagesEl.append(loading);
  if (body.offset === undefined) toBottom();              // 더 보기는 누른 자리에 이어진다
  const stop = cancel = new AbortController();
  try {
    const res = await fetch('/api/chat', {
      signal: stop.signal,
      method: 'POST', body: JSON.stringify(body),
      headers: { 'Content-Type': 'application/json' },
    });
    const data = await res.json();
    if (!res.ok) {                                       // Vercel 방화벽이 막으면 error가 문장이 아니라 객체로 온다
      const answer = typeof data.error === 'string' ? data.error : res.status === 429 ? TOO_MANY_TEXT : ERROR_TEXT;
      return { mode: 'unavailable', answer, retry: true };
    }
    if (statusEl) statusEl.textContent = statusEl.dataset.label + data.total_tokens;
    return { retry: true, ...data };
  } catch (e) {
    if (stop.signal.aborted) return { mode: 'cancelled' };
    return { mode: 'unavailable', answer: ERROR_TEXT, retry: true };
  } finally {
    loading.remove();
    if (cancel === stop) cancel = null;
    busy = sendBtn.disabled = false; document.body.classList.remove('busy');
  }
}

/* body: {message} 또는 {state}. say: 사용자가 한 말이나 누른 것. mine: 다시 시도할 때 이미 화면에 있는 말 */
async function ask(body, say, mine) {
  if (busy) { drawBar(); return; }
  if (body.state && contradicts(state, body.state)) body = { state: { ...body.state, need: '' } };
  started = true;
  mine = mine || addMessage('user', say);
  place();
  const data = await request(body.message ? { message: body.message, state, asked, shown } : body);
  if (data.mode === 'cancelled') return;
  if (data.mode === 'unavailable') {                     // 조건과 버튼은 그대로 두고, 적은 말은 돌려준다
    if (body.message && !input.value) input.value = body.message;
    addFailure(data, () => { if (input.value === body.message) input.value = ''; ask(body, say, mine); });
    drawBar(); toBottom();
    return;
  }
  const waiting = !data.question && JSON.stringify(state) === JSON.stringify(data.state);      // 되묻기나 "고마워요": 앞의 질문은 아직 답을 기다린다
  document.querySelectorAll('.answers').forEach(b => { if (!waiting || b.querySelector('.retry')) b.remove(); });      // 지난 질문의 버튼은 없앤다
  const facts = s => JSON.stringify([s.target, s.region, s.age, s.status, s.household, s.earnings, s.income, s.topic]);
  const changed = facts(state) !== facts(data.state);
  state = data.state;
  if (!waiting) asked = data.question ? data.question.field : null;
  if (picksOf(data).length || data.others.length) shown = [...picksOf(data), ...data.others].map(h => h.id);
  drawBar();
  const answer = showAnswer(data, changed);
  mine.scrollIntoView({ block: 'start' });
  if (body.message && matchMedia('(hover: hover)').matches) input.focus({ preventScroll: true });      // 휴대폰에서는 자판이 결과를 가리지 않게 둔다
  else if (document.activeElement === document.body) {     // 누른 버튼이 사라졌다. 새 답에서 이어서 읽고 누르게 한다
    const next = answer.querySelector('.askbox') || answer;
    next.tabIndex = -1;
    next.focus({ preventScroll: true });
  }
}

$('form').addEventListener('submit', e => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || busy) return;
  input.value = '';
  ask({ message: text }, text);
});
document.querySelectorAll('#examples .tile').forEach(b => b.addEventListener('click', () => { const text = b.querySelector('.say').textContent; ask({ message: text }, text); }));
drawBar();
hello();
addEventListener('pageshow', () => drawBar());      // 뒤로 가기로 돌아오면 브라우저가 선택 칸을 옛 값으로 되돌린다
