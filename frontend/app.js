/* ============================================================
   INKLING — app.js
   Cozy Literary Workspace
   ============================================================ */

'use strict';

// ── Configuration ──────────────────────────────────────────
const LOCAL_PREVIEW = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
const CLOUD_API_URL = LOCAL_PREVIEW ? '' : window.INKLING_AUTH.apiUrl;
const API_URL = CLOUD_API_URL || (LOCAL_PREVIEW ? '/generate' : '');
const STORY_FEATURES_ENABLED = Boolean(CLOUD_API_URL && window.INKLING_AUTH.storyFeaturesEnabled);
const PERSONAL_STORIES_ENABLED = STORY_FEATURES_ENABLED && window.INKLING_AUTH.personalStoriesEnabled;


// ── DOM References ──────────────────────────────────────────
const form         = document.getElementById('generator-form');
const generateBtn  = document.getElementById('generate-btn');
const btnText      = generateBtn.querySelector('.btn-text');
const newBtn       = document.getElementById('new-creation-btn');
const dailyBtn     = document.getElementById('daily-story-btn');

const nameInput    = document.getElementById('input-name');
const themeInput   = document.getElementById('input-theme');
const moodSelect   = document.getElementById('input-mood');
const toneSelect   = document.getElementById('input-tone');
const styleSelect  = document.getElementById('input-style');
const perspSelect  = document.getElementById('input-perspective');
const writingFields = [nameInput, themeInput];

// View States
const viewEmpty    = document.getElementById('view-empty');
const viewLoading  = document.getElementById('view-loading');
const viewError    = document.getElementById('view-error');
const viewResult   = document.getElementById('view-result');
const loadingText  = document.getElementById('loading-text');

// Result Elements
const resultTitle  = document.getElementById('result-title');
const resultText   = document.getElementById('result-text');
const resultMeta   = document.getElementById('result-metadata');

// Error Elements
const errorMessage = document.getElementById('error-message');
const errorHint    = document.getElementById('error-hint');
const retryBtn     = document.getElementById('retry-btn');

// Action Elements
const copyBtn       = document.getElementById('copy-btn');
const copyLabel     = copyBtn.querySelector('.action-label');
const regenerateBtn = document.getElementById('regenerate-btn');
const speakBtn      = document.getElementById('speak-btn');
const speakLabel    = speakBtn.querySelector('.action-label');
const speechStatus  = document.getElementById('speech-status');

// ── App State ──────────────────────────────────────────────
let state = {
  format: 'poem',
  length: 'short',
  loading: false,
  lastResult: null,
  utterance: null,
  audio: null,
  speechRequest: null,
  speaking: false,
};
let retry = generate;
dailyBtn.hidden = !STORY_FEATURES_ENABLED || PERSONAL_STORIES_ENABLED;

// ── View Management ─────────────────────────────────────────
function showView(viewId) {
  [viewEmpty, viewLoading, viewError, viewResult].forEach(v => {
    v.classList.remove('active');
  });
  document.getElementById(viewId).classList.add('active');
  
  // Reset scroll on right pane
  document.querySelector('.pane-right').scrollTop = 0;
}

// ── Format & Length Toggles ────────────────────────────────
function setupToggleGroup(selector, stateKey) {
  const btns = document.querySelectorAll(selector);
  btns.forEach(btn => {
    btn.addEventListener('click', () => {
      btns.forEach(b => {
        b.classList.remove('active');
        b.setAttribute('aria-pressed', 'false');
      });
      btn.classList.add('active');
      btn.setAttribute('aria-pressed', 'true');
      state[stateKey] = btn.dataset.value;
    });
  });
}
setupToggleGroup('#toggle-poem, #toggle-story', 'format');
setupToggleGroup('#toggle-short, #toggle-long', 'length');

// ── Form Submit ────────────────────────────────────────────
function checkWritingLength(field) {
  const limit = Number(field.dataset.characterLimit);
  const length = Array.from(field.value.trim()).length;
  const invalid = length > limit;
  field.setAttribute('aria-invalid', String(invalid));
  const hint = document.getElementById(field.getAttribute('aria-describedby'));
  const message = invalid ? `Use ${limit} characters or fewer (${length} entered).` : `Up to ${limit} characters.`;
  if (hint.textContent !== message) hint.textContent = message;
  return !invalid;
}

for (const field of writingFields) {
  field.addEventListener('input', () => checkWritingLength(field));
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (state.loading) return;
  await generate();
});

regenerateBtn.addEventListener('click', async () => {
  if (state.loading) return;
  await generate();
});

