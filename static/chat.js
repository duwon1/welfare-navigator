/* 대화 화면. 조건(state)은 이 화면이 들고 있다가 요청마다 보내고, 서버가 돌려준 값으로 바꾼다.
   버튼·조건 수정·더 보기는 message 없이 보낸다. 더 보기는 AI를 쓰지 않는다. */
const $ = id => document.getElementById(id);
const CONFIG = JSON.parse($('config').textContent);      // 대상, 지역, 조건 이름 (서버가 넣어 준다)
const messagesEl = $('messages'), input = $('input'), sendBtn = $('send'), statusEl = $('status'), demoNote = $('demoNote');
const EMPTY = { target: 'me', region: null, age: null, status: {}, income: null, topic: '', terms: [], names: [], skipped: [], asked: 0 };
const INCOME = ['50% 이하', '51~75%', '76~100%', '101~200%', '200% 초과'];
const MODE_LABEL = { ai: 'AI 답변', cache: '저장된 답변' };
const ERROR_TEXT = '문제가 생겼어요. 잠시 후 다시 시도해 주세요.';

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
const merge = (base, change) => ({ ...base, ...change, status: { ...base.status, ...(change.status || {}) } });
function without(base, field) {
  const next = { ...base, status: { ...base.status }, asked: 0 };
  if (field in next.status) delete next.status[field]; else next[field] = null;
  return next;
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
    const b = button('cond', text, () => ask({ state: without(state, field) }, `${label} 조건 지우기`));
    b.setAttribute('aria-label', `${text} 지우기`);
    b.append(el('span', 'x', '✕'));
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
  messagesEl.replaceChildren();
  $('examples').hidden = false;
  drawBar(); hello(); input.focus();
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
  const b = button('chip', label, () => { if (picked[name] === true) delete picked[name]; else picked[name] = true; drawPicked(); });
  b.dataset.name = name;
  return b;
}));
$('addCancel').addEventListener('click', () => dialog.close());
$('addForm').addEventListener('submit', e => {
  e.preventDefault();
  const age = $('addAge').value.trim(), sido = $('addSido').value;
  dialog.close();
  ask({ state: {
    ...state, asked: 0, status: picked,
    region: sido ? [sido, $('addSigungu').value.trim()] : null,
    age: age ? [Number(age), Number(age)] : state.age && state.age[0] !== state.age[1] ? state.age : null,
    income: Number($('addIncome').value) || null,
  } }, '조건 고치기');
});

/* ---------- 혜택 카드 ---------- */
function makeCard(src) {
  const card = el('div', 'card'), tags = el('div', 'tags');
  (src.tags || []).forEach(t => tags.append(el('span', '', t)));
  card.append(tags, el('h4', '', src.name));
  if (src.matched.length || src.to_check.length) {
    const fit = el('div', 'fit');
    if (src.matched.length) fit.append(el('span', 'ok', '맞음: ' + src.matched.join(', ')));
    if (src.to_check.length) fit.append(el('span', 'check', '확인 필요: ' + src.to_check.join(', ')));
    card.append(fit);
  }
  if (src.summary) card.append(el('p', 'sum', src.summary));
  const rows = [['담당부처', src.org], ['신청방법', (src.how_to_apply || '').replaceAll('||', ', ')],
                ['신청기한', src.deadline], ['문의처', src.phone]].filter(r => r[1]);
  if (rows.length) {
    const dl = el('dl');
    rows.forEach(([k, v]) => dl.append(el('dt', '', k), el('dd', '', v)));
    card.append(dl);
  }
  if (src.link) {
    const act = el('div', 'card-actions'), a = el('a', '', '자세히 보기');
    a.href = src.link; a.target = '_blank'; a.rel = 'noopener noreferrer';
    a.setAttribute('aria-label', `${src.name} 자세히 보기`);
    act.append(a); card.append(act);
  }
  return card;
}

/* ---------- 대화 ---------- */
function addMessage(role, text, cls) {
  const wrap = el('div', `msg ${role} ${cls || ''}`);
  if (text) wrap.append(el('div', 'bubble', text));
  messagesEl.append(wrap);
  return wrap;
}
const toBottom = () => { messagesEl.scrollTop = messagesEl.scrollHeight; };
const hello = () => addMessage('bot', '안녕하세요! 복지 혜택을 함께 찾아 드릴게요.\n어떤 도움이 필요하신지 편하게 말씀해 주세요. 예) 부천 사는 28살인데 월세가 부담돼요');

