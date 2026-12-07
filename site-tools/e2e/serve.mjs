import { readFile, realpath, stat } from 'node:fs/promises';
import { createServer } from 'node:http';
import { extname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const site = fileURLToPath(new URL('../../site/', import.meta.url));
const types = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.woff2': 'font/woff2',
  '.txt': 'text/plain; charset=utf-8',
  '.xml': 'application/xml',
};

export async function createSiteHandler() {
  const root = await realpath(site);
  const inside = path => path === root || path.startsWith(root + sep);

  async function findFile(target) {
    try {
      const pathname = decodeURIComponent(target.split('?')[0]);
      if (!pathname.startsWith('/') || pathname.includes('\\') || pathname.includes('\0')) return;

      const path = resolve(root, '.' + pathname);
      if (!inside(path)) return;
      let file = await realpath(path);
      if (!inside(file)) return;
      const info = await stat(file);
      if (info.isFile()) return file;
      if (info.isDirectory()) {
        file = await realpath(join(file, 'index.html'));
        if (inside(file) && (await stat(file)).isFile()) return file;
      }
    } catch {
      // Bad escapes, missing files, and unreadable paths all get the site's 404 page.
    }
  }

  const errorPage = await findFile('/404.html');
  if (!errorPage) throw new Error('site/404.html is missing');
  const notFound = await readFile(errorPage);

  return async (method, target) => {
    if (method !== 'GET' && method !== 'HEAD') {
      return { status: 405, headers: { Allow: 'GET, HEAD' } };
    }
    try {
      const file = await findFile(target);
      const body = file ? await readFile(file) : notFound;
      const type = file ? types[extname(file).toLowerCase()] : types['.html'];
      return {
        status: file ? 200 : 404,
        headers: {
          'Content-Type': type ?? 'application/octet-stream',
          'Content-Length': body.length,
        },
        body: method === 'HEAD' ? undefined : body,
      };
    } catch {
      return { status: 500 };
    }
  };
}

export async function start(port = 0) {
  const respond = await createSiteHandler();
  const server = createServer(async (req, res) => {
    const { status, headers, body } = await respond(req.method, req.url);
    res.writeHead(status, headers).end(body);
  });

  await new Promise((ready, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', () => {
      server.off('error', reject);
      ready();
    });
  });
  return {
    url: `http://127.0.0.1:${server.address().port}`,
    close: () => new Promise((ready, reject) => {
      server.close(error => error ? reject(error) : ready());
    }),
  };
}
