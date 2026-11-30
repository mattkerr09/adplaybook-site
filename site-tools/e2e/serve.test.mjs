import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { createSiteHandler, start } from './serve.mjs';

// The same handler runs over HTTP and in these tests, even when binding is blocked.
const respond = await createSiteHandler();

test('serves the root and folder indexes, with or without a trailing slash', async () => {
  for (const [path, file] of [
    ['/', 'index.html'],
    ['/download', 'download/index.html'],
    ['/tools/ad-size-checker/?from=test', 'tools/ad-size-checker/index.html'],
  ]) {
    const res = await respond('GET', path);
    assert.equal(res.status, 200, path);
    assert.equal(res.headers['Content-Type'], 'text/html; charset=utf-8', path);
    assert.deepEqual(res.body, await readFile(new URL(`../../site/${file}`, import.meta.url)), path);
  }
});

test('serves the MIME types used by site assets', async () => {
  for (const [path, type] of [
    ['/starter.css', 'text/css; charset=utf-8'],
    ['/starter.js', 'text/javascript; charset=utf-8'],
    ['/check/check.mjs', 'text/javascript; charset=utf-8'],
    ['/home/samples.json', 'application/json'],
    ['/favicon.svg', 'image/svg+xml'],
    ['/og.png', 'image/png'],
    ['/fonts/dmsans-latin.woff2', 'font/woff2'],
    ['/robots.txt', 'text/plain; charset=utf-8'],
    ['/sitemap.xml', 'application/xml'],
  ]) {
    const res = await respond('GET', path);
    assert.equal(res.status, 200, path);
    assert.equal(res.headers['Content-Type'], type, path);
  }
});

test('serves a custom 404 for missing pages, directories without indexes and invalid paths', async () => {
  const page = await respond('GET', '/404.html');
  assert.equal(page.status, 200);
  assert.deepEqual(page.body, await readFile(new URL('../../site/404.html', import.meta.url)));
  for (const path of [
    '/no-such-page/', '/fonts/', '/%zz', '/%00',
    '/../README.md', '/%2e%2e/README.md', '/..%2fREADME.md', '/..%5cREADME.md',
  ]) {
    const res = await respond('GET', path);
    assert.equal(res.status, 404, path);
    assert.equal(res.headers['Content-Type'], 'text/html; charset=utf-8', path);
    assert.deepEqual(res.body, page.body, path);
  }
});

test('HEAD returns GET headers without a body and writes are refused', async () => {
  for (const path of ['/', '/no-such-page/']) {
    const get = await respond('GET', path);
    const head = await respond('HEAD', path);
    assert.equal(head.status, get.status);
    assert.deepEqual(head.headers, get.headers);
    assert.equal(head.headers['Content-Length'], get.body.length);
    assert.equal(head.body, undefined);
  }
  const post = await respond('POST', '/');
  assert.equal(post.status, 405);
  assert.equal(post.headers.Allow, 'GET, HEAD');
});

test('port zero picks a free loopback port and close stops the server', async t => {
  let server;
  try {
    server = await start(0);
  } catch (error) {
    if (error.code !== 'EPERM') throw error;
    t.skip('The sandbox blocks listening on 127.0.0.1');
    return;
  }
  t.after(server.close);
  const other = await start(0);
  try {
    assert.equal(new URL(other.url).hostname, '127.0.0.1');
    assert.notEqual(other.url, server.url);
    const res = await fetch(other.url, { headers: { Connection: 'close' } });
    assert.equal(res.status, 200);
    assert.equal(await res.text(), await readFile(new URL('../../site/index.html', import.meta.url), 'utf8'));
  } finally {
    await other.close();
  }
  await assert.rejects(fetch(other.url));
});
