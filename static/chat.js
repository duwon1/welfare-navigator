/* 대화 화면. 조건(state)은 이 화면이 들고 있다가 요청마다 보내고, 서버가 돌려준 값으로 바꾼다.
   버튼·조건 수정·더 보기는 message 없이 보낸다. 더 보기는 AI를 쓰지 않는다. */
const $ = id => document.getElementById(id);
const CONFIG = JSON.parse($('config').textContent);      // 조건 이름 (서버가 넣어 준다)
const messagesEl = $('messages'), resultsEl = $('results'), input = $('input'), sendBtn = $('send'), statusEl = $('status');
const EMPTY = { target: 'me', region: null, age: null, status: {}, household: null, earnings: null, income: null, percent: null, topic: '', terms: [], names: [], need: '', life: '', topic_from: '', skipped: [], asked: 0 };
const INCOME = ['50% 이하', '51~75%', '76~100%', '101~200%', '200% 초과'];
const ERROR_TEXT = '문제가 생겼어요. 잠시 후 다시 시도해 주세요.';
const TOO_MANY_TEXT = '요청이 너무 많아요. 잠시 후 다시 시도해 주세요.';

let state = { ...EMPTY }, asked = null, busy = false, cancel = null;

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

/* ---------- 움직임: 모양은 style.css, 순서와 때는 여기 ---------- */
const LETTER = 32, TALK = 2200, REVEAL = 2400;      // ms. 한 글자가 나오는 시간, 긴 말이 다 나오는 데 걸리는 가장 긴 시간, 말이 끝난 뒤 나머지가 모두 나오는 시간
const talkTime = text => Math.min(TALK, LETTER * text.length);
const inTurn = nodes => [...nodes].forEach((n, i) => n.style.setProperty('--n', i));      // 차례로 나타날 순서
/* 새로 나온 것만 움직인다. 화면 크기가 바뀌어 자리를 옮길 때 다시 움직이지 않게 표시를 곧 지운다 */
function reveal(node, wait = 0) {
  node.style.setProperty('--t', `${wait}ms`);
  node.classList.add('fresh');
  setTimeout(() => node.classList.remove('fresh'), wait + REVEAL);
  return node;
}
/* 한 글자씩 나오는 말. 글은 처음부터 다 넣고 아직 안 나온 글자만 투명하게 칠한다. 그래서 화면이 밀리지 않고, 화면 읽기 프로그램은 온전한 문장을 읽는다.
   이렇게 칠하지 못하는 옛 브라우저와 "움직임 줄이기"를 켠 기기에서는 한 번에 보인다 */
const unsaid = window.Highlight && CSS.highlights ? new Highlight() : null;
if (unsaid) CSS.highlights.set('unsaid', unsaid);
function speak(text, time) {
  if (!unsaid || matchMedia('(prefers-reduced-motion: reduce), (forced-colors: active)').matches) return;      // 고대비 화면에서는 안 나온 글자가 색 띠로 보인다
  const rest = new Range();
  let start;
  rest.selectNodeContents(text);
  unsaid.add(rest);
  requestAnimationFrame(function next(now) {
    start ??= now;
    const said = Math.floor(text.length * (now - start) / time);
    if (said >= text.length || !unsaid.has(rest)) { unsaid.delete(rest); return; }
    rest.setStart(text, said);
    requestAnimationFrame(next);
  });
}
/* 기다리지 않고 누르거나 움직이면 남은 것을 바로 다 보여 준다.
   click을 먼저(capture) 받는다: 손을 댈 때(pointerdown) 보여 주면 그 자리에 막 나타난 버튼이 눌리고, 나중에 받으면 방금 누른 것의 답까지 다 나온 것으로 친다 */
