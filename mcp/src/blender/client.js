// Universal PC MCP - Blender MCP Pro TCP client (length-prefixed JSON frames)
import net from 'node:net';
import crypto from 'node:crypto';
import { err } from '../core/util.js';

const MAX_FRAME = 64 * 1024 * 1024;

function encodeFrame(obj) {
  const body = Buffer.from(JSON.stringify(obj), 'utf8');
  if (body.length > MAX_FRAME) throw err('BLENDER_FRAME_TOO_LARGE', `frame ${body.length} bytes exceeds ${MAX_FRAME}`);
  const head = Buffer.alloc(4);
  head.writeUInt32BE(body.length, 0);
  return Buffer.concat([head, body]);
}

class FrameReader {
  constructor(socket) {
    this.socket = socket;
    this.buffer = Buffer.alloc(0);
    this.waiting = null;
    socket.on('data', (chunk) => {
      this.buffer = Buffer.concat([this.buffer, chunk]);
      this._pump();
    });
    socket.on('close', () => this._fail(new Error('Blender closed the connection')));
    socket.on('error', (e) => this._fail(e));
  }

  _fail(error) {
    if (this.waiting) {
      const w = this.waiting;
      this.waiting = null;
      w.reject(error);
    }
  }

  _pump() {
    if (!this.waiting) return;
    if (this.buffer.length < 4) return;
    const len = this.buffer.readUInt32BE(0);
    if (len > MAX_FRAME) {
      const w = this.waiting;
      this.waiting = null;
      w.reject(new Error(`Blender frame too large: ${len}`));
      return;
    }
    if (this.buffer.length < 4 + len) return;
    const body = this.buffer.subarray(4, 4 + len);
    this.buffer = this.buffer.subarray(4 + len);
    const w = this.waiting;
    this.waiting = null;
    try { w.resolve(JSON.parse(body.toString('utf8'))); } catch (e) { w.reject(new Error(`Blender returned invalid JSON: ${e.message}`)); }
  }

  read(timeoutMs) {
    return new Promise((resolve, reject) => {
      let timer = null;
      this.waiting = {
        resolve: (v) => { if (timer) clearTimeout(timer); resolve(v); },
        reject: (e) => { if (timer) clearTimeout(timer); reject(e); },
      };
      if (timeoutMs > 0) {
        timer = setTimeout(() => {
          const w = this.waiting;
          this.waiting = null;
          if (w) w.reject(err('BLENDER_TIMEOUT', `Blender did not answer within ${timeoutMs} ms`));
        }, timeoutMs);
      }
      this._pump();
    });
  }
}

export class BlenderClient {
  constructor({ host = '127.0.0.1', port = 19877, connectTimeoutMs = 4000 } = {}) {
    this.host = host;
    this.port = port;
    this.connectTimeoutMs = connectTimeoutMs;
    this.socket = null;
    this.reader = null;
    this.queue = Promise.resolve();
    this.lastError = null;
    this.calls = 0;
  }

  get connected() {
    return !!this.socket && !this.socket.destroyed;
  }

  async connect() {
    if (this.connected) return;
    await new Promise((resolve, reject) => {
      const socket = net.createConnection({ host: this.host, port: this.port });
      let settled = false;
      const timer = setTimeout(() => {
        if (settled) return;
        settled = true;
        socket.destroy();
        reject(err('BLENDER_UNAVAILABLE', `Blender MCP Pro is not answering on ${this.host}:${this.port}. Start Blender and enable the Blender MCP Pro addon server.`));
      }, this.connectTimeoutMs);
      socket.once('connect', () => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        socket.setNoDelay(true);
        this.socket = socket;
        this.reader = new FrameReader(socket);
        resolve();
      });
      socket.once('error', (e) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        socket.destroy();
        reject(err('BLENDER_UNAVAILABLE', `Cannot connect to Blender MCP Pro at ${this.host}:${this.port}: ${e.message}`));
      });
    });
  }

  close() {
    try { this.socket?.destroy(); } catch { /* ignore */ }
    this.socket = null;
    this.reader = null;
  }

  async _callOnce(tool, params, timeoutMs) {
    await this.connect();
    const id = crypto.randomBytes(8).toString('hex');
    const request = { id, tool, params: params || {} };
    this.calls++;
    this.socket.write(encodeFrame(request));
    const response = await this.reader.read(timeoutMs);
    if (!response || response.id !== id) {
      throw err('BLENDER_PROTOCOL_ERROR', `Blender response id mismatch for ${tool}`);
    }
    if (!response.ok) {
      const e = response.error || {};
      throw err('BLENDER_TOOL_ERROR', `${e.type || 'Error'}: ${e.message || 'unknown error'}`, {
        blender_type: e.type || null,
        traceback: String(e.traceback || '').slice(0, 8000),
        tool,
      });
    }
    return response.result;
  }

  call(tool, params = {}, timeoutMs = 120000) {
    const run = async () => {
      try {
        return await this._callOnce(tool, params, timeoutMs);
      } catch (e) {
        this.lastError = String(e.message || e);
        if (e.code === 'BLENDER_TIMEOUT') {
          this.close();
          throw e;
        }
        if (e.code === 'BLENDER_UNAVAILABLE' || e.code === 'BLENDER_PROTOCOL_ERROR') {
          this.close();
          try { return await this._callOnce(tool, params, timeoutMs); } catch (e2) { this.lastError = String(e2.message || e2); throw e2; }
        }
        throw e;
      }
    };
    const p = this.queue.then(run, run);
    this.queue = p.catch(() => {});
    return p;
  }

  async status() {
    const out = { connected: false, host: this.host, port: this.port };
    try {
      const info = await this.call('get_blender_info', {}, 15000);
      const scene = await this.call('get_scene_info', {}, 15000);
      return { ...out, connected: true, info, scene, calls: this.calls };
    } catch (e) {
      return { ...out, connected: false, error: String(e.message || e), calls: this.calls };
    }
  }
}