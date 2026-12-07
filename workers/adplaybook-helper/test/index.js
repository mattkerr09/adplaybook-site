import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { after, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import facts from '../src/facts.json' with { type: 'json' };
import platforms from '../../../site/check/limits.mjs';
import { countCharacters, verdict } from '../../../site/check/check.mjs';

const realFetch = globalThis.fetch;
let networkCalls = 0;
globalThis.fetch = () => {
  networkCalls++;
  throw new Error('The helper must not fetch.');
};
const { default: worker } = await import('../src/mcp.js');
after(() => {
  globalThis.fetch = realFetch;
  assert.equal(networkCalls, 0);
});

const endpoint = 'https://helper.example/mcp';
const request = (method, path = endpoint) => worker.fetch(new Request(path, { method }));
const send = (body) => worker.fetch(new Request(endpoint, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream' },
  body: typeof body === 'string' ? body : JSON.stringify(body),
}));
const rpc = (method, params, id = 1) => ({ jsonrpc: '2.0', method, params, id });
const contract = {
  ad_size_for: ['platform', 'placement'],
  check_ad_copy_length: ['text', 'field', 'platform'],
  adplaybook_facts: [],
  video_ad_lengths: [],
};
const site = new URL('../../../site/', import.meta.url);
const read = (path) => readFileSync(new URL(path, site), 'utf8');
const llms = read('llms.txt');
const rivals = [...llms.split('## Plan guides')[1].split('## Sections')[0].matchAll(/^- \[([^\]]+)\]/gm)]
  .map(([, name]) => name);
assert.ok(rivals.length);
const otherProducts = ['Card Lifeboat', 'Docket', 'Crisp Video', 'Outlier'];
const blocked = [...rivals, ...otherProducts];

function clean(text) {
  for (const name of blocked) assert.ok(!text.toLowerCase().includes(name.toLowerCase()), name);
  assert.doesNotMatch(text, /[—–]|revolutionary|seamless|unleash|supercharge|game-changing/i);
}

async function call(name, args, isError = false) {
  const response = await send(rpc('tools/call', { name, arguments: args }));
  assert.equal(response.status, 200);
  const { result, ...envelope } = await response.json();
  assert.deepEqual(envelope, { jsonrpc: '2.0', id: 1 });
  assert.equal(result.isError, isError);
  assert.equal(result.content.length, 1);
  const [{ type, text }] = result.content;
  assert.equal(type, 'text');
  assert.match(text, /\S/);
  clean(text);
  return text;
}

test('initializes the reference transport and works without a stored session', async () => {
  for (const [asked, expected] of [
    ['2025-06-18', '2025-06-18'], ['2025-03-26', '2025-03-26'], ['2024-11-05', '2024-11-05'],
    ['unsupported', '2025-06-18'], [undefined, '2025-06-18'],
  ]) {
    const response = await send(rpc('initialize', { protocolVersion: asked }, 'init'));
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('Content-Type'), 'application/json');
    assert.equal(response.headers.get('Cache-Control'), 'no-store');
    const { result, ...envelope } = await response.json();
    assert.deepEqual(envelope, { jsonrpc: '2.0', id: 'init' });
    assert.equal(result.protocolVersion, expected);
    assert.equal(result.serverInfo.name, 'adplaybook-helper');
    assert.equal(result.serverInfo.websiteUrl, 'https://adplaybook.app/');
    assert.deepEqual(result.capabilities, { tools: { listChanged: false } });
    clean(JSON.stringify(result));
  }
  const note = await send({ jsonrpc: '2.0', method: 'notifications/initialized' });
  assert.equal(note.status, 202);
  assert.equal(await note.text(), '');
  assert.deepEqual(await (await send(rpc('ping', undefined, 0))).json(), { jsonrpc: '2.0', id: 0, result: {} });
  assert.equal((await request('DELETE')).status, 204);
});

test('only serves the MCP path and returns JSON-RPC errors for bad messages', async () => {
  for (const method of ['GET', 'PUT', 'OPTIONS']) {
    const response = await request(method);
    assert.equal(response.status, 405);
    assert.equal(response.headers.get('Allow'), 'POST');
  }
  for (const path of ['/', '/mcp/', '/mcp/test']) {
    assert.equal((await request('GET', new URL(path, endpoint))).status, 404);
  }
  for (const [body, id, code] of [
    ['{invalid', null, -32700], ['null', null, -32600], [[], null, -32600],
    [{ jsonrpc: '1.0', method: 'ping', id: 7 }, 7, -32600],
    [rpc('ping', undefined, {}), null, -32600],
    [rpc(blocked.join(' ')), 1, -32601],
    [rpc('tools/call', { name: blocked.join(' ') }), 1, -32602],
    [rpc('tools/call', { name: 'toString' }), 1, -32602],
  ]) {
    const response = await send(body);
    assert.equal(response.status, 200);
    const { error, ...envelope } = await response.json();
    assert.deepEqual(envelope, { jsonrpc: '2.0', id });
    assert.equal(error.code, code);
    clean(error.message);
  }
});