retryBtn.addEventListener('click', async () => {
  if (!state.loading) await retry();
});

dailyBtn.addEventListener('click', () => PERSONAL_STORIES_ENABLED ? openSchedules() : loadDailyStory());

newBtn.addEventListener('click', () => {
  if (state.loading) return;
  form.reset();
  writingFields.forEach(checkWritingLength);
  // reset toggles if needed, but keeping them as is works fine too
  state.lastResult = null;
  showView('view-empty');
  stopSpeaking();
});

// ── Core: Generate ─────────────────────────────────────────
async function generate() {
  if (state.loading) return;
  const invalidField = writingFields.find(field => !checkWritingLength(field));
  if (invalidField) {
    invalidField.focus();
    return;
  }
  retry = generate;
  const payload = {
    name:        nameInput.value.trim() || undefined,
    theme:       themeInput.value.trim() || undefined,
    mood:        moodSelect.value,
    format:      state.format,
    length:      state.length,
    tone:        toneSelect.value,
    style:       styleSelect.value,
    perspective: perspSelect.value
  };

  setLoading(true);
  stopSpeaking();

  try {
    if (!API_URL) throw new Error('The writing service hasn’t been connected to this site yet.');
    const headers = { 'Content-Type': 'application/json' };
    if (CLOUD_API_URL) {
      cloudEndpoint();
      headers.Authorization = accountAuthorization();
    }
    const res = await fetch(API_URL, {
      method: 'POST',
      headers,
      redirect: 'error',
      body: JSON.stringify(payload),
    });
    if (res.status === 401) throw new Error('Your sign-in has expired. Sign out and sign in again.');
    if (res.status === 403) throw new Error('The writing API denied access. Check the Cognito settings on its generate route.');

    let data;
    try {
      data = await res.json();
    } catch (parseErr) {
      throw new Error(`The writing service returned an unexpected response (status ${res.status}).`);
    }

    if (!res.ok || data.error) {
      throw new Error(data.error || data.message || `Server error ${res.status}`);
    }

    state.lastResult = data;
    if (PERSONAL_STORIES_ENABLED && data.source === 'manual') rememberWriting(data);
    await renderResult(data);
    setLoading(false);

  } catch (err) {
    console.error('Generation failed:', err);
    setLoading(false);
    errorMessage.textContent = err.message || 'Inkling got a little tongue-tied.';
    showView('view-error');
  }
}

function cloudEndpoint() {
  const endpoint = new URL(CLOUD_API_URL);
  if (endpoint.protocol !== 'https:' || endpoint.port || endpoint.username || endpoint.password ||
      !/^[a-z0-9]+\.execute-api\.ap-south-1\.amazonaws\.com$/.test(endpoint.hostname)) {
    throw new Error('The writing service address is invalid.');
  }
  return endpoint;
}

function accountAuthorization() {
  const token = window.getInklingAccessToken?.();
  if (!token) throw new Error('Open Account and sign in to use this feature.');
  return `Bearer ${token}`;
}

async function storyRequest(path, body, signal, method = body ? 'POST' : 'GET') {
  const headers = { Authorization: accountAuthorization() };
  if (body) headers['Content-Type'] = 'application/json';
  const response = await fetch(new URL(path, cloudEndpoint()), {
    method, headers, redirect: 'error', signal,
    body: body ? JSON.stringify(body) : undefined,
  });
  if ([401, 403].includes(response.status)) throw new Error('Sign out and sign in again to use this feature.');
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'This Inkling feature is temporarily unavailable.');
  return data;
}

async function loadDailyStory() {
  if (state.loading) return;
  retry = loadDailyStory;
  setLoading(true);
  loadingText.textContent = 'Opening the daily story…';
  stopSpeaking();
  try {
    state.lastResult = await storyRequest('/daily');
    await renderResult(state.lastResult);
  } catch (err) {
    errorMessage.textContent = err.message;
    showView('view-error');
  } finally {
    setLoading(false);
  }
}

// ── Loading State ──────────────────────────────────────────
function setLoading(on) {
  state.loading = on;
  dailyBtn.disabled = on;
  if (on) {
    generateBtn.disabled = true;
    regenerateBtn.disabled = true;
    btnText.textContent = 'Creating...';
    
    const messages = [
      'Dipping the quill...',
      'Finding the right words...',
      'Weaving your story...',
      'Summoning inspiration...'
    ];
    loadingText.textContent = messages[Math.floor(Math.random() * messages.length)];
    showView('view-loading');
  } else {
    generateBtn.disabled = false;
    regenerateBtn.disabled = Boolean(state.lastResult?.storyDate);
    btnText.textContent = 'Create';
  }
}

