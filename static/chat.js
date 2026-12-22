/* 대화 화면. 조건(state)은 이 화면이 들고 있다가 요청마다 보내고, 서버가 돌려준 값으로 바꾼다.
   버튼·조건 수정·더 보기는 message 없이 보낸다. 더 보기는 AI를 쓰지 않는다. */
const $ = id => document.getElementById(id);
const CONFIG = JSON.parse($('config').textContent);      // 대상, 지역, 조건 이름 (서버가 넣어 준다)
const messagesEl = $('messages'), resultsEl = $('results'), input = $('input'), sendBtn = $('send'), statusEl = $('status'), demoNote = $('demoNote');
const EMPTY = { target: 'me', region: null, age: null, status: {}, income: null, topic: '', terms: [], names: [], need: '', skipped: [], asked: 0 };
const INCOME = ['50% 이하', '51~75%', '76~100%', '101~200%', '200% 초과'];
const ERROR_TEXT = '문제가 생겼어요. 잠시 후 다시 시도해 주세요.';
const TOO_MANY_TEXT = '요청이 너무 많아요. 잠시 후 다시 시도해 주세요.';

let state = { ...EMPTY }, asked = null, shown = [], busy = false;

/* 체험 링크(주소 끝 #demo=코드)로 들어오면 코드를 이 탭에만 기억하고 주소창에서 지운다 */
let demoCode = '';
try { demoCode = sessionStorage.getItem('demoCode') || ''; } catch (e) { /* 저장소를 막아 둔 브라우저 */ }
const fromLink = new URLSearchParams(location.hash.slice(1)).get('demo');
if (fromLink) {
  demoCode = fromLink;
  try { sessionStorage.setItem('demoCode', demoCode); } catch (e) { /* 이번 화면에서만 쓴다 */ }
  window.history.replaceState(null, '', location.pathname);
}
if (demoNote) demoNote.hidden = !!demoCode;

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
  return next;
}
/* 알던 조건을 바꾸거나 지웠는가? 그러면 앞에서 한 말(need)에 옛 조건이 들어 있을 수 있어 버린다. conditions.py 의 contradicts 와 같은 규칙이다 */
function contradicts(before, after) {
  const { region, age, income } = before, r = after.region, a = after.age;
  return before.target !== after.target
    || !!region && (!r || region[0] !== r[0] || !!region[1] && region[1] !== r[1])
    || !!age && (!a || a[0] < age[0] || a[1] > age[1])
    || !!income && income !== after.income
    || Object.entries(before.status).some(([name, yes]) => after.status[name] !== yes);
}
const ageText = ([low, high]) => low === high ? `${low}세` : high >= 120 ? `${low}세 이상` : low === 0 ? `${high}세 이하` : `${low}~${high}세`;

