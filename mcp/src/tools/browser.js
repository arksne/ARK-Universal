// Universal PC MCP - Playwright browser controller (isolated profile)
import fs from 'node:fs';
import path from 'node:path';
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { PKG_ROOT, ensureDir, err, truncateUtf8 } from '../core/util.js';

class BrowserManager {
  constructor(ctx) {
    this.ctx = ctx;
    this.context = null;
    this.pages = new Map();
    this.seq = 0;
    this.activeTabId = null;
    this.consoleLogs = [];
    this.networkLogs = [];
    this.launching = null;
  }

  profileDir() {
    const cfg = this.ctx.config.browser || {};
    const dir = cfg.userDataDir || 'state/browser-profile';
    return path.isAbsolute(dir) ? dir : path.join(PKG_ROOT, dir);
  }

  async ensure() {
    if (this.context) return this.context;
    if (this.launching) return this.launching;
    this.launching = (async () => {
      let chromium;
      try { ({ chromium } = await import('playwright')); } catch (e) {
        throw err('BROWSER_UNAVAILABLE', `Playwright is not installed: ${e.message}. Run: npm install && npx playwright install chromium`);
      }
      const dir = this.profileDir();
      await ensureDir(dir);
      try {
        this.context = await chromium.launchPersistentContext(dir, {
          headless: this.ctx.config.browser?.headless !== false,
          viewport: { width: 1280, height: 800 },
          acceptDownloads: true,
          args: ['--no-first-run', '--no-default-browser-check'],
        });
      } catch (e) {
        throw err('BROWSER_LAUNCH_FAILED', `Could not launch Chromium: ${e.message}. If browsers are missing run: npx playwright install chromium`);
      }
      this.context.on('page', (page) => this._attach(page));
      for (const page of this.context.pages()) this._attach(page);
      this.context.on('close', () => { this.context = null; this.pages.clear(); this.activeTabId = null; });
      return this.context;
    })();
    try { return await this.launching; } finally { this.launching = null; }
  }

  _attach(page) {
    for (const [id, p] of this.pages.entries()) if (p === page) return id;
    const id = `tab_${++this.seq}`;
    this.pages.set(id, page);
    this.activeTabId = id;
    page.on('console', (msg) => {
      this._push(this.consoleLogs, { tab_id: id, type: msg.type(), text: msg.text(), location: msg.location(), ts: new Date().toISOString() });
    });
    page.on('requestfailed', (req) => {
      this._push(this.networkLogs, { tab_id: id, type: 'requestfailed', method: req.method(), url: req.url(), error: req.failure()?.errorText, ts: new Date().toISOString() });
    });
    page.on('response', (res) => {
      this._push(this.networkLogs, { tab_id: id, type: 'response', method: res.request().method(), url: res.url(), status: res.status(), ts: new Date().toISOString() });
    });
    page.on('close', () => {
      this.pages.delete(id);
      if (this.activeTabId === id) this.activeTabId = [...this.pages.keys()].pop() || null;
    });
    return id;
  }

  _push(arr, item) {
    arr.push(item);
    if (arr.length > 1000) arr.splice(0, arr.length - 1000);
  }

  async page(tabId = null) {
    await this.ensure();
    if (tabId) {
      const p = this.pages.get(tabId);
      if (!p) throw err('TAB_NOT_FOUND', `Unknown tab: ${tabId}`);
      this.activeTabId = tabId;
      return p;
    }
    if (this.activeTabId && this.pages.has(this.activeTabId)) return this.pages.get(this.activeTabId);
    const pages = this.context.pages();
    if (pages.length) return pages[pages.length - 1];
    const p = await this.context.newPage();
    this._attach(p);
    return p;
  }