// ── Show Result with Typewriter ────────────────────────────
async function renderResult(data) {
  showView('view-result');
  
  // Capitalize helpers
  const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
  const actualFormat = data.format || state.format;
  const scheduleDate = data.storyDate || (data.source === 'scheduled' && new Date(data.createdAt).toLocaleDateString());
  resultMeta.textContent = scheduleDate ? `Scheduled ${actualFormat} · ${scheduleDate}` :
    [cap(data.mood || moodSelect.value), cap(actualFormat), cap(data.length || state.length)].join(' · ');
  regenerateBtn.hidden = Boolean(scheduleDate || data.fromHistory);
  
  resultTitle.textContent = data.title || 'Untitled';
  
  if (scheduleDate || data.fromHistory) resultText.textContent = data.text;
  else await typewriterReveal(resultText, data.text || '');
}

// ── Typewriter Effect ──────────────────────────────────────
function typewriterReveal(element, text) {
  return new Promise(resolve => {
    // Clear any existing typing timeout to prevent ghost characters
    if (window.typingTimeoutId) {
      clearTimeout(window.typingTimeoutId);
    }

    element.textContent = '';
    element.classList.add('typing');

    const chars = text.split('');
    let i = 0;
    const baseDelay = Math.max(12, Math.min(30, 2400 / chars.length));

    function type() {
      if (i < chars.length) {
        element.textContent += chars[i];
        i++;
        const ch = chars[i - 1];
        const pause = /[.!?\n]/.test(ch) ? baseDelay * 6 : baseDelay;
        window.typingTimeoutId = setTimeout(type, pause);
      } else {
        element.classList.remove('typing');
        window.typingTimeoutId = null;
        resolve();
      }
    }
    type();
  });
}

// ── Copy Button ────────────────────────────────────────────
copyBtn.addEventListener('click', async () => {
  if (!state.lastResult) return;
  const textToCopy = `${state.lastResult.title}\n\n${state.lastResult.text}`;

  try {
    await navigator.clipboard.writeText(textToCopy);
    copyLabel.textContent = 'Copied';
    copyBtn.classList.add('active');
    setTimeout(() => {
      copyLabel.textContent = 'Copy';
      copyBtn.classList.remove('active');
    }, 2000);
  } catch (e) {
    const ta = document.createElement('textarea');
    ta.value = textToCopy;
    ta.style.position = 'fixed';
    ta.style.opacity  = '0';
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    document.body.removeChild(ta);
    
    copyLabel.textContent = 'Copied';
    copyBtn.classList.add('active');
    setTimeout(() => {
      copyLabel.textContent = 'Copy';
      copyBtn.classList.remove('active');
    }, 2000);
  }
});

// ── Read Aloud ────────────────────────────────────────────
speakBtn.addEventListener('click', async () => {
  if (!state.lastResult) return;

  if (state.speaking) {
    stopSpeaking();
    return;
  }

  const text = `${state.lastResult.title}. ${state.lastResult.text}`;
  const request = new AbortController();
  state.speechRequest = request;
  state.speaking = true;
  speakLabel.textContent = 'Stop';
  speakBtn.classList.add('active');

  if (STORY_FEATURES_ENABLED && window.getInklingAccessToken?.() && Array.from(text).length <= 3000) {
    speechStatus.textContent = 'Preparing narration…';
    try {
      const { audioUrl } = await storyRequest('/speech', { text }, request.signal);
      if (state.speechRequest !== request) return;
      const audio = new Audio(audioUrl);
      state.audio = audio;
      audio.onended = () => finishSpeech(request);
      await audio.play();
      if (state.speechRequest === request) {
        speechStatus.textContent = '';
        audio.onerror = () => finishSpeech(request, 'Audio playback stopped. Select Listen to retry.');
      }
      return;
    } catch (error) {
      if (state.speechRequest !== request) return;
      state.audio?.pause();
      state.audio = null;
    }
  }

  if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
    finishSpeech(request, 'Narration is unavailable.');
    return;
  }
  speechStatus.textContent = STORY_FEATURES_ENABLED ? 'Using your browser voice.' : '';
  state.utterance = new SpeechSynthesisUtterance(text);
  state.utterance.rate  = 0.88;
  state.utterance.pitch = 1.05;

  state.utterance.onend = () => finishSpeech(request);
  state.utterance.onerror = () => finishSpeech(request, 'Browser narration is unavailable.');

  window.speechSynthesis.speak(state.utterance);
});

