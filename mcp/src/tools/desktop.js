// Universal PC MCP - Windows desktop automation tools
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { psRun, err } from '../core/util.js';

function selector(args) {
  return {
    handle: args.handle ?? null,
    pid: args.pid ?? null,
    title: args.title ?? null,
    active: args.active === true,
  };
}

async function capture(ctx, action, args, extra = {}) {
  const payload = { ...selector(args), ...extra };
  if (args.save_path) {
    payload.save_path = ctx.security.resolve(args.save_path, { write: true });
  }
  const r = await psRun('desktop.ps1', action, payload, { timeoutMs: 60000 });
  if (!r.ok) throw err(action === 'capture_window' ? 'WINDOW_NOT_FOUND' : 'CAPTURE_FAILED', r.error || 'capture failed');
  if (!r.base64) throw err('CAPTURE_FAILED', 'No image data returned');
  const artifact = await ctx.artifacts.saveBase64(r.base64, { ext: 'png', prefix: 'screenshot', kind: 'image' });
  return {
    envelope: ok({
      width: r.width,
      height: r.height,
      saved_path: r.saved_path || null,
      artifact_id: artifact.id,
      artifact_path: artifact.path,
      ...(r.handle != null ? { handle: r.handle, title: r.title } : {}),
    }),
    images: [{ mimeType: 'image/png', data: r.base64 }],
  };
}

