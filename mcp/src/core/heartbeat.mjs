// The task directory already exists. Only heartbeat publication may retry:
// never repeat the task action that produced the snapshot.
import fs from 'node:fs';
import path from 'node:path';
import { randomUUID } from 'node:crypto';

const retryDelays = [10, 20]; // milliseconds, in the detached runner only
const sleepSync = ms => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);

export function writeHeartbeatSync(taskDir, snapshot, {
  platform = process.platform, renameSync = fs.renameSync, wait = sleepSync,
} = {}) {
  const target = path.join(taskDir, 'heartbeat.json');
  const temp = `${target}.${process.pid}.${randomUUID()}.tmp`;
  const json = JSON.stringify(snapshot, null, 2);
  const fd = fs.openSync(temp, 'wx');
  try {
    try { fs.writeFileSync(fd, json, 'utf8'); }
    finally { fs.closeSync(fd); }
    for (let retry = 0; ; retry++) {
      try { renameSync(temp, target); return; }
      catch (error) {
        if (platform !== 'win32' || retry >= retryDelays.length ||
            (error.code !== 'EPERM' && error.code !== 'EBUSY')) throw error;
        wait(retryDelays[retry]);
      }
    }
  } catch (error) {
    // Do not delete the previous heartbeat or mask the original I/O error.
    try { fs.unlinkSync(temp); } catch { /* best effort */ }
    throw error;
  }
}