test('lists four tools with closed input schemas and read-only hints', async () => {
  const response = await send(rpc('tools/list'));
  const { result: { tools }, ...envelope } = await response.json();
  assert.deepEqual(envelope, { jsonrpc: '2.0', id: 1 });
  assert.deepEqual(tools.map(({ name }) => name), Object.keys(contract));
  for (const { name, title, description, inputSchema, annotations } of tools) {
    const { type, properties, required, additionalProperties } = inputSchema;
    assert.equal(type, 'object');
    assert.deepEqual(Object.keys(properties), contract[name]);
    assert.deepEqual(required, contract[name]);
    assert.equal(additionalProperties, false);
    assert.ok(Object.values(properties).every((field) => field.type === 'string' && field.description));
    assert.match(description, /\S/);
    assert.deepEqual(annotations, { title, readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false });
  }
  clean(JSON.stringify(tools));
});

test('finds sizes, safe areas and source links without confusing picture and video rules', async () => {
  const shorts = await call('ad_size_for', { platform: ' YouTube Shorts ', placement: 'shorts' });
  assert.match(shorts, /YouTube Shorts · Video\n9:16 ratio\.\nAdPlaybook export size is 1080 x 1920 pixels/);
  assert.match(shorts, /15% at the top, 35% at the bottom, 4\.44% at the left and 17\.78% at the right/);
  assert.match(shorts, /lists no video length limit/);
  assert.match(shorts, /https:\/\/support\.google\.com\/google-ads\/answer\/13547298\?hl=en · Read 2026-11-21T00:18:24Z/);
  assert.match(shorts, /https:\/\/adplaybook\.app\/tools\/ad-size-checker\//);

  const feed = await call('ad_size_for', { platform: 'Instagram', placement: 'Instagram Feed' });
  assert.match(feed, /IG Feed 4:5 · Picture[\s\S]+1440 x 1800 pixels/);
  assert.match(feed, /IG Feed 1:1 · Picture[\s\S]+1440 x 1440 pixels/);
  assert.match(feed, /IG Feed · Video\nThe size checker lists no pixel size/);
  assert.match(feed, /AdPlaybook suggests keeping text and logos clear/);
  const single = await call('ad_size_for', { platform: 'Meta', placement: 'IG Feed 1:1' });
  assert.match(single, /1440 x 1440 pixels/);
  assert.doesNotMatch(single, /1440 x 1800 pixels/);

  const carousel = await call('ad_size_for', { platform: 'TikTok', placement: 'carousel 9:16' });
  assert.match(carousel, /Required size is 720 x 1280 pixels/);
  const google = await call('ad_size_for', { platform: 'Google Ads', placement: 'Performance Max 1.91:1' });
  assert.match(google, /Recommended size is 1200 x 628 pixels\.\nMinimum size is 600 x 314 pixels/);
  const bumper = await call('ad_size_for', { platform: 'YouTube', placement: 'bumper' });
  assert.match(bumper, /YouTube lists 6 seconds for bumper ads/);
});

test('unknown size choices list known placements, and bad arguments get a tool error', async () => {
  const unknown = blocked.join(' ');
  const options = await call('ad_size_for', { platform: 'TikTok', placement: unknown }, true);
  assert.match(options, /TikTok carousel 9:16/);
  assert.match(options, /TikTok In-Feed/);
  assert.doesNotMatch(options, /YouTube/);
  const all = await call('ad_size_for', { platform: unknown, placement: '' }, true);
  assert.match(all, /Meta, TikTok, Google, YouTube/);
  assert.match(all, /YouTube Shorts/);
  for (const bad of [undefined, null, false, [], {}, { platform: 'Meta', placement: 1 }]) {
    assert.match(await call('ad_size_for', bad, true), /platform, placement/);
  }
});

test('counts the same characters and checks the same limits as the free copy checker', async () => {
  for (const platform of platforms) {
    const fields = new Set(platform.rows.flatMap((row) => Object.keys(row.fields)));
    for (const field of fields) {
      const rows = platform.rows.filter((row) => Object.hasOwn(row.fields, field));
      const sizes = new Set(rows.flatMap(({ fields }) => {
        const { work, hard } = fields[field];
        return [work, work + 1, ...(hard === null ? [] : [hard, hard + 1])];
      }));
      for (const size of sizes) {
        const text = '😀'.repeat(size - 2) + 'e\u0301';
        const result = await call('check_ad_copy_length', { platform: platform.key, field, text });
        assert.match(result, new RegExp(`has ${countCharacters(text)} characters`));
        for (const row of rows) {
          const limits = row.fields[field];
          const [status, message] = verdict(countCharacters(text), limits, platform);
          assert.ok(result.includes(`${row.name}. ${status === 'ok' ? `Fits the listed limit of ${limits.work} characters.` : message}`));
          assert.ok(result.includes(`https://adplaybook.app/specs/${platform.key}/`));
          if (row.read) assert.ok(result.includes(`Read ${row.read}`));
        }
      }
    }
  }
});

test('copy tool handles missing limits, no text and bad arguments without repeating copy', async () => {
  const text = blocked.join(' ') + '\n😀';
  for (const platform of ['TikTok', 'YouTube Shorts']) {
    const unknown = await call('check_ad_copy_length', { platform, field: 'primary text', text });
    assert.ok(unknown.includes(`has ${Array.from(text).length} characters`));
    assert.match(unknown, /has no limit for this field/);
  }
  const empty = await call('check_ad_copy_length', { platform: 'Google Ads', field: 'description', text: '' });
  assert.match(empty, /has 0 characters/);
  for (const args of [null, [], {}, { platform: 'Google', field: 'headline', text: false },
    { platform: 'Google', field: text, text }, { platform: text, field: 'headline', text }]) {
    await call('check_ad_copy_length', args, true);
  }
});

test('returns the exact app requirements and the checked video guidance', async () => {
  const app = await call('adplaybook_facts', {});
  assert.ok(app.includes(facts.app.description));
  assert.ok(app.includes(facts.app.mac));
  assert.ok(app.includes(facts.app.windows));
  assert.match(app, /AdPlaybook is still in development\. The app has yet to launch\./);
  assert.match(app, /AdPlaybook Pro will cost \$39 once\./);
  assert.equal(app.split('$39').length, 2);
  assert.ok(app.includes('https://adplaybook.app/llms.txt · Read 30 November 2026'));
  assert.ok(app.endsWith('https://adplaybook.app/'));

  const lengths = await call('video_ad_lengths');
  assert.match(lengths, /6, 10, and 15 seconds/);
  assert.match(lengths, /A 6-second video fits the listed length for YouTube bumper/);
  assert.match(lengths, /10 seconds meets YouTube's length minimum for counting views/);
  assert.match(lengths, /15 seconds fits the site's guidance for YouTube awareness ads/);
  assert.match(lengths, /checker gives no confirmed placement for 10 seconds/);
  assert.match(lengths, /checker gives no confirmed placement for 15 seconds/);
  assert.match(lengths, /https:\/\/adplaybook\.app\/learn\/video-length-by-platform\/ · Read 2026-09-24/);

  for (const tool of ['adplaybook_facts', 'video_ad_lengths']) {
    for (const args of [null, [], { name: blocked.join(' ') }, '']) {
      assert.equal(await call(tool, args, true), 'This tool takes no arguments.');
    }
  }
});

test('every fact, including numbers and dates, matches its published source', () => {
  const sizeHTML = read('tools/ad-size-checker/index.html');
  const sizeData = read('tools/ad-size-checker/specs-data.js');
  const payload = sizeData.slice(sizeData.indexOf('export const adSpecs = ') + 'export const adSpecs = '.length);
  const rows = JSON.parse(payload.trim().slice(0, -1));
  const youtube = read('specs/youtube/index.html');
  const guide = read('learn/video-length-by-platform/index.html');
  const bumperLine = youtube.split('\n').find((line) => line.includes('describes bumpers as'));
  const viewLine = youtube.split('\n').find((line) => line.includes('for YouTube to add views'));
  const viewSource = youtube.split('\n').find((line) => line.includes('Google Ads video format guide</a>'));
  const awarenessLine = guide.split('\n').find((line) => line.includes('for awareness'));
  const [shorter, longer] = awarenessLine.match(/>(\d+) to (\d+)s for awareness/).slice(1).map(Number);

  assert.deepEqual(Object.keys(facts).sort(),
    ['app', 'byteUnits', 'copyPage', 'exportLengths', 'home', 'pictures', 'sizeChecker', 'videos']);
  assert.ok(llms.includes(`[Home](${facts.home})`));
  assert.ok(llms.includes(`[Ad size checker](${facts.sizeChecker.url})`));
  assert.ok(llms.includes(`[Ad copy checker](${facts.copyPage})`));
  assert.ok(sizeHTML.includes(`rel="canonical" href="${facts.sizeChecker.url}"`));
  assert.ok(sizeHTML.includes(`datetime="${facts.sizeChecker.read_time}" data-checked`));

  // Check values in place, so a matching number from another rule or a date cannot pass.
  assert.deepEqual(facts.byteUnits, rows.byteUnits);
  assert.deepEqual(facts.pictures, rows.pictures);
  assert.deepEqual(facts.videos, rows.videos);
  for (const { rules } of [...facts.pictures, ...facts.videos]) {
    for (const rule of Object.values(rules)) {
      assert.ok(rule.sources.length || rule.own === true);
      for (const { url, read_time } of rule.sources) {
        assert.match(url, /^https:\/\//);
        assert.ok(Number.isFinite(Date.parse(read_time)));
      }
    }
  }

  const { app } = facts;
  assert.deepEqual(Object.keys(app).sort(), ['description', 'mac', 'price', 'source', 'status', 'windows']);
  assert.equal(app.source.url, `${facts.home}llms.txt`);
  assert.ok(llms.split('\n').includes(`Checked ${app.source.read_time}.`));
  assert.ok(llms.split('\n').includes(`> ${app.description}`));
  const requirements = llms.split('\n').find((line) => line.includes('Apple silicon'));
  assert.ok(requirements.includes(`${app.mac} `));
  assert.ok(requirements.includes(`${app.windows} See [what you need]`));
  assert.equal(app.status, llms.includes('AdPlaybook is still in development.') ? 'AdPlaybook is still in development.' : '');
  assert.ok(llms.split('\n').some((line) => line.includes('Pro cost?') && line.endsWith(`** ${app.price}`)));

  assert.deepEqual(facts.exportLengths.map(({ seconds }) => seconds), rows.exportLengths);
  const lengthsLine = llms.split('\n').find((line) => line.includes('Video lengths are'));
  assert.deepEqual(lengthsLine.match(/\d+/g).map(Number), rows.exportLengths);
  for (const { seconds, bumper, views, awareness, ...rest } of facts.exportLengths) {
    assert.deepEqual(rest, {});
    assert.equal(Boolean(bumper), bumperLine.includes(`${seconds} seconds long`));
    assert.equal(Boolean(views), seconds >= Number(viewLine.match(/at least (\d+) seconds/)[1]));
    assert.equal(Boolean(awareness), seconds >= shorter && seconds <= longer);
    if (bumper) {
      assert.ok(bumperLine.includes(`Read ${bumper.read_time}.`));
      assert.ok(bumperLine.includes(`href="${bumper.url}"`));
    }
    if (views) {
      assert.ok(viewSource.includes(`Read ${views.read_time}.`));
      assert.ok(viewSource.includes(`href="${views.url}"`));
    }
    if (awareness) {
      assert.ok(guide.includes(`rel="canonical" href="${awareness.url}"`));
      assert.ok(guide.includes(`datetime="${awareness.read_time}" data-checked`));
    }
  }
});

test('the builder detects stale facts without rewriting the file', () => {
  const build = new URL('../scripts/build-facts.mjs', import.meta.url);
  const output = new URL('../src/facts.json', import.meta.url);
  const before = readFileSync(output, 'utf8');
  const current = spawnSync(process.execPath, [fileURLToPath(build), '--check'], { encoding: 'utf8' });
  assert.equal(current.status, 0, current.stderr);

  const stale = spawnSync(process.execPath, ['--input-type=module', '-e', `
    import fs from 'node:fs';
    import { syncBuiltinESMExports } from 'node:module';
    const { readFileSync } = fs;
    fs.readFileSync = (path, ...args) => path.href === ${JSON.stringify(output.href)}
      ? '{}' : readFileSync(path, ...args);
    syncBuiltinESMExports();
    process.argv.push('--check');
    await import(${JSON.stringify(build.href)});
  `], { encoding: 'utf8' });
  assert.equal(stale.status, 1, stale.stderr);
  assert.match(stale.stderr, /facts\.json is out of date/);
  assert.equal(readFileSync(output, 'utf8'), before);
});
