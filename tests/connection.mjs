import assert from 'node:assert/strict';
import {ConnectionStatus} from '../web/connection.js';

let now = 0, rendered;
const status = new ConnectionStatus({now: () => now, render: (live, text) => rendered = {live, text}});
assert.equal(status.check(), false);
status.seen();
assert.equal(rendered.live, true);
now = 44000;
assert.equal(status.check(), true);
now = 45000;
assert.equal(status.check(), false);
assert.match(rendered.text, /stale/);
// A foregrounded phone must invalidate the cached connected label immediately.
now = 3600000;
assert.equal(status.check(), false);
status.seen();
assert.equal(status.check(), true);
status.lost();
assert.equal(status.check(), false);
status.seen();
assert.equal(status.check(), true);
console.log('Connection status: idle heartbeat, silent outage, resume, disconnect and reconnect passed.');
