import facts from './facts.json' with { type: 'json' };
import { adSizeFor, adplaybookFacts, checkAdCopyLength, videoAdLengths } from './answers.js';

const PROTOCOL_VERSIONS = ['2025-06-18', '2025-03-26', '2024-11-05'];
const serverInfo = {
  name: 'adplaybook-helper',
  title: 'AdPlaybook ad size and copy help',
  version: '1.0.0',
  websiteUrl: facts.home,
};

const tools = [
  {
    name: 'ad_size_for',
    title: 'Find the size for an ad placement',
    description: 'Looks up pixel sizes, shapes, keep-clear areas and length limits in the size checker.',
    fields: {
      platform: 'Meta, TikTok, Google or YouTube.',
      placement: 'A placement name such as FB Feed or YouTube Shorts.',
    },
    run: adSizeFor,
  },
  {
    name: 'check_ad_copy_length',
    title: 'Check the length of ad copy',
    description: 'Counts characters and checks the limits listed by the free ad copy checker.',
    fields: {
      text: 'The ad copy to count.',
      field: 'Headline, primary text or description.',
      platform: 'The ad platform, such as Meta or Google.',
    },
    run: checkAdCopyLength,
  },
  {
    name: 'adplaybook_facts',
    title: 'Get the AdPlaybook app facts',
    description: 'Explains what the app makes, what Pro costs and what computer it needs.',
    fields: {},
    run: adplaybookFacts,
  },
  {
    name: 'video_ad_lengths',
    title: 'Check video ad lengths',
    description: 'Lists the video export lengths and the placement guidance published on the site.',
    fields: {},
    run: videoAdLengths,
  },
];

const schemas = tools.map(({ name, title, description, fields }) => ({
  name,
  title,
  description,
  inputSchema: {
    type: 'object',
    properties: Object.fromEntries(Object.entries(fields).map(([key, description]) => [key, { type: 'string', description }])),
    required: Object.keys(fields),
    additionalProperties: false,
  },
  annotations: { title, readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false },
}));
const byName = new Map(tools.map((tool) => [tool.name, tool]));

function reply(body) {
  return new Response(JSON.stringify({ jsonrpc: '2.0', ...body }), {
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });
}

const rpcError = (id, code, message) => reply({ id: id ?? null, error: { code, message } });
const toolResult = (text, isError) => ({ content: [{ type: 'text', text }], isError });
const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);

function callTool(id, params) {
  const tool = byName.get(params?.name);
  if (!tool) return rpcError(id, -32602, 'Unknown tool. Use tools/list to see the choices.');

  const { fields, run } = tool;
  const args = params.arguments === undefined ? {} : params.arguments;
  const required = Object.keys(fields);
  const valid = isObject(args) && Object.keys(args).length === required.length
    && required.every((key) => Object.hasOwn(args, key) && typeof args[key] === 'string');
  if (!valid) {
    const text = required.length ? `Give these fields as text: ${required.join(', ')}.` : 'This tool takes no arguments.';
    return reply({ id, result: toolResult(text, true) });
  }

  const { text, isError } = run(args);
  return reply({ id, result: toolResult(text, isError) });
}

async function handle(request) {
  if (new URL(request.url).pathname !== '/mcp') return new Response('Page not found.', { status: 404 });
  if (request.method === 'DELETE') return new Response(null, { status: 204 });
  if (request.method !== 'POST') return new Response('POST only.', { status: 405, headers: { Allow: 'POST' } });

  let message;
  try {
    message = await request.json();
  } catch {
    return rpcError(null, -32700, 'The request body is not valid JSON.');
  }
  if (Array.isArray(message)) return rpcError(null, -32600, 'Send one JSON-RPC message per request.');
  const id = message?.id;
  const validId = id === undefined || typeof id === 'string' || Number.isFinite(id);
  if (!isObject(message) || message.jsonrpc !== '2.0' || typeof message.method !== 'string' || !validId) {
    return rpcError(validId ? id : null, -32600, 'Use JSON-RPC 2.0 for this request.');
  }
  if (id === undefined) return new Response(null, { status: 202 });

  const { method, params } = message;
  if (method === 'initialize') {
    const asked = params?.protocolVersion;
    const protocolVersion = PROTOCOL_VERSIONS.includes(asked) ? asked : PROTOCOL_VERSIONS[0];
    return reply({
      id,
      result: {
        protocolVersion,
        capabilities: { tools: { listChanged: false } },
        serverInfo,
        instructions: 'Use this read-only helper for ad sizes, copy lengths and AdPlaybook facts from the site.',
      },
    });
  }
  if (method === 'ping') return reply({ id, result: {} });
  if (method === 'tools/list') return reply({ id, result: { tools: schemas } });
  if (method === 'tools/call') return callTool(id, params);
  return rpcError(id, -32601, 'Unknown method.');
}

export default { fetch: handle };