function hurry() {
  unsaid?.clear();
  document.querySelectorAll('.fresh').forEach(n => n.classList.remove('fresh'));
}
['click', 'touchmove', 'wheel', 'keydown'].forEach(type => addEventListener(type, hurry, { passive: true, capture: true }));
const merge = (base, change) => ({ ...base, ...change, status: { ...base.status, ...(change.status || {}) } });
function without(base, field) {
  const next = { ...base, status: { ...base.status }, skipped: [...base.skipped, CONFIG.fields[field] || field], asked: 0 };      // 지운 조건은 다시 묻지 않는다
  if (field in next.status) delete next.status[field]; else next[field] = null;
  /* understand.py 의 without 과 같은 규칙이다 */
  if (field === 'earnings' || field === 'income') next.earnings = next.income = next.percent = null;
  if (['household', 'single_household'].includes(field) && (base.percent === null || base.earnings !== null)) next.income = next.percent = null;      // 가족 수에 맞춘 구간. 말한 비율은 남긴다
  if (base.topic_from && (base.topic_from === field || (field === 'household' && base.topic_from === 'single_household'))) Object.assign(next, { topic: '', terms: [], names: [], need: '', life: '', topic_from: '' });      // 상황에서 나온 주제
  return next;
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
  const before = [...$('conditions').children].map(b => b.firstChild.data);
  $('conditions').replaceChildren(...conditionList().map(([field, text, label]) => {
    const b = button(before.includes(text) ? 'pill' : 'pill new', text, () => ask({ state: without(state, field) }, `${label} 조건 지우기`));
    b.setAttribute('aria-label', `${text} 지우기`);
    b.append(icon('x', 16));
    return b;
  }));
}
$('restart').addEventListener('click', () => {
  if (cancel) cancel.abort();                               // 답을 기다리던 중이면 그만둔다
  state = { ...EMPTY }; asked = null;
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
  const card = el('article', 'card'); card.dataset.id = src.id;
  const mark = el('span', `icon ${src.kind}`), title = el('div');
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
wide.addEventListener('change', () => { hurry(); place(); });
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
  let n = 0;                                              // 제목과 '더 보기'는 바로 뒤에 올 카드와 함께 나온다
  found.querySelectorAll('h2, .hint, .card, .more').forEach(e => e.style.setProperty('--n', e.matches('.card') ? n++ : n));
  return found;
}
/* AI가 고르지 않은 혜택. 아래로 내리면 이어서 나온다. 고른 것이 하나도 없으면 처음부터 네 개가 보인다 */
function addRelated(found, data) {
  const base = data.state, exclude = [...picksOf(data).map(h => h.id), ...data.dropped], left = data.total - exclude.length, cards = el('div', 'cards');
  let offset = 0, loading = false, failed = false;
  const more = button('more', '', () => load(true));       // 내리지 않고 눌러도 되고, 이어 받지 못했을 때 다시 누른다
  more.addEventListener('near', () => load(false));
  /* 대화와 따로 받는다. "찾는 중"을 띄우지 않고, 그동안 말을 보낼 수도 있다 */
  async function load(pressed) {
    if (loading || (failed && !pressed)) return;
    loading = true;
    more.textContent = '더 불러오는 중이에요';
    const tail = messagesEl.lastElementChild, next = await post({ state: base, offset, exclude });
    loading = false;
    failed = next.mode === 'unavailable';
    if (failed) { more.textContent = '불러오지 못했어요. 다시 불러오기'; return; }
    if (!wide.matches && tail !== messagesEl.lastElementChild) { label(); return; }      // 그사이 물었다. 위에 끼워 넣으면 새 답이 화면 밖으로 밀린다
    if (!next.others.length) { more.remove(); return; }
    const focused = document.activeElement, move = focused === more || (pressed && focused === document.body);      // 그사이 글을 쓰고 있으면 빼앗지 않는다
    cards.setAttribute('aria-live', 'off');                 // 좁은 화면에서는 대화 안에 있다. 수십 장을 다 읽어 주지 않게 한다
    const first = add(next.others);
    if (move) first.querySelector('a.go')?.focus({ preventScroll: true });
  }
  const label = () => { more.textContent = `관련 있을 수 있는 혜택 더 보기 (${left - offset}개)`; };
  function add(hits) {
    if (!offset && hits.length) more.before(...(picksOf(data).length ? [el('h2', '', '관련 있을 수 있는 혜택'), el('p', 'hint', 'AI가 내용까지 확인하지는 않은 혜택이에요.')] : []), cards);
    const added = hits.map(makeCard);
    cards.append(...added);
    added.forEach((c, i) => c.style.setProperty('--n', Math.min(i, 8) / 4));      // 많이 한꺼번에 오므로 간격을 줄인다
    if (found.isConnected) added.forEach(c => reveal(c));      // 처음 나온 결과는 통째로 움직인다
    offset += hits.length;
    label();
    if (offset >= left) more.remove();
    return added[0];
  }
  found.append(more);
  add(data.others);
}

/* 끝에 가까워지면 이어서 받는다. 답이 막 나오는 동안에 화면이 스스로 움직인 것과, 좁은 화면에서 결과 아래로 대화가 이어진 뒤의 것은 세지 않는다 */
function nearEnd(e) {
  const more = current?.node.querySelector('.more'), top = more?.getBoundingClientRect().top;
  if (!more || busy || current.node.matches('.fresh') || !(wide.matches || messagesEl.lastElementChild === current.home)) return;
  if (e.target !== document && !(wide.matches ? resultsEl : messagesEl).contains(e.target)) return;
  if (top < innerHeight + 800) more.dispatchEvent(new Event('near'));
}
['scroll', 'wheel', 'touchmove'].forEach(type => addEventListener(type, nearEnd, { passive: true, capture: true }));
/* "그건 어디서 신청해?"가 가리킬 혜택: 맨 앞의 네 개(고른 것은 모두 여기 든다)와 지금 눈앞에 있는 것 */
function onScreen() {
  const cards = current ? [...current.node.querySelectorAll('.card')] : [];
  const seen = cards.filter(c => { const r = c.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight; });
  return [...new Set([...cards.slice(0, 4), ...seen].map(c => c.dataset.id))].slice(0, 12);
}

/* ---------- 대화 ---------- */
function addMessage(role, text) {
  const wrap = el('div', `msg ${role}`);
  const bubble = el('div', 'bubble', text), time = role === 'bot' ? talkTime(text) : 0;
  if (text) wrap.append(bubble);
  messagesEl.append(reveal(wrap, time));
  if (time) speak(bubble.firstChild, time);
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
  inTurn(answers.children);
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
  if (picksOf(data).length || data.others.length) showResult(reveal(makeResult(data), talkTime(text) + (q ? 500 : 200)), wrap);      // 말, 질문, 혜택의 차례로
  else if (changed && current && !data.keep) { current.home.append(current.node); current = null; resultsEl.replaceChildren(); place(); }      // 지난 조건의 결과를 남기지 않는다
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
async function post(body, signal) {
  try {
    const res = await fetch('/api/chat', {
      signal,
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
    if (signal?.aborted) return { mode: 'cancelled' };
    return { mode: 'unavailable', answer: ERROR_TEXT, retry: true };
  }
}
/* 대화에서 묻는다. 답을 기다리는 동안 "찾는 중"을 띄우고 다른 것을 묻지 못하게 한다 */
async function request(body) {
  busy = sendBtn.disabled = true;
  document.body.classList.add('busy');
  const loading = el('div', 'msg bot typing'), scan = el('div', 'scan');      // 돋보기가 혜택 카드 석 장을 훑는다
  scan.append(el('i'), el('i'), el('i'), icon('find', 30));
  loading.append(scan, el('span', '', '찾는 중이에요'));
  messagesEl.append(loading);
  toBottom();
  const stop = cancel = new AbortController(), data = await post(body, stop.signal);
  loading.remove();
  if (cancel === stop) cancel = null;
  busy = sendBtn.disabled = false; document.body.classList.remove('busy');
  return data;
}

/* body: {message} 또는 {state}. say: 사용자가 한 말이나 누른 것. mine: 다시 시도할 때 이미 화면에 있는 말 */
async function ask(body, say, mine) {
  if (busy) return;
  started = true;
  const shown = onScreen();                              // 내 말이 붙어 화면이 움직이기 전에 센다
  mine = mine || addMessage('user', say);
  place();
  const data = await request(body.message ? { message: body.message, state, asked, shown } : body);
  if (data.mode === 'cancelled') return;
  if (data.mode === 'unavailable') {                     // 조건과 버튼은 그대로 두고, 적은 말은 돌려준다
    if (body.message && !input.value) input.value = body.message;
    addFailure(data, () => { if (input.value === body.message) input.value = ''; ask(body, say, mine); });
    toBottom();
    return;
  }
  const waiting = data.keep || !data.question && JSON.stringify({ ...state, need: '' }) === JSON.stringify({ ...data.state, need: '' });      // 화면의 혜택을 묻는 말, 되묻기, "고마워요": 앞의 질문은 아직 답을 기다린다
  document.querySelectorAll('.answers').forEach(b => { if (!waiting || b.querySelector('.retry')) b.remove(); });      // 지난 질문의 버튼은 없앤다
  const facts = s => JSON.stringify([s.target, s.region, s.age, s.status, s.household, s.earnings, s.income, s.topic]);
  const changed = facts(state) !== facts(data.state);
  state = data.state;
  if (!waiting) asked = data.question ? data.question.field : null;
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
hello();
