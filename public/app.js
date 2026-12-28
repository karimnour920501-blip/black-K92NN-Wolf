const state = { courses: [], activeCourse: null, activeLesson: null, learner: localStorage.getItem('bw_learner') || '' };
const $ = (s) => document.querySelector(s);
const esc = (value) => String(value).replace(/[&<>'"]/g, (c) => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', "'":'&#39;', '"':'&quot;' }[c]));
const formatTitle = (value) => esc(value).replace(/\b(PRG-\d{2})\b/g, '<bdi dir="ltr">$1</bdi>');
const formatUnits = (count) => Number(count) === 1 ? 'وحدة واحدة' : `${count} وحدات`;
const progressKey = (id) => `bw_progress_${id}`;
const getProgress = (id) => JSON.parse(localStorage.getItem(progressKey(id)) || '{}');
const setProgress = (id, lessonId, score) => { const current = getProgress(id); current[lessonId] = Math.max(current[lessonId] || 0, score); localStorage.setItem(progressKey(id), JSON.stringify(current)); };
function toast(text) { const node = $('#toast'); node.textContent = text; node.classList.add('show'); setTimeout(() => node.classList.remove('show'), 2600); }
async function loadCourses() {
  const response = await fetch('/api/courses');
  const { courses } = await response.json();
  state.courses = await Promise.all(courses.map(async (summary) => ({ ...summary, detail: await (await fetch(`/api/courses/${summary.track_id}`)).json() })));
  const count = state.courses.reduce((n, c) => n + c.lessons, 0);
  $('#lessonCount').textContent = String(count).padStart(2, '0');
  $('#healthCourses').textContent = `${state.courses.length} TRACKS`;
  renderCards($('#homeTracks'));
  renderCards($('#learnTracks'));
}
function renderCards(target) {
  if (!target) return;
  target.innerHTML = state.courses.map((course, index) => {
    const cyber = course.track_id === 'cybersecurity';
    const progress = getProgress(course.track_id); const done = Object.keys(progress).length;
    return `<article class="track-card ${cyber ? 'cyber' : ''}" data-course="${esc(course.track_id)}"><div class="track-index">0${index + 1} / ${cyber ? 'SECURITY' : 'PYTHON'}</div><div class="track-icon">${cyber ? '◈' : '⌘'}</div><h3>${esc(course.title)}</h3><p>${cyber ? 'أساسيات عملية لحماية الحسابات، البيانات، والهوية الرقمية.' : 'منطق، متغيرات، شروط، حلقات، دوال، وتصحيح أول مشروع.'}</p><div class="track-meta"><span><b>${course.lessons}</b> دروس</span><span><b>${course.modules}</b> ${formatUnits(course.modules)}</span><span><b>${done}</b> مكتمل</span></div></article>`;
  }).join('');
  target.querySelectorAll('[data-course]').forEach((card) => card.addEventListener('click', () => openCourse(card.dataset.course)));
}
function openCourse(id) {
  state.activeCourse = state.courses.find((c) => c.track_id === id);
  if (!state.activeCourse) return;
  $('#lessonWorkspace').innerHTML = `<div class="learning-layout"><aside class="unit-tabs">${state.activeCourse.detail.modules.map((module, i) => `<button class="${i === 0 ? 'active' : ''}" data-module="${i}">${formatTitle(module.title)}</button>`).join('')}</aside><div><div id="lessonList"></div><div id="lessonPanel"></div></div></div>`;
  const tabs = [...document.querySelectorAll('[data-module]')];
  const showModule = (index) => { tabs.forEach((tab) => tab.classList.toggle('active', Number(tab.dataset.module) === index)); const module = state.activeCourse.detail.modules[index]; $('#lessonList').innerHTML = `<div class="lesson-tabs">${module.lessons.map((lesson, i) => `<button class="lesson-button ${i === 0 ? 'active' : ''}" data-lesson="${esc(lesson.id)}">${esc(lesson.title)}</button>`).join('')}</div>`; $('#lessonList').querySelectorAll('[data-lesson]').forEach((button) => button.addEventListener('click', () => { $('#lessonList').querySelectorAll('.lesson-button').forEach((b) => b.classList.remove('active')); button.classList.add('active'); showLesson(module.lessons.find((l) => l.id === button.dataset.lesson)); })); showLesson(module.lessons[0]); };
  tabs.forEach((tab) => tab.addEventListener('click', () => showModule(Number(tab.dataset.module))));
  showModule(0); $('#lessonWorkspace').scrollIntoView({ behavior: 'smooth', block: 'start' });
}
function showLesson(lesson) {
  state.activeLesson = lesson;
  const progress = getProgress(state.activeCourse.track_id);
  const source = lesson.body.startsWith(lesson.title) ? lesson.body.slice(lesson.title.length).trimStart() : lesson.body;
  const body = esc(source);
  const parts = body.split('\n\n');
  const lessonText = parts.map((part) => /\b(def |print|for |if |age =|numbers =|score =|try:)/.test(part) ? `<pre class="lesson-code"><code dir="ltr">${part}</code></pre>` : `<p>${part.replace(/\n/g, '<br>')}</p>`).join('');
  $('#lessonPanel').innerHTML = `<article class="lesson-panel"><div class="section-kicker">${esc(state.activeCourse.title)} / LESSON</div><h2>${esc(lesson.title)}</h2><div class="lesson-body">${lessonText}</div><div class="quiz-box"><div class="section-kicker">KNOWLEDGE CHECK / ${lesson.questions.length} ITEMS</div><h3>اختبر الإشارة التي بقيت معك.</h3><form id="quizForm">${lesson.questions.map((q, qi) => `<fieldset><legend class="quiz-q">${qi + 1}. ${esc(q.q)}</legend>${q.options.map((option, oi) => `<label class="quiz-opt"><input type="radio" name="q${qi}" value="${oi}" required /> ${esc(option)}</label>`).join('')}</fieldset>`).join('')}<button class="gold-btn" type="submit">صحّح إجاباتي <span>←</span></button><div class="quiz-result" id="quizResult">${progress[lesson.id] ? `أفضل نتيجة محفوظة: ${progress[lesson.id]}%` : 'لم تُجرَ محاولة بعد.'}</div></form></div></article>`;
  $('#quizForm').addEventListener('submit', (event) => { event.preventDefault(); const form = new FormData(event.currentTarget); const score = Math.round(lesson.questions.reduce((total, q, i) => total + (Number(form.get(`q${i}`)) === q.answer ? 1 : 0), 0) / lesson.questions.length * 100); setProgress(state.activeCourse.track_id, lesson.id, score); $('#quizResult').textContent = `درجتك: ${score}% — ${score >= state.activeCourse.pass_percent ? 'اجتزت الإشارة بنجاح.' : 'أعد القراءة ثم حاول مرة أخرى.'}`; toast(score >= state.activeCourse.pass_percent ? 'تم تسجيل تقدم جديد.' : 'التقدم محفوظ، ما زال أمامك مجال للتحسين.'); renderCards($('#learnTracks')); });
}
function route() {
  const path = location.hash.replace('#', '') || '/';
  const isLearn = path.startsWith('/learn');
  const isHealth = path.startsWith('/health');
  const isSecondary = isLearn || isHealth;
  document.querySelectorAll('.home-section').forEach((section) => { section.style.display = isSecondary ? 'none' : ''; });
  $('#learnView').classList.toggle('active', isLearn);
  $('#healthView').classList.toggle('active', isHealth);
  document.querySelectorAll('[data-route]').forEach((link) => link.classList.toggle('active', link.dataset.route === (isLearn ? 'learn' : isHealth ? 'health' : 'home')));
  if (isLearn && !state.courses.length) loadCourses();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}
$('#loginBtn').addEventListener('click', () => $('#loginDialog').showModal());
$('#loginClose').addEventListener('click', () => $('#loginDialog').close());
$('#loginForm').addEventListener('submit', (event) => { event.preventDefault(); const name = new FormData(event.currentTarget).get('name'); state.learner = name; localStorage.setItem('bw_learner', name); $('#studentChip').textContent = `${name} · تقدم محلي`; $('#loginDialog').close(); toast(`تم فتح لوحة ${name}.`); });
if (state.learner) $('#studentChip').textContent = `${state.learner} · تقدم محلي`;
window.addEventListener('hashchange', route);
loadCourses().then(route).catch((error) => { console.error(error); toast('تعذّر تحميل المحتوى من الخادم.'); });
