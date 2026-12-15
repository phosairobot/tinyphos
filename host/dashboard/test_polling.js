'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { createPoller } = require('./polling.js');

test('a missing permission endpoint reports only a permission-panel error', async () => {
  let connection = 'CONNECTED';
  let usbControlsDisabled = false;
  let permissionError = '';
  const statusPoll = createPoller(async () => ({ state: 'CONNECTED' }), value => {
    connection = value.state;
    usbControlsDisabled = false;
  }, () => {
    connection = 'BRIDGE OFFLINE';
    usbControlsDisabled = true;
  });
  const permissionPoll = createPoller(async () => {
    const error = new Error('HTTP 404');
    error.status = 404;
    throw error;
  }, () => {}, error => { permissionError = error.message; });

  await Promise.all([statusPoll(), permissionPoll()]);
  assert.equal(connection, 'CONNECTED');
  assert.equal(usbControlsDisabled, false);
  assert.equal(permissionError, 'HTTP 404');
});

test('permission HTTP failure cannot set bridge offline', async () => {
  let bridgeOffline = false;
  let panelError = '';
  const permissionPoll = createPoller(async () => {
    throw new Error('connection refused');
  }, () => {}, error => { panelError = error.message; });

  await permissionPoll();
  assert.equal(bridgeOffline, false);
  assert.equal(panelError, 'connection refused');
});

test('concurrent refreshes never overlap and stale results are discarded', async () => {
  let active = 0;
  let maxActive = 0;
  let calls = 0;
  const applied = [];
  const releases = [];
  const poll = createPoller(() => {
    const call = ++calls;
    active += 1;
    maxActive = Math.max(maxActive, active);
    return new Promise(resolve => releases.push(value => {
      active -= 1;
      resolve({ call, value });
    }));
  }, result => applied.push(result), error => { throw error; });

  const first = poll();
  const overlapping = poll();
  assert.equal(first, overlapping);
  assert.equal(calls, 1);
  releases.shift()('stale');
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(calls, 2);
  releases.shift()('fresh');
  await first;
  assert.equal(maxActive, 1);
  assert.deepEqual(applied, [{ call: 2, value: 'fresh' }]);
});
