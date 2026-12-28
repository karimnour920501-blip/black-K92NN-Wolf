const WOLF_ICON = `<svg class="wolf-mark" viewBox="0 0 64 64" aria-hidden="true" focusable="false"><path d="M10 14 25 20 33 11 54 16 47 29 54 49 34 39 17 51 20 32Z" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/><path d="m25 20 9 19 13-10" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const state = { courses: [], activeCourse: null, activeLesson: null, user: null, progress: {} };
const $ = (s) => document.querySelector(s);
const esc = (value) => String(value).replace(/[&<>'"]/g, (c) => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', "'":'&#39;', '"':'&quot;' }[c]));
const formatTitle = (value) => esc(value).replace(/\b(PRG-\d{2})\b/g, '<bdi dir="ltr">$1</bdi>');
const formatUnits = (count) => Number(count) === 1 ? 'وحدة واحدة' : `${count} وحدات`;
const token = () => sessionStorage.getItem('bw_session_token') || '';
async function api(path, options = {}) {
  const headers = { ...(options.body ? {'Content-Type':'application/json'} : {}), ...(options.headers || {}) };
  if (token()) headers.Authorization = `Bearer ${token()}`;
  const response = await fetch(path, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) { const error = new Error(data.detail || `HTTP_${response.status}`); error.status = response.status; error.data = data; throw error; }
  return data;
}
function toast(text) { const node = $('#toast'); node.textContent = text; node.classList.add('show'); setTimeout(() => node.classList.remove('show'), 2600); }
function setSession(result) {
  sessionStorage.setItem('bw_session_token', result.token);
  state.user = { id: result.user_id, username: result.username, display_name: result.display_name };
  $('#studentChip').textContent = `${state.user.display_name} · تقدم خادمي`;
  $('#loginBtn').textContent = 'خروج المتعلم';
}
async function restoreSession() {
  if (!token()) return;
  try { const result = await api('/api/state'); state.user = result.user; $('#studentChip').textContent = `${state.user.display_name} · تقدم خادمي`; $('#loginBtn').textContent = 'خروج المتعلم'; }
  catch { sessionStorage.removeItem('bw_session_token'); }
}
async function loadCourses() {
  const { courses } = await api('/api/courses');
  state.courses = await Promise.all(courses.map(async (summary) => ({ ...summary, detail: await api(`/api/courses/${summary.track_id}`) })));
  await refreshProgress();
  const count = state.courses.reduce((n, c) => n + c.lessons, 0);
  $('#lessonCount').textContent = String(count).padStart(2, '0');
  $('#healthCourses').textContent = `${state.courses.length} TRACKS`;
  renderCards($('#homeTracks')); renderCards($('#learnTracks'));
}
async function refreshProgress() {
  if (!state.user) return;
  await Promise.all(state.courses.map(async (course) => { try { state.progress[course.track_id] = await api(`/api/courses/${course.track_id}/progress`); } catch {} }));
}
function renderCards(target) {
  if (!target) return;
  target.innerHTML = state.courses.map((course, index) => {
    const cyber = course.track_id === 'cybersecurity';
    const progress = state.progress[course.track_id] || { passed: 0 };
    return `<article class="track-card ${cyber ? 'cyber' : ''}" data-course="${esc(course.track_id)}"><div class="track-index">0${index + 1} / ${cyber ? 'SECURITY' : 'PYTHON'}</div><div class="track-icon">${cyber ? '◈' : '⌘'}</div><h3>${esc(course.title)}</h3><p>${cyber ? 'أساسيات عملية لحماية الحسابات، البيانات، والهوية الرقمية.' : 'منطق، متغيرات، شروط، حلقات، دوال، وتصحيح أول مشروع.'}</p><div class="track-meta"><span><b>${course.lessons}</b> دروس</span><span>${formatUnits(course.modules)}</span><span><b>${progress.passed || 0}</b> مكتمل</span></div></article>`;
  }).join('');
  target.querySelectorAll('[data-course]').forEach((card) => card.addEventListener('click', () => openCourse(card.dataset.course)));
}
function openCourse(id) {
  state.activeCourse = state.courses.find((c) => c.track_id === id); if (!state.activeCourse) return;
  $('#lessonWorkspace').innerHTML = `<div class="learning-layout"><aside class="unit-tabs">${state.activeCourse.detail.modules.map((module, i) => `<button type="button" class="${i === 0 ? 'active' : ''}" data-module="${i}">${formatTitle(module.title)}</button>`).join('')}</aside><div><div id="lessonList"></div><div id="lessonPanel"></div></div></div>`;
  const tabs = [...document.querySelectorAll('[data-module]')];
  const showModule = (index) => { tabs.forEach((tab) => tab.classList.toggle('active', Number(tab.dataset.module) === index)); const module = state.activeCourse.detail.modules[index]; $('#lessonList').innerHTML = `<div class="lesson-tabs">${module.lessons.map((lesson, i) => `<button type="button" class="lesson-button ${i === 0 ? 'active' : ''}" data-lesson="${esc(lesson.id)}">${esc(lesson.title)}</button>`).join('')}</div>`; $('#lessonList').querySelectorAll('[data-lesson]').forEach((button) => button.addEventListener('click', () => { $('#lessonList').querySelectorAll('.lesson-button').forEach((b) => b.classList.remove('active')); button.classList.add('active'); showLesson(module.lessons.find((l) => String(l.id) === button.dataset.lesson)); })); showLesson(module.lessons[0]); };
  tabs.forEach((tab) => tab.addEventListener('click', () => showModule(Number(tab.dataset.module)))); showModule(0); $('#lessonWorkspace').scrollIntoView({ behavior: 'smooth', block: 'start' });
}
function lessonText(lesson) {
  const source = lesson.body.startsWith(lesson.title) ? lesson.body.slice(lesson.title.length).trimStart() : lesson.body;
  return esc(source).split('\n\n').map((part) => /\b(def |print|for |if |age =|numbers =|score =|try:)/.test(part) ? `<pre class="lesson-code"><code dir="ltr">${part}</code></pre>` : `<p>${part.replace(/\n/g, '<br>')}</p>`).join('');
}
function showLesson(lesson) {
  state.activeLesson = lesson; const progress = state.progress[state.activeCourse.track_id] || { scores: {} }; const oldScore = progress.scores?.[String(lesson.id)];
  $('#lessonPanel').innerHTML = `<article class="lesson-panel"><div class="section-kicker">${esc(state.activeCourse.title)} / LESSON</div><h2>${esc(lesson.title)}</h2><div class="lesson-body">${lessonText(lesson)}</div><div class="quiz-box"><div class="section-kicker">KNOWLEDGE CHECK / SERVER GRADED</div><h3>اختبر الإشارة التي بقيت معك.</h3><button class="gold-btn" id="startQuiz" type="button">${oldScore == null ? 'ابدأ التقييم' : 'أعد التقييم'} <span>←</span></button><div id="quizMount"><div class="quiz-result">${oldScore == null ? 'لم تُجرَ محاولة بعد.' : `أفضل نتيجة محفوظة: ${oldScore}%`}</div></div></div></article>`;
  $('#startQuiz').addEventListener('click', beginAttempt);
}
async function beginAttempt() {
  if (!state.user) { toast('سجّل دخولك أولاً لحفظ التقييم.'); $('#loginDialog').showModal(); return; }
  try { const attempt = await api(`/api/courses/${state.activeCourse.track_id}/lessons/${state.activeLesson.id}/attempts`, { method: 'POST' }); renderQuiz(attempt); }
  catch (error) { toast(error.status === 429 ? 'تجاوزت حد المحاولات، حاول لاحقاً.' : 'تعذر بدء التقييم.'); }
}
function renderQuiz(attempt) {
  const mount = $('#quizMount'); mount.innerHTML = `<form id="quizForm">${attempt.questions.map((q, qi) => `<fieldset><legend class="quiz-q">${qi + 1}. ${esc(q.q)}</legend>${q.options.map((option, oi) => `<label class="quiz-opt"><input type="radio" name="q${qi}" value="${oi}" required /> <span>${esc(option)}</span></label>`).join('')}</fieldset>`).join('')}<button class="gold-btn" type="submit">أرسل الإجابات للتصحيح <span>←</span></button><div class="quiz-result" id="quizResult"></div></form>`;
  $('#quizForm').addEventListener('submit', async (event) => { event.preventDefault(); const form = new FormData(event.currentTarget); const answers = attempt.questions.map((_, i) => Number(form.get(`q${i}`))); try { const result = await api(`/api/attempts/${attempt.attempt_id}/submit`, { method: 'POST', body: JSON.stringify({ answers }) }); $('#quizResult').textContent = `درجتك: ${result.score}% — ${result.passed ? 'اجتزت الإشارة بنجاح.' : 'أعد القراءة ثم حاول مرة أخرى.'}`; await refreshProgress(); renderCards($('#learnTracks')); } catch (error) { $('#quizResult').textContent = 'تعذر تصحيح المحاولة؛ حاول بدء تقييم جديد.'; } });
}
async function loadHealth() {
  try { const health = await api('/api/health'); $('#healthDb').textContent = `${health.database.engine.toUpperCase()} · ${health.database.journal_mode.toUpperCase()}`; $('.status-pill').innerHTML = '<i></i> NOMINAL'; }
  catch { $('#healthDb').textContent = 'UNAVAILABLE'; $('.status-pill').innerHTML = '<i class="warn"></i> DEGRADED'; }
}
function route() { const path = location.hash ? location.hash.replace('#', '') : (location.pathname === '/learn' || location.pathname === '/health' ? location.pathname : '/'); const isLearn = path.startsWith('/learn'); const isHealth = path.startsWith('/health'); document.querySelectorAll('.home-section').forEach((section) => { section.style.display = (isLearn || isHealth) ? 'none' : ''; }); $('#learnView').classList.toggle('active', isLearn); $('#healthView').classList.toggle('active', isHealth); document.querySelectorAll('[data-route]').forEach((link) => link.classList.toggle('active', link.dataset.route === (isLearn ? 'learn' : isHealth ? 'health' : 'home'))); if (isHealth) loadHealth(); window.scrollTo({ top: 0, behavior: 'smooth' }); }
$('#loginBtn').addEventListener('click', async () => { if (state.user) { await api('/api/auth/logout', { method: 'POST' }).catch(() => {}); sessionStorage.removeItem('bw_session_token'); state.user = null; state.progress = {}; $('#studentChip').textContent = 'زائر · سجّل الدخول لحفظ التقدم'; $('#loginBtn').textContent = 'دخول المتعلم'; renderCards($('#homeTracks')); renderCards($('#learnTracks')); toast('تم تسجيل الخروج.'); } else $('#loginDialog').showModal(); });
$('#loginClose').addEventListener('click', () => $('#loginDialog').close());
$('#loginForm').addEventListener('submit', async (event) => { event.preventDefault(); const form = new FormData(event.currentTarget); const mode = event.submitter?.dataset.mode || 'login'; const payload = { username: form.get('username'), password: form.get('password'), display_name: form.get('display_name') || '', invite_code: form.get('invite_code') || '' }; try { const result = await api(mode === 'register' ? '/api/auth/register' : '/api/auth/login', { method: 'POST', body: JSON.stringify(payload) }); if (result.token) { setSession(result); await refreshProgress(); renderCards($('#homeTracks')); renderCards($('#learnTracks')); $('#loginDialog').close(); toast(mode === 'register' ? 'تم إنشاء الحساب وفتح الجلسة.' : `مرحباً ${result.display_name}.`); } else { $('#loginDialog').close(); toast('تم قبول الطلب، وتحتاج الحسابات المقيدة إلى تفعيل إداري.'); } } catch (error) { $('#authError').textContent = error.status === 429 ? 'محاولات كثيرة؛ انتظر ثم أعد المحاولة.' : (error.status === 403 ? 'التسجيل يحتاج دعوة صالحة.' : 'بيانات الدخول غير صحيحة.'); } });
window.addEventListener('hashchange', route);
(async () => { try { await restoreSession(); await loadCourses(); route(); } catch (error) { console.error(error); toast('تعذّر تحميل المحتوى من الخادم.'); } })();
