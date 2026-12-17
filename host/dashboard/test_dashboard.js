'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const dashboard = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');

test('default dashboard keeps only the end-user controls', () => {
  for (const hidden of ['testClaudeEvent', 'testCodexEvent', 'permissionCreate', 'usb_queue_depth', 'request_id', 'session_id', 'ACK timeout', 'TX log']) {
    assert.equal(dashboard.includes(hidden), false, `${hidden} must stay out of the default dashboard`);
  }
  for (const mode of ['MANUAL', 'CLAUDE_CODE', 'CODEX', 'AUTO']) {
    assert.match(dashboard, new RegExp(`data-mode="${mode}"`));
  }
  assert.match(dashboard, /\$\('manualPanel'\)\.hidden=mode!=='MANUAL'/);
  assert.match(dashboard, /claudeApprovalToggle/);
  assert.match(dashboard, /codexApprovalToggle/);
});

test('one status poll carries approval and notification summaries', () => {
  assert.equal((dashboard.match(/setInterval\(/g) || []).length, 1);
  assert.match(dashboard, /api\('\/api\/v1\/status'\)/);
  assert.match(dashboard, /status\.permission_notifications/);
  assert.match(dashboard, /status\.claude_interactive_approval/);
  assert.match(dashboard, /status\.codex_interactive_approval/);
  assert.doesNotMatch(dashboard, /permission-demo/);
});

test('theme remains accessible and persistent', () => {
  assert.match(dashboard, /id="themeToggle"/);
  assert.match(dashboard, /:root\[data-theme="light"\]/);
  assert.match(dashboard, /localStorage\.setItem\('tinyPhosTheme'/);
});

test('agent configuration uses the authenticated host picker and explicit confirmations', () => {
  assert.match(dashboard, /id="agentConfiguration"/);
  assert.match(dashboard, /api\('\/api\/v1\/agent-configuration\/project-picker','POST',\{\}\)/);
  assert.match(dashboard, /window\.confirm/);
  assert.match(dashboard, /data-agent-action="claude_code:approval:project:install"/);
  assert.match(dashboard, /data-agent-action="codex:approval:project:install"/);
  assert.doesNotMatch(dashboard, /type="file"/);
});
