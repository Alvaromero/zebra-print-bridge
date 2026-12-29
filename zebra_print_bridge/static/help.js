// "Not printing?" view: automatic checks, a test label, and what to do about what came out.
import { refresh, state } from './app.js';
import { loadAssistant, renderAssistant, setupAssistant } from './assistant.js';
import { $, api, toast } from './common.js';
import { html, setHtml } from './html.js';
import { currentLang, t, tHtml } from './i18n.js';
import { setView, view } from './settings.js';

const MARKS = { error: '✗', warning: '!', ok: '✓', info: '·' };
// What came out of the printer -> what can be done about it from here.
const OUTCOMES = { good: [], nothing: ['resume', 'recheck'], blank: [], cut: ['calibrate'], symbols: [] };

let printerUid = null;
let result = null;      // last /troubleshoot answer
let checking = false;
let testSent = false;   // a test label went out: ask what came out
let outcome = null;     // key of OUTCOMES
let report = null;      // text of the last report

const button = (action, data = {}, primary = false) => html`
  <button class="${primary ? 'primary' : ''}" data-fix="${action}" data-origin="${data.origin || ''}">${t(`help.do_${action}`)}</button>`;

function checkText({ code, params }) {
  const bold = (value) => html`<b>${value}</b>`;
  const shown = Object.fromEntries(Object.entries(params).map(([key, value]) =>
    [key, key === 'time' ? new Date(value * 1000).toLocaleString(currentLang) : key === 'error' ? value : bold(value)]));
  return tHtml(`help.${code}`, shown);
}

function checkRow(check) {
  return html`<div class="check-row level-${check.level}">
    <span class="mark" title="${t(`help.level_${check.level}`)}">${MARKS[check.level]}</span>
    <span class="check-text">${checkText(check)}</span>
    <span class="check-actions">${check.actions.map((action) => button(action, check.params))}
      ${check.code === 'encoding' && html`<a class="button" href="#job=${check.params.job_id}" data-job="${check.params.job_id}">${t('help.see_job')}</a>`}</span>
  </div>`;
}

function checksCard() {
  const problems = result?.checks.filter((c) => c.level === 'error').length;
  return html`<section class="card">
    <h2>${t('help.checks_title')}</h2>
    <div class="card-body">
      <p class="muted">${t('help.checks_help')}</p>
      <div class="inline-form">
        <label class="field">${t('editor.printer')}
          <select id="help-printer">${state.printers.map((p) => html`<option value="${p.uid}" ${p.uid === printerUid ? 'selected' : ''}>${p.name}</option>`)}</select></label>
        <button data-fix="recheck" ${checking ? 'disabled' : ''}>${checking ? t('status.checking') : t('help.do_recheck')}</button>
      </div>
      <div id="help-checks" aria-live="polite" class="${checking ? 'busy' : ''}">
        ${result && html`<p class="${problems ? 'error-text' : 'ok-text'}"><b>${problems ? t('help.problems') : t('help.no_problems')}</b></p>
          ${result.checks.map(checkRow)}`}
      </div>
    </div>
  </section>`;
}

function testCard() {
  return html`<section class="card">
    <h2>${t('help.test_title')}</h2>
    <div class="card-body">
      <p class="muted">${t('help.test_help')}</p>
      <div>${button('test_label', {}, true)}</div>
      ${testSent && html`<h3>${t('help.what_came_out')}</h3>
        <div class="presets">${Object.keys(OUTCOMES).map((key) => html`
          <button class="${key === outcome ? 'chosen' : ''}" aria-pressed="${key === outcome}" data-outcome="${key}">${t(`help.out_${key}`)}</button>`)}</div>`}
      ${testSent && outcome && html`<div class="advice" aria-live="polite">${t(`help.advice_${outcome}`)}
        <div class="check-actions">${OUTCOMES[outcome].map((action) => button(action))}</div></div>`}
    </div>
  </section>`;
}

function reportCard() {
  return html`<section class="card">
    <h2>${t('help.report_title')}</h2>
    <div class="card-body">
      <p class="muted">${t('help.report_help')}</p>
      <div>${button('copy_report')}</div>
      ${report && html`<pre class="mono" id="help-report" tabindex="0">${report}</pre>`}
    </div>
  </section>`;
}

function renderHelp() {
  if (!state) return;
  setHtml($('#help-main'), html`${checksCard()}${testCard()}${reportCard()}`);
}

export function openHelp() {
  loadAssistant();
  return runChecks();
}

export function translateHelp() {
  renderAssistant();
  renderHelp();
}

async function runChecks() {
  if (checking || !state) return;
  checking = true;
  renderHelp();
  try {
    result = await api('/ui/api/troubleshoot', { uid: printerUid || '' });
    printerUid = result.uid;
  } catch (err) { toast(err.message); }
  checking = false;
  renderHelp();
}

const FIXES = {
  recheck: () => runChecks(),
  settings: () => setView('settings'),
  allow_origin: async (data) => {
    await api('/ui/api/settings/origin', { origin: data.origin, action: 'allow' });
    toast(t('origins.done_allow', { origin: data.origin }));
    await refresh(true);
    await runChecks();
  },
  test_label: async () => {
    await api('/ui/api/printers/test-label', { uid: printerUid });
    testSent = true;
    outcome = null;
    toast(t('printers.test_label_sent'));
    await refresh(true);
    renderHelp();
  },
  calibrate: () => command('calibrate'),
  resume: () => command('resume'),
  copy_report: async () => {
    const res = await fetch('/ui/api/report');
    const text = await res.text();
    if (!res.ok) throw new Error(text);
    report = text;
    renderHelp();
    // A slow printer can take longer than the browser allows between a click and a copy: the
    // report stays on the page, selected, to copy it by hand.
    try {
      await navigator.clipboard.writeText(text);
      toast(t('help.report_copied'));
    } catch {
      getSelection().selectAllChildren($('#help-report'));
      toast(t('help.report_manual'));
    }
  },
};

async function command(name) {
  await api('/ui/api/printers/command', { uid: printerUid, command: name });
  toast(t('help.command_sent'));
  await runChecks();
}

export function setupHelp() {
  setupAssistant(() => printerUid, runChecks);
  const root = $('#help-view');
  root.addEventListener('click', async (e) => {
    const { fix, outcome: chosen, job } = e.target.dataset;
    if (job) return setView('jobs');  // the link's #job=N selects it
    if (chosen) { outcome = chosen; return renderHelp(); }
    if (!fix) return;
    e.target.disabled = true;
    try { await FIXES[fix](e.target.dataset); } catch (err) { toast(err.message); }
    e.target.disabled = false;
  });
  root.addEventListener('change', (e) => {
    if (e.target.id !== 'help-printer') return;
    printerUid = e.target.value;
    result = null;
    testSent = false;
    outcome = null;
    runChecks();
  });
}
