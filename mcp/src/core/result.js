// Universal PC MCP - structured tool result envelope
export function envelope(partial = {}) {
  return {
    success: true,
    task_id: null,
    result: null,
    stdout: '',
    stderr: '',
    exit_code: 0,
    duration_ms: 0,
    error_code: null,
    error_message: null,
    artifacts: [],
    truncated: false,
    next_cursor: null,
    ...partial,
  };
}

export function ok(result = null, extra = {}) {
  return envelope({ success: true, result, ...extra });
}

export function fail(code, message, extra = {}) {
  return envelope({
    success: false,
    result: null,
    exit_code: extra.exit_code ?? 1,
    error_code: code,
    error_message: message,
    ...extra,
  });
}

/** Normalize whatever a handler returned into { envelope, images } */
export function normalizeHandlerResult(value) {
  if (!value || typeof value !== 'object') return { envelope: ok(value), images: [] };
  if(value.envelope && typeof value.envelope.success==='boolean' && Object.hasOwn(value.envelope,'error_code')){
    return {envelope:value.envelope,images:Array.isArray(value.images)?value.images:[]};
  }
  if (Object.prototype.hasOwnProperty.call(value, 'success') && Object.prototype.hasOwnProperty.call(value, 'error_code')) {
    const { images = [], ...env } = value;
    return { envelope: env, images };
  }
  const { images = [], ...rest } = value;
  return { envelope: ok(rest), images };
}