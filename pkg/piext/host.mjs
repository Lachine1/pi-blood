// Private sidecar for explicitly trusted local Pi factories. No config,
// discovery, package installation, model calls, sessions or agent loop.
import { AsyncLocalStorage } from 'node:async_hooks';
import { realpathSync, statSync, writeSync } from 'node:fs';
import { resolve } from 'node:path';
import { createInterface } from 'node:readline';
import { pathToFileURL } from 'node:url';

const limit = 1_048_576;
const hooks = new Set();
const tools = new Map();
const commands = new Map();
const notices = new AsyncLocalStorage();
let loading = false;
let ready = false;

function check(condition, message) {
  if (!condition) throw new Error(message);
}
function record(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}
function only(value, fields, where) {
  check(record(value), `Expected an object for ${where}`);
  for (const key of Object.keys(value)) {
    check(fields.includes(key), `Unsupported ${where}.${key}`);
  }
}
function api(name, members) {
  return new Proxy(Object.freeze(members), {
    get(target, key) {
      if (typeof key === 'symbol') return undefined;
      check(Object.hasOwn(target, key), `Unsupported extension API: ${name}.${key}`);
      return target[key];
    },
  });
}
function notify(message, type = 'info') {
  check(typeof message === 'string' && ['info', 'warning', 'error'].includes(type), 'Invalid notice');
  const batch = notices.getStore();
  check(batch && batch.length < 128 && Buffer.byteLength(message) < limit, 'Notice limit exceeded');
  batch.push(message);
}
function register(registry, name, fn) {
  check(loading, 'Unsupported registration after extension load');
  check(typeof name === 'string' && /^[\w.:-]+$/.test(name), `Invalid registration name: ${name}`);
  check(typeof fn === 'function', `Missing handler for ${name}`);
  check(!registry.has(name), `Duplicate registration: ${name}`);
}

const pi = api('pi', {
  on(event, handler) {
    check(loading && event === 'tool_call', `Unsupported extension event: ${event}`);
    check(typeof handler === 'function', 'Expected tool_call handler');
    const hook = (...args) => handler(...args);
    hooks.add(hook);
    return () => { hooks.delete(hook); };
  },
  registerTool(tool) {
    only(tool, ['name', 'label', 'description', 'parameters', 'execute', 'executionMode', 'constrainedSampling'], 'registerTool');
    const { name, description, parameters, executionMode, constrainedSampling } = tool;
    register(tools, name, tool.execute);
    check(record(parameters) && typeof description === 'string', `Invalid tool definition: ${name}`);
    check(executionMode === undefined || ['sequential', 'parallel'].includes(executionMode), `Invalid executionMode: ${name}`);
    tools.set(name, { tool, schema: { name, description, parameters, executionMode, constrainedSampling } });
  },
  registerCommand(name, options) {
    only(options, ['description', 'handler'], 'registerCommand');
    register(commands, name, options.handler);
    commands.set(name, options.handler);
  },
  // Display-only notices. Queuing a turn or writing session state is not supported.
  sendMessage(message, options = {}) {
    check(!options.triggerTurn && options.deliverAs === undefined && message?.display !== false,
      'Unsupported pi.sendMessage action: only visible text notices are supported');
    notify(message.content);
  },
});

const ctx = api('ctx', {
  cwd: process.cwd(), hasUI: false, signal: undefined,
  ui: api('ctx.ui', { notify }),
});

async function load(paths) {
  check(!ready && paths.length, 'Expected explicit extension paths');
  const loaded = new Set();
  loading = true;
  try {
    for (const path of paths) {
      check(typeof path === 'string' && /\.(ts|mjs)$/.test(path) && !/^[a-z][\w+.-]*:/i.test(path),
        `Expected a local .ts or .mjs extension file: ${path}`);
      const file = realpathSync(resolve(ctx.cwd, path));
      check(statSync(file).isFile() && /\.(ts|mjs)$/.test(file), `Invalid extension file: ${path}`);
      if (loaded.has(file)) continue;
      loaded.add(file);
      const factory = (await import(pathToFileURL(file).href)).default;
      check(typeof factory === 'function', `Expected a default extension factory: ${file}`);
      await factory(pi);
    }
  } finally {
    loading = false;
  }
  ready = true;
  return { kind: 'ready', schemas: Array.from(tools.values(), entry => entry.schema), commands: [...commands.keys()] };
}

async function before(name, id, input) {
  const event = Object.freeze({ type: 'tool_call', toolName: name, toolCallId: id, input });
  const original = JSON.stringify(input);
  for (const hook of [...hooks]) {
    const result = await hook(event, ctx);
    check(JSON.stringify(input) === original, 'Unsupported tool_call input mutation');
    if (result === undefined) continue;
    only(result, ['block', 'reason'], 'tool_call result');
    check(result.block === undefined || typeof result.block === 'boolean', 'Invalid tool_call block flag');
    if (result.block) return { kind: 'block', text: result.reason || 'Blocked by extension' };
  }
  return { kind: 'allow' };
}

async function dispatch({ op, paths, name, id, args }) {
  if (op === 'open') return load(paths);
  check(ready, 'Extension host not initialized');
  if (op === 'command') {
    const handler = commands.get(name);
    check(handler, `Unknown extension command: /${name}`);
    const output = await handler(args, ctx);
    if (output !== undefined) notify(output);
    return { kind: 'command', text: notices.getStore().join('\n') };
  }
  const input = JSON.parse(args);
  check(record(input), 'Tool arguments must be an object');
  if (op === 'before') return before(name, id, input);
  check(op === 'run', `Unknown extension operation: ${op}`);
  const entry = tools.get(name);
  check(entry, `Unknown extension tool: ${name}`);
  const result = await entry.tool.execute(id, input, undefined, undefined, ctx);
  only(result, ['content', 'details', 'isError'], 'tool result');
  const { content, details, isError = false } = result;
  check(Array.isArray(content) && typeof isError === 'boolean', `Invalid tool result: ${name}`);
  let text = '';
  for (const block of content) {
    if (block?.type === 'text' && typeof block.text === 'string') text += block.text;
    else check(block?.type === 'image' && typeof block.mimeType === 'string' && typeof block.data === 'string',
      `Unsupported tool content: ${block?.type}`);
  }
  return { kind: 'tool', text, content, details, is_error: isError };
}

// Blood owns cancellation, process groups and the wall-clock budget. The
// sidecar's descriptor 3 is private to this protocol; fd 1/2 go to /dev/null.
const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of lines) {
  let seq = 0;
  let response;
  try {
    check(Buffer.byteLength(line) < limit, 'Request exceeds frame limit');
    const request = JSON.parse(line);
    seq = request.seq;
    const batch = [];
    const result = await notices.run(batch, dispatch, request);
    response = JSON.stringify({ seq, ...result, notices: request.op === 'command' ? [] : batch });
    check(Buffer.byteLength(response) < limit, 'Reply exceeds frame limit');
  } catch (e) {
    const message = String(e?.message ?? e).slice(0, 4096).toWellFormed();
    response = JSON.stringify({ seq, kind: 'error', text: `Extension error: ${message}` });
  }
  const bytes = Buffer.from(response + '\n');
  let at = 0;
  while (at < bytes.length) at += writeSync(3, bytes, at, bytes.length - at);
}
process.exit(0);
