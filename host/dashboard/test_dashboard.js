'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const dashboard = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');

test('default dashboard keeps only the end-user controls', () => {
  for (const hidden of ['testClaudeEvent', 'testCodexEvent', 'permissionCreate', 'usb_queue_depth', 'request_id', 'ACK timeout', 'TX log']) {
    assert.equal(dashboard.includes(hidden), false, `${hidden} must stay out of the default dashboard`);
  }
  for (const mode of ['MANUAL', 'CLAUDE_CODE', 'CODEX', 'AUTO']) {
    assert.match(dashboard, new RegExp(`data-mode="${mode}"`));
  }
  assert.match(dashboard, /\$\('manualPanel'\)\.hidden=mode!=='MANUAL'/);
  assert.match(dashboard, /claudeApprovalToggle/);
  assert.match(dashboard, /codexApprovalToggle/);
  const mainDashboard = dashboard.split('<dialog id="settingsDialog"')[0];
  assert.doesNotMatch(mainDashboard, /Agent activity|Trust review required|Trust Review Required/);
  assert.match(mainDashboard, /id="permissionActivity"/);
  assert.match(mainDashboard, /id="settingsButton"/);
});

test('one status poll carries approval and notification summaries', () => {
  assert.equal((dashboard.match(/setInterval\(/g) || []).length, 1);
  assert.match(dashboard, /api\('\/api\/v1\/status'\)/);
  assert.match(dashboard, /status\.permission_notifications/);
  assert.match(dashboard, /status\.claude_interactive_approval/);
  assert.match(dashboard, /status\.codex_interactive_approval/);
  assert.doesNotMatch(dashboard, /permission-demo/);
  assert.match(dashboard, /PROJECT_NOT_INSTALLED:'Open Settings, select this project, and install or repair its Approval hook\.'/);
});

test('theme remains accessible and persistent', () => {
  assert.match(dashboard, /id="themeToggle"/);
  assert.match(dashboard, /:root\[data-theme="light"\]/);
  assert.match(dashboard, /localStorage\.setItem\('tinyPhosTheme'/);
});

test('agent configuration uses the authenticated host picker and explicit confirmations', () => {
  assert.match(dashboard, /<dialog id="settingsDialog"/);
  assert.match(dashboard, /role="tablist"/);
  assert.match(dashboard, /aria-controls="claudeSettingsPanel"/);
  assert.match(dashboard, /aria-controls="codexSettingsPanel"/);
  assert.match(dashboard, /data-settings-scope="project"/);
  assert.match(dashboard, /data-settings-scope="global"/);
  assert.match(dashboard, /api\('\/api\/v1\/agent-configuration\/project-picker','POST',\{\}\)/);
  assert.match(dashboard, /window\.confirm/);
  assert.match(dashboard, /data-agent-action="claude_code:approval:project:install"/);
  assert.match(dashboard, /data-agent-action="codex:approval:project:install"/);
  assert.match(dashboard, /data-agent-action="claude_code:lifecycle:project:repair"/);
  assert.match(dashboard, /data-agent-action="codex:lifecycle:global:uninstall"/);
  assert.match(dashboard, /Runtime registration:/);
  assert.match(dashboard, /settingsDialog\.showModal\(\)/);
  assert.match(dashboard, /settingsDialog\.addEventListener\('close'/);
  assert.match(dashboard, /ArrowLeft.*ArrowRight.*Home.*End/);
  assert.doesNotMatch(dashboard, /type="file"/);
});

test('active sessions use direct lock controls and stay hidden in MANUAL mode', () => {
  assert.match(dashboard, /id="activeSessions" hidden/);
  assert.match(dashboard, /id="focusStatus"/);
  assert.doesNotMatch(dashboard, /id="sessionFocus"|id="sessionDwell"/);
  assert.match(dashboard, /area\.hidden=mode==='MANUAL'/);
  assert.match(dashboard, /session\.locked\?'unlock':'lock'/);
  assert.match(dashboard, /session\.displayed\?' selected':''/);
  assert.match(dashboard, /aria-label/);
  assert.match(dashboard, /title=session\.locked\?'Release session lock':'Lock this session'/);
  assert.match(dashboard, /id="endedSessionCards"/);
  assert.match(dashboard, /id="clearEnded"/);
  assert.match(dashboard, /api\('\/api\/v1\/sessions\/remove','POST'/);
  assert.match(dashboard, /api\('\/api\/v1\/sessions\/clear-ended','POST'/);
  assert.match(dashboard, /api\('\/api\/v1\/session-focus','POST'/);
  assert.match(dashboard, /session\.pending_permission/);
  assert.match(dashboard, /session\.last_activity/);
  assert.match(dashboard, /sessionEyes\(session\.state\)/);
  assert.doesNotMatch(dashboard, /data-session-id/);
  assert.doesNotMatch(dashboard, /textContent=`[^`]*session\.session_id/);
});

test('session focus adds no status timer or direct device polling', () => {
  assert.equal((dashboard.match(/setInterval\(/g) || []).length, 1);
  assert.doesNotMatch(dashboard, /api\('\/api\/v1\/(?:hello|state)'\).*session/i);
  assert.match(dashboard, /setSessionFocus\(session\.locked\?null:/);
});