function finishSpeech(request, message = '') {
  if (state.speechRequest !== request) return;
  stopSpeaking();
  speechStatus.textContent = message;
}

function stopSpeaking() {
  const request = state.speechRequest;
  state.speechRequest = null;
  request?.abort();
  state.audio?.pause();
  state.audio = null;
  if (state.utterance) window.speechSynthesis.cancel();
  state.utterance = null;
  speechStatus.textContent = '';
  state.speaking = false;
  speakLabel.textContent = 'Listen';
  speakBtn.classList.remove('active');
}

const historyPane = document.getElementById('history-pane');
const historyBtn = document.getElementById('history-btn');
const historyList = document.getElementById('history-list');
const historyStatus = document.getElementById('history-status');
const moreHistory = document.getElementById('history-more');
const scheduleDialog = document.getElementById('schedule-dialog');
const scheduleForm = document.getElementById('schedule-form');
const scheduleStatus = document.getElementById('schedule-status');
const scheduleSlot = document.getElementById('schedule-slot');
const scheduleInputs = Object.fromEntries(['time', 'zone', 'frequency', 'weekday', 'format', 'email', 'enabled']
  .map(field => [field, document.getElementById(`schedule-${field}`)]));
const scheduleSave = document.getElementById('schedule-save');
const scheduleRemove = document.getElementById('schedule-remove');
let writingHistory = [];
let historyCursor;
let historyLoading = false;
let schedules = [];
let scheduleEmailAvailable = false;

function setHistoryVisibility(visible) {
  historyPane.hidden = !visible;
  document.querySelector('.workspace').classList.toggle('with-history', visible);
  historyBtn.setAttribute('aria-expanded', String(visible));
}

function updateAccountFeatures() {
  if (!PERSONAL_STORIES_ENABLED) return;
  const signedIn = Boolean(window.getInklingAccessToken?.());
  dailyBtn.hidden = historyBtn.hidden = !signedIn;
  setHistoryVisibility(signedIn);
  if (signedIn) {
    loadHistory();
  } else {
    if (scheduleDialog.open) scheduleDialog.close();
    historyList.replaceChildren();
    writingHistory = [];
    state.lastResult = null;
    stopSpeaking();
    showView('view-empty');
  }
}

window.addEventListener('inkling-account-change', updateAccountFeatures);
if (PERSONAL_STORIES_ENABLED) updateAccountFeatures();

historyBtn.addEventListener('click', () => {
  setHistoryVisibility(historyPane.hidden);
  if (!historyPane.hidden) loadHistory();
});
document.getElementById('history-refresh').addEventListener('click', () => loadHistory());
moreHistory.addEventListener('click', () => loadHistory(historyCursor));

async function loadHistory(cursor) {
  if (historyLoading) return;
  const session = window.getInklingAccessToken?.();
  historyLoading = true;
  moreHistory.disabled = true;
  historyStatus.textContent = 'Loading writing…';
  try {
    const path = cursor ? `/history?cursor=${encodeURIComponent(cursor)}` : '/history';
    const data = await storyRequest(path);
    if (session !== window.getInklingAccessToken?.()) return;
    const previous = cursor ? writingHistory : [];
    const seen = new Set(previous.map(item => item.id));
    writingHistory = [...previous, ...data.items.filter(item => !seen.has(item.id))];
    historyCursor = data.cursor;
    renderHistory();
  } catch (error) {
    historyStatus.textContent = error.message;
  } finally {
    historyLoading = false;
    moreHistory.disabled = false;
  }
}

function rememberWriting(item) {
  writingHistory = [item, ...writingHistory.filter(story => story.id !== item.id)];
  renderHistory();
}

function renderHistory() {
  const emailStates = {
    sent: 'SES accepted · waiting for delivery', delivered: 'Email accepted by recipient’s server',
    delayed: 'Email delayed', bounced: 'Email bounced', suppressed: 'Email suppressed by SES',
    authentication_failed: 'Mail server rejected sender authentication', rejected: 'Email rejected',
    unverified: 'Verify account email', unconfirmed: 'Email delivery unconfirmed', complaint: 'Email reported as spam',
  };
  historyStatus.textContent = writingHistory.length ? '' : 'Your new poems and stories will appear here.';
  historyList.replaceChildren();
  for (const item of writingHistory) {
    const li = document.createElement('li');
    const button = document.createElement('button');
    const label = document.createElement('span');
    const detail = document.createElement('small');
    button.type = 'button';
    label.textContent = item.title;
    detail.textContent = [new Date(item.createdAt).toLocaleDateString(), item.format,
      item.source === 'scheduled' ? 'Scheduled' : '', emailStates[item.emailStatus]].filter(Boolean).join(' · ');
    button.append(label, detail);
    button.addEventListener('click', async () => {
      if (state.loading) return;
      stopSpeaking();
      state.lastResult = { ...item, fromHistory: true };
      await renderResult(state.lastResult);
      document.querySelector('.pane-right').scrollIntoView({ block: 'nearest' });
    });
    li.append(button);
    historyList.append(li);
  }
  moreHistory.hidden = !historyCursor;
}