export function register(registry, ctx) {
  if (ctx.config.gui && ctx.config.gui.enabled === false) return;
  const tools = [];
  const windowSel = {
    handle: P.integer('Window handle'), pid: P.integer('Process id'),
    title: P.string('Window title regex'), active: P.boolean('Use foreground window'),
  };

  tools.push({
    name: 'list_windows',
    group: 'desktop',
    description: 'List visible top-level windows with handle, title, pid and rect.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const r = await psRun('desktop.ps1', 'list_windows', {}, { timeoutMs: 60000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'list_windows failed');
      return ok({ count: r.count, windows: r.windows });
    },
  });

  tools.push({
    name: 'get_active_window',
    group: 'desktop',
    description: 'Get the foreground window.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const r = await psRun('desktop.ps1', 'active_window', {}, { timeoutMs: 30000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'active_window failed');
      return ok({ window: r.window, handle: r.handle });
    },
  });

  tools.push({
    name: 'focus_window',
    group: 'desktop',
    description: 'Bring a window to the foreground.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ handle: P.integer('Window handle'), pid: P.integer('Process id'), title: P.string('Window title regex') }),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'focus', selector(args), { timeoutMs: 30000 });
      if (!r.ok) throw err('WINDOW_NOT_FOUND', r.error || 'focus failed');
      return ok(r);
    },
  });

  const captureTool = (name, action, description) => ({
    name, group: 'desktop', description,
    annotations: { readOnlyHint: true },
    inputSchema: S({ handle: P.integer('Window handle'), pid: P.integer('Process id'), title: P.string('Window title regex'), save_path: P.string('Optional file path to save PNG') }),
    handler: async (args) => capture(ctx, action, args),
  });
  tools.push(captureTool('capture_screen', 'capture_screen', 'Capture the whole screen and return it as an MCP image.'));
  tools.push(captureTool('capture_window', 'capture_window', 'Capture a single window as an MCP image (PrintWindow with screen fallback).'));

  tools.push({
    name: 'inspect_ui_tree',
    group: 'desktop',
    description: 'Inspect the UI Automation tree of a window (names, control types, automation ids, rects).',
    annotations: { readOnlyHint: true },
    inputSchema: S({
      handle: P.integer('Window handle'), pid: P.integer('Process id'), title: P.string('Window title regex'), active: P.boolean('Use foreground window'),
      max_depth: P.integer('Max depth (default 6)'), max_nodes: P.integer('Max nodes (default 300)'),
    }),
    handler: async (args) => {
      const r = await psRun('uia.ps1', 'tree', { ...selector(args), max_depth: args.max_depth || 6, max_nodes: args.max_nodes || 300 }, { timeoutMs: 120000 });
      if (!r.ok) throw err('UIA_FAILED', r.error || 'UI tree failed');
      return ok({ nodes: r.nodes, tree: r.tree });
    },
  });

  const criteria = {
    automation_id: P.string('AutomationId'), name: P.string('Element name'), control_type: P.string('Control type (Button, Edit, ...)'), class_name: P.string('Class name'),
  };

  tools.push({
    name: 'click_element',
    group: 'desktop',
    description: 'Click an element via UI Automation (InvokePattern, coordinate fallback).',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...windowSel, ...criteria }, []),
    handler: async (args) => {
      const crit = { automation_id: args.automation_id, name: args.name, control_type: args.control_type, class_name: args.class_name };
      if (!crit.automation_id && !crit.name && !crit.control_type && !crit.class_name) throw err('INVALID_PARAMS', 'Provide at least one element criterion');
      const r = await psRun('uia.ps1', 'click', { ...selector(args), criteria: crit }, { timeoutMs: 60000 });
      if (!r.ok) throw err('ELEMENT_NOT_FOUND', r.error || 'click failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'click_coordinates',
    group: 'desktop',
    description: 'Click at screen coordinates (fallback when UI Automation is unavailable).',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ x: P.integer('X'), y: P.integer('Y'), button: P.string('left (default) or right'), count: P.integer('Clicks (default 1)') }, ['x', 'y']),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'click_coordinates', { x: args.x, y: args.y, button: args.button || 'left', count: args.count || 1 }, { timeoutMs: 30000 });
      if (!r.ok) throw err('CLICK_FAILED', r.error || 'click failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'double_click',
    group: 'desktop',
    description: 'Double-click at screen coordinates.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ x: P.integer('X'), y: P.integer('Y') }, ['x', 'y']),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'click_coordinates', { x: args.x, y: args.y, button: 'left', count: 2 }, { timeoutMs: 30000 });
      if (!r.ok) throw err('CLICK_FAILED', r.error || 'double click failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'right_click',
    group: 'desktop',
    description: 'Right-click at screen coordinates.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ x: P.integer('X'), y: P.integer('Y') }, ['x', 'y']),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'click_coordinates', { x: args.x, y: args.y, button: 'right', count: 1 }, { timeoutMs: 30000 });
      if (!r.ok) throw err('CLICK_FAILED', r.error || 'right click failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'move_mouse',
    group: 'desktop',
    description: 'Move the mouse cursor.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ x: P.integer('X'), y: P.integer('Y') }, ['x', 'y']),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'move_mouse', { x: args.x, y: args.y }, { timeoutMs: 30000 });
      if (!r.ok) throw err('MOVE_FAILED', r.error || 'move failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'type_text',
    group: 'desktop',
    description: 'Type text. With element criteria (automation_id/name/control_type) it sets the edit value via UI Automation; otherwise it sends keystrokes to the focused control.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({
      text: P.string('Text to type'), raw: P.boolean('Send SendKeys syntax without escaping'),
      ...windowSel, ...criteria,
    }, ['text']),
    handler: async (args) => {
      const crit = { automation_id: args.automation_id, name: args.name, control_type: args.control_type, class_name: args.class_name };
      if (crit.automation_id || crit.name || crit.control_type || crit.class_name) {
        const r = await psRun('uia.ps1', 'set_value', { ...selector(args), criteria: crit, text: String(args.text ?? '') }, { timeoutMs: 60000 });
        if (!r.ok) throw err('TYPE_FAILED', r.error || 'UI Automation set_value failed');
        return ok({ mode: 'uia', ...r });
      }
      const r = await psRun('desktop.ps1', 'type_text', { text: String(args.text ?? ''), raw: !!args.raw }, { timeoutMs: 60000 });
      if (!r.ok) throw err('TYPE_FAILED', r.error || 'type_text failed');
      return ok({ mode: 'sendkeys', ...r });
    },
  });

  tools.push({
    name: 'get_element_value',
    group: 'desktop',
    description: 'Read the ValuePattern value of a UI Automation element (e.g. an edit box).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...windowSel, ...criteria }),
    handler: async (args) => {
      const crit = { automation_id: args.automation_id, name: args.name, control_type: args.control_type, class_name: args.class_name };
      const r = await psRun('uia.ps1', 'get_value', { ...selector(args), criteria: crit }, { timeoutMs: 60000 });
      if (!r.ok) throw err('ELEMENT_NOT_FOUND', r.error || 'get_value failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'send_keys',
    group: 'desktop',
    description: 'Send a raw SendKeys sequence (e.g. ^s, {ENTER}, %{F4}).',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ keys: P.string('SendKeys sequence') }, ['keys']),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'send_keys', { keys: String(args.keys) }, { timeoutMs: 30000 });
      if (!r.ok) throw err('KEYS_FAILED', r.error || 'send_keys failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'scroll',
    group: 'desktop',
    description: 'Scroll the mouse wheel at coordinates (positive = up, negative = down, in notches).',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ x: P.integer('X'), y: P.integer('Y'), delta: P.integer('Notches (e.g. -3)') }, ['x', 'y', 'delta']),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'scroll', { x: args.x, y: args.y, delta: args.delta }, { timeoutMs: 30000 });
      if (!r.ok) throw err('SCROLL_FAILED', r.error || 'scroll failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'drag_and_drop',
    group: 'desktop',
    description: 'Drag from (x1,y1) to (x2,y2).',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ x1: P.integer('Start X'), y1: P.integer('Start Y'), x2: P.integer('End X'), y2: P.integer('End Y') }, ['x1', 'y1', 'x2', 'y2']),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'drag', { x1: args.x1, y1: args.y1, x2: args.x2, y2: args.y2 }, { timeoutMs: 30000 });
      if (!r.ok) throw err('DRAG_FAILED', r.error || 'drag failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'resize_window',
    group: 'desktop',
    description: 'Resize a window.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...windowSel, width: P.integer('Width'), height: P.integer('Height') }, ['width', 'height']),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'resize_window', { ...selector(args), width: args.width, height: args.height }, { timeoutMs: 30000 });
      if (!r.ok) throw err('WINDOW_NOT_FOUND', r.error || 'resize failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'move_window',
    group: 'desktop',
    description: 'Move a window to (x,y).',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...windowSel, x: P.integer('X'), y: P.integer('Y') }, ['x', 'y']),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'move_window', { ...selector(args), x: args.x, y: args.y }, { timeoutMs: 30000 });
      if (!r.ok) throw err('WINDOW_NOT_FOUND', r.error || 'move failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'wait_for_element',
    group: 'desktop',
    description: 'Wait until a UI Automation element appears.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...windowSel, ...criteria, timeout_ms: P.integer('Timeout (default 15000)') }),
    handler: async (args) => {
      const crit = { automation_id: args.automation_id, name: args.name, control_type: args.control_type, class_name: args.class_name };
      const r = await psRun('uia.ps1', 'wait_for_element', { ...selector(args), criteria: crit, timeout_ms: args.timeout_ms || 15000 }, { timeoutMs: (Number(args.timeout_ms) || 15000) + 30000 });
      if (!r.ok) throw err('ELEMENT_NOT_FOUND', r.error || 'element not found');
      return ok(r);
    },
  });

  tools.push({
    name: 'wait_for_window',
    group: 'desktop',
    description: 'Wait until a window matching handle/pid/title appears.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...windowSel, timeout_ms: P.integer('Timeout (default 10000)') }),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'wait_for_window', { ...selector(args), timeout_ms: args.timeout_ms || 10000 }, { timeoutMs: (Number(args.timeout_ms) || 10000) + 30000 });
      if (!r.ok) throw err('WINDOW_NOT_FOUND', r.error || 'window not found');
      return ok(r);
    },
  });

  tools.push({
    name: 'get_window_state',
    group: 'desktop',
    description: 'Window state: title, rect, minimized, visible, foreground.',
    annotations: { readOnlyHint: true },
    inputSchema: S(windowSel),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'window_state', selector(args), { timeoutMs: 30000 });
      if (!r.ok) throw err('WINDOW_NOT_FOUND', r.error || 'window not found');
      return ok(r);
    },
  });

  tools.push({
    name: 'launch_application',
    group: 'desktop',
    description: 'Launch an application or document and return its pid.',
    annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ file: P.string('Executable or document path'), args: P.array('Arguments'), cwd: P.string('Working directory') }, ['file']),
    handler: async (args) => {
      const r = await psRun('desktop.ps1', 'launch', { file: args.file, args: args.args || [], cwd: args.cwd || null }, { timeoutMs: 60000 });
      if (!r.ok) throw err('LAUNCH_FAILED', r.error || 'launch failed');
      return ok(r);
    },
  });

  registry.addAll(tools);
}