  async open(url = null) {
    await this.ensure();
    const page = await this.context.newPage();
    const id = this._attach(page);
    if (url) {
      await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 });
    }
    this.activeTabId = id;
    return { tab_id: id, url: page.url(), title: await page.title().catch(() => '') };
  }

  listTabs() {
    const out = [];
    for (const [id, page] of this.pages.entries()) {
      out.push({ tab_id: id, url: page.url(), active: id === this.activeTabId });
    }
    return out;
  }

  async closeTab(tabId) {
    const page = this.pages.get(tabId);
    if (!page) throw err('TAB_NOT_FOUND', `Unknown tab: ${tabId}`);
    await page.close();
    return { tab_id: tabId, closed: true };
  }

  async close() {
    if (!this.context) return { closed: false };
    try { await this.context.close(); } catch { /* ignore */ }
    this.context = null;
    this.pages.clear();
    this.activeTabId = null;
    return { closed: true };
  }
}

export function register(registry, ctx) {
  if (ctx.config.browser && ctx.config.browser.enabled === false) return;
  const bm = new BrowserManager(ctx);
  ctx.browser = bm;
  const tools = [];
  const tabParam = { tab_id: P.string('Tab id (default active tab)') };

  tools.push({
    name: 'browser_open',
    group: 'browser',
    description: 'Open a new browser tab (isolated automation profile) and optionally navigate to a URL.',
    annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ url: P.string('URL') }),
    handler: async (args) => ok(await bm.open(args.url || null)),
  });

  tools.push({
    name: 'browser_navigate',
    group: 'browser',
    description: 'Navigate the active (or given) tab to a URL.',
    annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ ...tabParam, url: P.string('URL'), wait_until: P.string('load | domcontentloaded | networkidle (default domcontentloaded)') }, ['url']),
    handler: async (args) => {
      const page = await bm.page(args.tab_id || null);
      const resp = await page.goto(args.url, { waitUntil: args.wait_until || 'domcontentloaded', timeout: 45000 });
      return ok({ tab_id: [...bm.pages.entries()].find(([, p]) => p === page)?.[0] || null, url: page.url(), title: await page.title(), status: resp ? resp.status() : null });
    },
  });

  tools.push({
    name: 'browser_list_tabs',
    group: 'browser',
    description: 'List open browser tabs.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => ok({ tabs: bm.listTabs() }),
  });

  tools.push({
    name: 'browser_close_tab',
    group: 'browser',
    description: 'Close a browser tab.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ tab_id: P.string('Tab id (default active)') }),
    handler: async (args) => {
      let id = args.tab_id;
      if (!id) {
        const page = await bm.page(null);
        id = [...bm.pages.entries()].find(([, p]) => p === page)?.[0];
      }
      if (!id) throw err('TAB_NOT_FOUND', 'No tab to close');
      return ok(await bm.closeTab(id));
    },
  });

  tools.push({
    name: 'browser_get_page',
    group: 'browser',
    description: 'Get page URL, title and visible text.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...tabParam, max_chars: P.integer('Max text chars (default 20000)') }),
    handler: async (args) => {
      const page = await bm.page(args.tab_id || null);
      const text = await page.evaluate(() => (document.body ? document.body.innerText : ''));
      const t = truncateUtf8(text, Math.min(Number(args.max_chars) || 20000, 200000));
      return ok({ url: page.url(), title: await page.title(), text: t.text, truncated: t.truncated });
    },
  });

  tools.push({
    name: 'browser_get_dom',
    group: 'browser',
    description: 'Get the DOM HTML (full page or one selector).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...tabParam, selector: P.string('Optional CSS selector'), max_chars: P.integer('Max chars (default 100000)') }),
    handler: async (args) => {
      const page = await bm.page(args.tab_id || null);
      let html;
      if (args.selector) html = await (await page.$(args.selector))?.evaluate((el) => el.outerHTML) ?? null;
      else html = await page.content();
      if (html == null) throw err('ELEMENT_NOT_FOUND', `Selector not found: ${args.selector}`);
      const t = truncateUtf8(html, Math.min(Number(args.max_chars) || 100000, 2000000));
      return ok({ url: page.url(), html: t.text, truncated: t.truncated });
    },
  });

  tools.push({
    name: 'browser_screenshot',
    group: 'browser',
    description: 'Take a screenshot of the page and return it as an MCP image.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...tabParam, full_page: P.boolean('Full page screenshot'), selector: P.string('Screenshot a single element') }),
    handler: async (args) => {
      const page = await bm.page(args.tab_id || null);
      let buf;
      if (args.selector) buf = await (await page.$(args.selector))?.screenshot() ?? null;
      else buf = await page.screenshot({ fullPage: !!args.full_page });
      if (!buf) throw err('ELEMENT_NOT_FOUND', `Selector not found: ${args.selector}`);
      const artifact = await ctx.artifacts.saveBuffer(buf, { ext: 'png', prefix: 'browser', kind: 'image' });
      return {
        envelope: ok({ url: page.url(), title: await page.title(), artifact_id: artifact.id, artifact_path: artifact.path, bytes: artifact.bytes }),
        images: [{ mimeType: 'image/png', data: buf.toString('base64') }],
      };
    },
  });

  tools.push({
    name: 'browser_click',
    group: 'browser',
    description: 'Click an element by CSS selector or visible text.',
    annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ ...tabParam, selector: P.string('CSS selector'), text: P.string('Visible text to click'), timeout_ms: P.integer('Timeout (default 15000)') }),
    handler: async (args) => {
      if (!args.selector && !args.text) throw err('INVALID_PARAMS', 'Provide selector or text');
      const page = await bm.page(args.tab_id || null);
      const target = args.selector ? page.locator(args.selector).first() : page.getByText(args.text, { exact: false }).first();
      await target.click({ timeout: Math.min(Number(args.timeout_ms) || 15000, 60000) });
      return ok({ clicked: true, selector: args.selector || null, text: args.text || null, url: page.url() });
    },
  });

  tools.push({
    name: 'browser_type',
    group: 'browser',
    description: 'Type into an input field (optionally submit with Enter).',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...tabParam, selector: P.string('CSS selector'), text: P.string('Text'), submit: P.boolean('Press Enter after typing'), delay_ms: P.integer('Delay between keystrokes') }, ['selector', 'text']),
    handler: async (args) => {
      const page = await bm.page(args.tab_id || null);
      const loc = page.locator(args.selector).first();
      await loc.fill(String(args.text), { timeout: 15000 });
      if (args.submit) await loc.press('Enter');
      return ok({ typed: true, selector: args.selector, submitted: !!args.submit });
    },
  });

  tools.push({
    name: 'browser_scroll',
    group: 'browser',
    description: 'Scroll the page by pixels (positive = down).',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...tabParam, delta_y: P.integer('Pixels (default 600)'), delta_x: P.integer('Horizontal pixels (default 0)') }),
    handler: async (args) => {
      const page = await bm.page(args.tab_id || null);
      await page.mouse.wheel(Number(args.delta_x) || 0, Number(args.delta_y) || 600);
      return ok({ scrolled: true });
    },
  });

  tools.push({
    name: 'browser_execute_js',
    group: 'browser',
    description: 'Evaluate JavaScript in the page context and return the result.',
    annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ ...tabParam, expression: P.string('JavaScript expression') }, ['expression']),
    handler: async (args) => {
      const page = await bm.page(args.tab_id || null);
      const result = await page.evaluate(String(args.expression));
      return ok({ result });
    },
  });

  tools.push({
    name: 'browser_console_logs',
    group: 'browser',
    description: 'Get captured browser console messages.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...tabParam, limit: P.integer('Max entries (default 100)') }),
    handler: async (args) => {
      let logs = bm.consoleLogs;
      if (args.tab_id) logs = logs.filter((l) => l.tab_id === args.tab_id);
      return ok({ count: Math.min(logs.length, Number(args.limit) || 100), logs: logs.slice(-(Number(args.limit) || 100)) });
    },
  });

  tools.push({
    name: 'browser_network_logs',
    group: 'browser',
    description: 'Get captured network requests/responses.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...tabParam, limit: P.integer('Max entries (default 100)') }),
    handler: async (args) => {
      let logs = bm.networkLogs;
      if (args.tab_id) logs = logs.filter((l) => l.tab_id === args.tab_id);
      return ok({ count: Math.min(logs.length, Number(args.limit) || 100), logs: logs.slice(-(Number(args.limit) || 100)) });
    },
  });

  tools.push({
    name: 'browser_download',
    group: 'browser',
    description: 'Download a URL or click a selector and save the downloaded file as an artifact.',
    annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ ...tabParam, url: P.string('URL to download'), selector: P.string('Link/button selector that triggers a download'), timeout_ms: P.integer('Timeout (default 60000)') }),
    handler: async (args) => {
      const page = await bm.page(args.tab_id || null);
      const timeout = Math.min(Number(args.timeout_ms) || 60000, 300000);
      let download;
      if (args.selector) {
        const [dl] = await Promise.all([page.waitForEvent('download', { timeout }), page.locator(args.selector).first().click()]);
        download = dl;
      } else if (args.url) {
        download = await page.waitForEvent('download', { timeout }).catch(() => null);
        if (!download) {
          const resp = await page.request.get(args.url);
          const buf = await resp.body();
          const artifact = await ctx.artifacts.saveBuffer(buf, { ext: 'bin', prefix: 'download', kind: 'file', meta: { url: args.url } });
          return ok({ artifact_id: artifact.id, path: artifact.path, bytes: artifact.bytes, source: 'http' });
        }
      } else {
        throw err('INVALID_PARAMS', 'Provide selector or url');
      }
      const suggested = download.suggestedFilename() || 'download.bin';
      const ext = path.extname(suggested).replace('.', '') || 'bin';
      const tmpFile = path.join(ctx.artifacts.dir, `dl_${Date.now()}_${suggested}`);
      await download.saveAs(tmpFile);
      const artifact = await ctx.artifacts.saveFile(tmpFile, { prefix: 'download' });
      try { fs.unlinkSync(tmpFile); } catch { /* ignore */ }
      return ok({ artifact_id: artifact.id, path: artifact.path, bytes: artifact.bytes, filename: suggested });
    },
  });

  tools.push({
    name: 'browser_wait',
    group: 'browser',
    description: 'Wait for a selector, a load state, or a fixed time.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...tabParam, selector: P.string('CSS selector to wait for'), state: P.string('load | domcontentloaded | networkidle'), timeout_ms: P.integer('Timeout (default 15000)') }),
    handler: async (args) => {
      const page = await bm.page(args.tab_id || null);
      const timeout = Math.min(Number(args.timeout_ms) || 15000, 120000);
      if (args.selector) await page.waitForSelector(args.selector, { timeout });
      else if (args.state) await page.waitForLoadState(args.state, { timeout });
      else await page.waitForTimeout(timeout);
      return ok({ waited: true, url: page.url() });
    },
  });

  tools.push({
    name: 'browser_accessibility_tree',
    group: 'browser',
    description: 'Get the accessibility tree (CDP) of the page for robust element discovery.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...tabParam, max_nodes: P.integer('Max nodes (default 400)') }),
    handler: async (args) => {
      const page = await bm.page(args.tab_id || null);
      const client = await page.context().newCDPSession(page);
      const { nodes } = await client.send('Accessibility.getFullAXTree');
      const limit = Math.min(Number(args.max_nodes) || 400, 5000);
      const flat = nodes.slice(0, limit).map((n) => ({
        role: n.role?.value,
        name: n.name?.value,
        ignored: n.ignored,
        value: n.value?.value,
        description: n.description?.value,
      }));
      await client.detach().catch(() => {});
      return ok({ count: flat.length, total: nodes.length, nodes: flat, truncated: nodes.length > limit });
    },
  });

  registry.addAll(tools);
}