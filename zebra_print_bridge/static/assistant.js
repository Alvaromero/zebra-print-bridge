// The AI assistant of the "Not printing?" view. The conversation runs in the service, which has
// the key and the limits (assistant.py); this only shows it and sends what the person says.
import { $, api, toast } from './common.js';
import { html, setHtml } from './html.js';
import { currentLang, t } from './i18n.js';
import { view } from './settings.js';

const POLL = 1000;

let data = null;       // last /ui/api/assistant answer
let draft = '';        // what the person is writing: redrawing must not lose it
let polling = false;
let onPause = () => {};  // it finished or asks something: what it did may have changed the checks

const working = () => data?.status === 'running';

function eventRow(event, last) {
  if (event.type === 'tool') {
    return html`<div class="chat-tool">${event.ok ? '✓' : '✗'} ${t(`assistant.tool_${event.name}`)}</div>`;
  }
  if (event.type === 'error') {
    return html`<div class="chat-tool error-text">${t(`assistant.err_${event.code}`)} ${event.detail && html`<span class="mono">${event.detail}</span>`}</div>`;
  }
  const who = event.type === 'person' ? 'person' : 'ai';
  return html`<div class="chat ${who}">${event.text}</div>
    ${event.type === 'question' && last && data.status === 'asking' && html`<div class="presets">
      ${event.options.map((option) => html`<button data-answer="${option}">${option}</button>`)}</div>`}`;
}

function form() {
  if (working()) {
    return html`<div class="inline-form"><span class="muted chat-working">${t('assistant.working')}</span>
      <button data-assistant="stop">${t('assistant.stop')}</button></div>`;
  }
  const talking = ['asking', 'done', 'error'].includes(data.status);
  return html`<form id="assistant-form" class="chat-form">
    <textarea id="assistant-text" rows="2" maxlength="2000" aria-label="${t(talking ? 'assistant.reply' : 'assistant.problem')}"
      placeholder="${t(talking ? 'assistant.reply' : 'assistant.problem')}">${draft}</textarea>
    <div class="check-actions">
      <button class="primary" type="submit">${t(talking ? 'assistant.send' : 'assistant.start')}</button>
      ${data.status && html`<button type="button" data-assistant="new">${t('assistant.new')}</button>`}
    </div>
  </form>`;
}

function body() {
  if (!data.configured) {
    return html`<p class="muted">${t('assistant.not_configured')}</p>
      <div><button data-fix="settings">${t('help.do_settings')}</button></div>`;
  }
  const notes = html`<p class="muted small">${t('assistant.may_do', { labels: data.limits.print_test_label })}</p>
    <p class="muted small">${t('assistant.privacy', { host: data.host, model: data.model })}</p>`;
  const events = data.events || [];
  return html`<p class="muted">${t('assistant.help')}</p>${notes}
    ${events.length > 0 && html`<div class="chat-log" role="log" aria-live="polite">${events.map((e, i) => eventRow(e, i === events.length - 1))}</div>`}
    ${data.status === 'stopped' && html`<p class="muted">${t('assistant.stopped')}</p>`}
    ${form()}`;
}

export function renderAssistant() {
  const box = $('#help-assistant');
  box.hidden = !data?.enabled;
  if (box.hidden) return;
  const writing = document.activeElement?.id === 'assistant-text';
  setHtml(box, html`<section class="card"><h2>${t('assistant.title')}</h2><div class="card-body">${body()}</div></section>`);
  if (writing) $('#assistant-text')?.focus();
}

function update(next) {
  const changed = JSON.stringify(next) !== JSON.stringify(data);
  data = next;
  if (changed) {
    renderAssistant();
    if (data.events?.length) $('#help-assistant .chat-log')?.lastElementChild?.scrollIntoView({ block: 'nearest' });
  }
}

/** Load the conversation (it goes on in the service while the page is closed) and follow it. */
export async function loadAssistant() {
  if (polling) return;
  polling = true;
  const wasWorking = working();
  try {
    do {
      update(await api('/ui/api/assistant'));
      if (working()) await new Promise((resolve) => setTimeout(resolve, POLL));
    } while (working() && view === 'help');
  } catch (err) { toast(err.message); }
  polling = false;
  if (wasWorking && !working()) onPause();
}

export function setupAssistant(getPrinter, whenPaused) {
  onPause = whenPaused;
  const root = $('#help-assistant');
  const send = async (path, payload) => {
    try {
      update(await api(`/ui/api/assistant/${path}`, payload));
      loadAssistant();
      return true;
    } catch (err) { toast(err.message); return false; }
  };
  root.addEventListener('input', (e) => { if (e.target.id === 'assistant-text') draft = e.target.value; });
  root.addEventListener('submit', async (e) => {
    e.preventDefault();
    const text = draft.trim();
    const talking = ['asking', 'done', 'error'].includes(data.status);
    if (talking && !text) return $('#assistant-text').focus();
    const sent = await (talking ? send('answer', { text })
      : send('start', { uid: getPrinter() || '', problem: text, language: currentLang }));
    if (sent) { draft = ''; renderAssistant(); }
  });
  root.addEventListener('click', (e) => {
    const { answer, assistant } = e.target.dataset;
    if (answer) send('answer', { text: answer });
    else if (assistant === 'stop') send('stop', {});
    else if (assistant === 'new') { data = { ...data, status: null, events: [] }; draft = ''; renderAssistant(); }
  });
}