function answerButtons(q) {
  const box = el('div', 'answers');
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', q.text);
  q.options.forEach(o => box.append(button('chip', o.label, () => ask({ state: merge(state, o.set) }, o.label))));
  box.append(button('chip skip', '건너뛰기', () => ask({ state: { ...state, skipped: [...state.skipped, q.field] } }, '건너뛰기')));
  return box;
}
function showAnswer(data) {
  const wrap = addMessage('bot', data.answer), base = data.state;
  data.notices.forEach(n => wrap.append(el('div', 'notice', n)));
  if (data.question) wrap.append(answerButtons(data.question));
  if (data.relax.length) {
    const box = el('div', 'answers');
    data.relax.forEach(r => box.append(button('chip', `${r.label} 조건 지우기 (${r.count}개)`, () => ask({ state: without(state, r.field) }, `${r.label} 조건 지우기`))));
    wrap.append(box);
  }
  if (data.hits.length) {
    if (data.loose) wrap.append(el('div', 'loose', '찾는 내용과 다를 수 있어요'));
    const cards = el('div', 'cards');
    cards.append(...data.hits.map(makeCard));
    wrap.append(cards);
  }
  if (data.total > data.hits.length) addRelated(wrap, data);
  if (MODE_LABEL[data.mode]) wrap.append(el('div', 'tag ai', MODE_LABEL[data.mode]));
  return wrap;
}
/* AI가 고르지 않은 혜택. 고른 것이 있으면 버튼을 눌러야 보이고, 하나도 없으면 처음부터 보인다 */
function addRelated(wrap, data) {
  const base = data.state, exclude = data.hits.map(h => h.id), left = data.total - exclude.length;
  const title = el('div', 'loose', '관련 있을 수 있는 혜택'), cards = el('div', 'cards');
  let offset = 0;
  const more = button('btn ghost more', '', async () => {
    if (busy) return;
    const next = await request({ state: base, offset, exclude });
    if (!next) return;
    if (next.mode === 'unavailable') { addMessage('bot', next.answer); return; }
    shown = [...shown, ...next.others.map(h => h.id)].slice(-12);
    add(next.others)?.querySelector('a')?.focus({ preventScroll: true });
  });
  function add(hits) {
    if (!offset && hits.length) more.before(title, cards);
    const added = hits.map(makeCard);
    cards.append(...added);
    offset += hits.length;
    more.textContent = `관련 있을 수 있는 혜택 더 보기 (${left - offset}개)`;
    if (offset >= left || (offset && !hits.length)) more.remove();
    return added[0];
  }
  wrap.append(more);
  add(data.others);
}

/* 서버에 묻고 답을 돌려준다. 실패하면 화면에 알리고 null */
async function request(body) {
  busy = true; sendBtn.disabled = true; document.body.classList.add('busy');
  const loading = addMessage('bot', '찾는 중...', 'typing');
  toBottom();
  try {
    const res = await fetch('/api/chat', {
      method: 'POST', body: JSON.stringify(body),
      headers: { 'Content-Type': 'application/json', 'X-Demo-Code': encodeURIComponent(demoCode) },
    });
    const data = await res.json();
    if (!res.ok) { addMessage('bot', data.error || ERROR_TEXT); return null; }
    if (statusEl) statusEl.textContent = statusEl.dataset.label + data.total_tokens;
    if (demoNote) demoNote.hidden = data.ai_open;        // 코드가 틀렸으면 안내를 다시 보여 준다
    return data;
  } catch (e) {
    addMessage('bot', ERROR_TEXT);
    return null;
  } finally {
    loading.remove();
    busy = false; sendBtn.disabled = false; document.body.classList.remove('busy');
  }
}

/* body: {message} 또는 {state}. say: 사용자가 한 말이나 누른 것 */
async function ask(body, say) {
  if (busy) { drawBar(); return; }
  $('examples').hidden = true;
  const mine = addMessage('user', say);
  const data = await request(body.message ? { message: body.message, state, asked, shown } : body);
  if (body.message && (!data || data.mode === 'unavailable') && !input.value) input.value = body.message;      // 다시 적지 않게 돌려준다
  if (!data) { drawBar(); toBottom(); return; }
  if (data.mode === 'unavailable') { addMessage('bot', data.answer); drawBar(); toBottom(); return; }      // 조건과 버튼은 그대로 둔다
  document.querySelectorAll('.answers').forEach(b => b.remove());      // 지난 질문의 버튼은 없앤다
  state = data.state;
  asked = data.question ? data.question.field : null;
  if (data.hits.length || data.others.length) shown = [...data.hits, ...data.others].map(h => h.id);
  drawBar();
  showAnswer(data);
  mine.scrollIntoView({ block: 'start' });
  if (body.message && matchMedia('(hover: hover)').matches) input.focus();      // 휴대폰에서는 자판이 결과를 가리지 않게 둔다
}

$('form').addEventListener('submit', e => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || busy) return;
  input.value = '';
  ask({ message: text }, text);
});
document.querySelectorAll('#examples button').forEach(b => b.addEventListener('click', () => ask({ message: b.textContent }, b.textContent)));
drawBar();
hello();