/* ---------- 조건 줄 ---------- */
function conditionList() {
  const list = [];
  if (state.region) list.push(['region', state.region[1] || state.region[0], '지역']);
  if (state.age) list.push(['age', ageText(state.age), '나이']);
  for (const [name, yes] of Object.entries(state.status)) list.push([name, CONFIG.statuses[name] + (yes ? '' : ' 아님'), CONFIG.statuses[name]]);
  if (state.income) list.push(['income', '중위소득 ' + INCOME[state.income - 1], '소득']);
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
$('restart').addEventListener('click', () => {
  if (busy) return;
  state = { ...EMPTY }; asked = null; shown = [];
  started = false; current = null;
  messagesEl.replaceChildren(); resultsEl.replaceChildren();
  drawBar(); hello(); place(); input.focus();
});

/* 조건 추가 창 */
const dialog = $('addDialog');
let picked = {};
function drawPicked() {
  document.querySelectorAll('#statusList button').forEach(b => b.setAttribute('aria-pressed', String(picked[b.dataset.name] === true)));
}
$('add').addEventListener('click', () => {
  picked = { ...state.status };
  $('addSido').value = state.region ? state.region[0] : '';
  $('addSigungu').value = state.region ? state.region[1] : '';
  $('addAge').value = state.age && state.age[0] === state.age[1] ? state.age[0] : '';
  $('addIncome').value = state.income || '';
  drawPicked();
  dialog.showModal();
});
$('statusList').append(...Object.entries(CONFIG.statuses).map(([name, label]) => {
  const b = button('toggle', label, () => { if (picked[name] === true) delete picked[name]; else picked[name] = true; drawPicked(); });
  b.dataset.name = name;
  return b;
}));
$('addCancel').addEventListener('click', () => dialog.close());
$('addSido').addEventListener('change', () => $('addSido').setCustomValidity(''));
$('addForm').addEventListener('submit', e => {
  e.preventDefault();
  const age = $('addAge').value.trim(), sido = $('addSido').value;
  if (!sido && $('addSigungu').value.trim()) {              // 시·군·구만으로는 어디인지 알 수 없다. 말없이 버리지 않는다
    $('addSido').setCustomValidity('시·도도 함께 골라 주세요.');
    $('addSido').reportValidity();
    return;
  }
  dialog.close();
  ask({ state: {
    ...state, asked: 0, status: picked,
    region: sido ? [sido, $('addSigungu').value.trim()] : null,
    age: age ? [Number(age), Number(age)] : state.age && state.age[0] !== state.age[1] ? state.age : null,
    income: Number($('addIncome').value) || null,
  } }, '조건 고치기');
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
const wide = matchMedia('(min-width: 1000px)');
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

function foundTitle(data) {
  const title = el('h2');
  if (data.loose) title.textContent = '찾는 내용과 다를 수 있어요';
  else if (!data.hits.length) title.textContent = '관련 있을 수 있는 혜택';
  else title.append(`${data.total}개 중에서 AI가 `, el('em', '', `${data.hits.length}개`), '를 골랐어요');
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
  if (data.hits.length) found.append(cardList(data.hits));
  if (data.total > data.hits.length) addRelated(found, data);
  return found;
}
/* AI가 고르지 않은 혜택. 고른 것이 있으면 버튼을 눌러야 보이고, 하나도 없으면 처음부터 보인다 */
function addRelated(found, data) {
  const base = data.state, exclude = data.hits.map(h => h.id), left = data.total - exclude.length, cards = el('div', 'cards');
  let offset = 0;
  const more = button('more', '', async () => {
    if (busy) return;
    const next = await request({ state: base, offset, exclude });
    if (next.mode === 'unavailable') { addFailure(next); toBottom(); return; }
    shown = [...shown, ...next.others.map(h => h.id)].slice(-12);
    add(next.others)?.querySelector('a.go')?.focus({ preventScroll: true });
  });
  function add(hits) {
    if (!offset && hits.length) more.before(...(exclude.length ? [el('h2', '', '관련 있을 수 있는 혜택')] : []), cards);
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
const toBottom = () => { messagesEl.scrollTop = messagesEl.scrollHeight; };
const hello = () => addMessage('bot', '안녕하세요! 복지 혜택을 함께 찾아 드릴게요.\n예) 부천 사는 28살인데 월세가 부담돼요');

/* 이유는 작게, 질문은 크게: "나이에 따라 달라져요. 나이가 어떻게 되세요?" */
function askBox(q) {
  const box = el('div', 'askbox'), cut = q.text.lastIndexOf('. ');
  if (cut > 0) box.append(el('p', 'why', q.text.slice(0, cut + 1)));
  box.append(el('h2', '', q.text.slice(cut > 0 ? cut + 2 : 0)));
  const answers = el('div', q.options.length < 3 ? 'answers few' : 'answers');
  answers.setAttribute('role', 'group');
  answers.setAttribute('aria-label', q.text);
  q.options.forEach(o => answers.append(button('answer', o.label, () => ask({ state: merge(state, o.set) }, o.label))));
  answers.append(button('answer skip', '건너뛰기', () => ask({ state: { ...state, skipped: [...state.skipped, q.field] } }, '건너뛰기')));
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
  if (data.hits.length || data.others.length) showResult(makeResult(data), wrap);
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
  busy = sendBtn.disabled = $('add').disabled = true;      // 조건 창을 열어 두면 방금 온 답을 덮어쓴다
  document.body.classList.add('busy');
  const loading = el('div', 'msg bot typing');
  loading.append(el('i'), el('i'), el('i'), el('span', '', '찾는 중이에요'));
  messagesEl.append(loading);
  toBottom();
  try {
    const res = await fetch('/api/chat', {
      method: 'POST', body: JSON.stringify(body),
      headers: { 'Content-Type': 'application/json', 'X-Demo-Code': encodeURIComponent(demoCode) },
    });
    const data = await res.json();
    if (!res.ok) {                                       // Vercel 방화벽이 막으면 error가 문장이 아니라 객체로 온다
      const answer = typeof data.error === 'string' ? data.error : res.status === 429 ? TOO_MANY_TEXT : ERROR_TEXT;
      return { mode: 'unavailable', answer, retry: true };
    }
    if (statusEl) statusEl.textContent = statusEl.dataset.label + data.total_tokens;
    if (demoNote) demoNote.hidden = data.ai_open;        // 코드가 틀렸으면 안내를 다시 보여 준다
    return { ...data, retry: data.ai_open };
  } catch (e) {
    return { mode: 'unavailable', answer: ERROR_TEXT, retry: true };
  } finally {
    loading.remove();
    busy = sendBtn.disabled = $('add').disabled = false; document.body.classList.remove('busy');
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
  if (data.mode === 'unavailable') {                     // 조건과 버튼은 그대로 두고, 적은 말은 돌려준다
    if (body.message && !input.value) input.value = body.message;
    addFailure(data, () => { if (input.value === body.message) input.value = ''; ask(body, say, mine); });
    drawBar(); toBottom();
    return;
  }
  const waiting = !data.question && JSON.stringify(state) === JSON.stringify(data.state);      // 되묻기나 "고마워요": 앞의 질문은 아직 답을 기다린다
  document.querySelectorAll('.answers').forEach(b => { if (!waiting || b.querySelector('.retry')) b.remove(); });      // 지난 질문의 버튼은 없앤다
  const facts = s => JSON.stringify([s.target, s.region, s.age, s.status, s.income, s.topic]);
  const changed = facts(state) !== facts(data.state);
  state = data.state;
  if (!waiting) asked = data.question ? data.question.field : null;
  if (data.hits.length || data.others.length) shown = [...data.hits, ...data.others].map(h => h.id);
  drawBar();
  const answer = showAnswer(data, changed);
  mine.scrollIntoView({ block: 'start' });
  if (body.message && matchMedia('(hover: hover)').matches) input.focus();      // 휴대폰에서는 자판이 결과를 가리지 않게 둔다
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