scheduleSlot.addEventListener('change', () => showSchedule());
scheduleInputs.frequency.addEventListener('change', showWeekday);
scheduleRemove.addEventListener('click', () => persistSchedule(true));
scheduleForm.addEventListener('submit', event => {
  event.preventDefault();
  persistSchedule(false);
});

async function openSchedules() {
  if (scheduleDialog.open) return;
  scheduleDialog.showModal();
  scheduleStatus.textContent = 'Loading schedules…';
  scheduleSlot.disabled = true;
  scheduleForm.hidden = true;
  try {
    const data = await storyRequest('/schedules');
    schedules = data.items;
    scheduleEmailAvailable = data.emailAvailable;
    renderScheduleOptions();
    scheduleForm.hidden = false;
  } catch (error) {
    scheduleStatus.textContent = error.message;
  } finally {
    scheduleSlot.disabled = false;
  }
}

function renderScheduleOptions(selected = 1) {
  scheduleSlot.replaceChildren();
  for (const slot of [1, 2, 3, 4, 5]) {
    const item = schedules.find(schedule => schedule.slot === slot);
    const label = item ? `${slot}. ${item.time} · ${item.format}${item.enabled ? '' : ' · Paused'}` : `${slot}. New schedule`;
    scheduleSlot.add(new Option(label, String(slot), false, slot === selected));
  }
  showSchedule();
}

function showWeekday() {
  document.getElementById('schedule-weekday-field').hidden = scheduleInputs.frequency.value !== 'weekly';
}

function showSchedule() {
  const item = schedules.find(schedule => schedule.slot === Number(scheduleSlot.value));
  scheduleInputs.time.value = item?.time || '07:00';
  scheduleInputs.zone.value = item?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata';
  scheduleInputs.frequency.value = item?.frequency || 'daily';
  scheduleInputs.weekday.value = item?.weekday ?? 0;
  scheduleInputs.format.value = item?.format || 'poem';
  scheduleInputs.email.checked = item?.email ?? false;
  scheduleInputs.email.disabled = !scheduleEmailAvailable;
  scheduleInputs.enabled.checked = item?.enabled ?? true;
  scheduleRemove.disabled = !item;
  showWeekday();
  scheduleStatus.textContent = item?.nextRunAt ? `Next run ${new Date(item.nextRunAt * 1000).toLocaleString()}` :
    (scheduleEmailAvailable ? '' : 'Email becomes available once Inkling’s sender is configured.');
}

async function persistSchedule(remove) {
  if (scheduleSave.disabled) return;
  const slot = Number(scheduleSlot.value);
  const settings = remove ? { remove: true } : {
    time: scheduleInputs.time.value, timezone: scheduleInputs.zone.value.trim(),
    frequency: scheduleInputs.frequency.value, weekday: Number(scheduleInputs.weekday.value),
    format: scheduleInputs.format.value, email: scheduleInputs.email.checked && scheduleEmailAvailable,
    enabled: scheduleInputs.enabled.checked,
  };
  scheduleSave.disabled = scheduleRemove.disabled = scheduleSlot.disabled = true;
  scheduleStatus.textContent = 'Saving…';
  try {
    const { item } = await storyRequest(`/schedules/${slot}`, settings, undefined, 'PUT');
    schedules = schedules.filter(schedule => schedule.slot !== slot);
    if (item) schedules.push(item);
    renderScheduleOptions(slot);
    if (!item?.nextRunAt) scheduleStatus.textContent = remove ? 'Schedule removed.' : 'Schedule saved.';
  } catch (error) {
    scheduleStatus.textContent = error.message;
  } finally {
    scheduleSave.disabled = scheduleSlot.disabled = false;
    scheduleRemove.disabled = !schedules.some(schedule => schedule.slot === slot);
  }
}

// ── Keyboard shortcut: Ctrl/Cmd+Enter to generate ─────────
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    e.preventDefault();
    if (!state.loading) generate();
  }
});
