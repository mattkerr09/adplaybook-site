import { readFileSync } from 'node:fs';
import { expect, test as siteTest } from './site-test.mjs';

const sitemap = readFileSync(new URL('../../site/sitemap.xml', import.meta.url), 'utf8');
const locations = [...sitemap.matchAll(/<loc>\s*([^<]+?)\s*<\/loc>/g)];
if (!locations.length) throw new Error('site/sitemap.xml has no page URLs');
const paths = new Set(locations.map(([, loc]) => {
  const { pathname, search } = new URL(loc.replaceAll('&amp;', '&'));
  return pathname + search;
}));
for (const path of ['/buy/', '/thank-you/', '/404.html']) paths.add(path);

const test = siteTest.extend({
  browserErrors: [async ({ context }, use) => {
    const errors = [];
    context.on('console', message => {
      if (message.type() === 'error') {
        const { url, lineNumber } = message.location();
        errors.push(`Console error ${url}:${lineNumber + 1} ${message.text()}`);
      }
    });
    context.on('weberror', error => errors.push(`Page error: ${error.error().message}`));
    context.on('requestfailed', request => {
      errors.push(`Failed request: ${request.method()} ${request.url()} ${request.failure()?.errorText}`);
    });
    context.on('response', response => {
      if (response.status() >= 400) errors.push(`HTTP ${response.status()} ${response.url()}`);
    });
    await use();
    expect.soft(errors, 'The browser must load and use the page without errors').toEqual([]);
  }, { auto: true }],
});

async function openPage(page, path) {
  const response = await page.goto(path);
  expect(response?.status(), `Expected the page at ${path} to be served`).toBe(200);
  await page.locator('main').waitFor();
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
}

function readLayout(reducedMotion) {
  const root = document.documentElement;
  const shown = element => element.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
  const onPage = rect => rect.width > 0 && rect.height > 0 && rect.right > 0 &&
    rect.left < root.clientWidth && rect.bottom > 0;
  const describe = element => element.tagName.toLowerCase() +
    (element.id ? '#' + element.id : [...element.classList].map(name => '.' + name).join(''));
  const describeControl = element => `${describe(element)} "${element.textContent.trim().replace(/\s+/g, ' ').slice(0, 55)}"`;
  const smallText = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const element = node.parentElement;
    const text = node.data.trim().replace(/\s+/g, ' ');
    if (!text || element.closest('script, style, noscript, svg')) continue;
    const style = getComputedStyle(element);
    const size = Number.parseFloat(style.fontSize);
    if (size >= 14 || !shown(style.display === 'contents' ? element.parentElement : element)) continue;
    range.selectNodeContents(node);
    if ([...range.getClientRects()].some(onPage)) {
      smallText.push(`${size}px ${describe(element)} "${text.slice(0, 70)}"`);
    }
  }

  const controls = [...document.querySelectorAll('a[href], button, summary, [role="link"], [role="button"]')]
    .filter(shown)
    .map(element => ({ element, boxes: [...element.getClientRects()].filter(onPage) }))
    .filter(({ boxes }) => boxes.length);
  const overlaps = [];
  for (const [index, a] of controls.entries()) {
    for (const b of controls.slice(index + 1)) {
      const intersect = a.boxes.some(x => b.boxes.some(y => (
        x.left < y.right && x.right > y.left && x.top < y.bottom && x.bottom > y.top
      )));
      if (intersect) overlaps.push(`${describeControl(a.element)} overlaps ${describeControl(b.element)}`);
    }
  }

  const motion = [];
  if (reducedMotion) {
    for (const element of document.querySelectorAll('*')) {
      for (const pseudo of [null, '::before', '::after']) {
        const style = getComputedStyle(element, pseudo);
        for (const property of ['animationDuration', 'transitionDuration']) {
          for (const time of style[property].split(',').map(value => value.trim())) {
            const ms = Number.parseFloat(time) * (time.endsWith('ms') ? 1 : 1000);
            if (ms > 10) motion.push(`${describe(element)}${pseudo ?? ''} ${property} ${time}`);
          }
        }
      }
    }
  }
  return { scrollWidth: root.scrollWidth, clientWidth: root.clientWidth, smallText, overlaps, motion };
}

function checkEmpty(issues, message) {
  expect.soft(issues.slice(0, 10), `${message}. Found ${issues.length}. Showing up to 10.`).toEqual([]);
}

function keyboardProbe() {
  const sentinel = document.createElement('span');
  sentinel.tabIndex = 0;
  Object.assign(sentinel.style, {
    position: 'fixed', top: '0', left: '0', width: '1px', height: '1px', opacity: '0', pointerEvents: 'none',
  });
  document.body.append(sentinel);

  const baseline = new WeakMap();
  const ids = new WeakMap();
  let nextId = 0;
  const outline = style => [style.outlineWidth, style.outlineStyle, style.outlineColor, style.outlineOffset].join(' ');
  for (const element of document.querySelectorAll('*')) {
    const style = getComputedStyle(element);
    baseline.set(element, { outline: outline(style), shadow: style.boxShadow });
  }

  function inView(target, focused) {
    if (!target.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false;
    return [...target.getClientRects()].some(rect => {
      const left = Math.max(0, rect.left);
      const right = Math.min(document.documentElement.clientWidth, rect.right);
      const top = Math.max(0, rect.top);
      const bottom = Math.min(document.documentElement.clientHeight, rect.bottom);
      if (left >= right || top >= bottom) return false;
      return [0.25, 0.5, 0.75].some(point => {
        const hit = document.elementFromPoint((left + right) / 2, top + point * (bottom - top));
        return target.contains(hit) || focused.contains(hit);
      });
    });
  }

  const transparent = /\btransparent\b|rgba\([^)]*,\s*0(?:\.0+)?\)/;
  function hasFocusMark(target) {
    const before = baseline.get(target);
    const style = getComputedStyle(target);
    const ring = !['none', 'hidden'].includes(style.outlineStyle) &&
      Number.parseFloat(style.outlineWidth) > 0 && !transparent.test(style.outlineColor);
    const shadow = style.boxShadow.split(/,(?![^()]*\))/).some(part => (
      !transparent.test(part) &&
      part.match(/-?[\d.]+px/g)?.some(length => Number.parseFloat(length) !== 0)
    ));
    return (ring && outline(style) !== before?.outline) || (shadow && style.boxShadow !== before?.shadow);
  }

  return () => {
    const element = document.activeElement;
    if (!document.hasFocus() || !element || element === document.body || element === document.documentElement) {
      return { problem: 'Focus left the page controls before the end of the tab order' };
    }
    if (element === sentinel) return { done: true };
    if (!ids.has(element)) ids.set(element, ++nextId);
    const name = element.tagName.toLowerCase() + (element.id ? '#' + element.id : '') +
      ` "${(element.getAttribute('aria-label') || element.textContent).trim().replace(/\s+/g, ' ').slice(0, 55)}"`;
    // A styled label can show focus for a visually hidden control such as the file input.
    const targets = [element, ...Array.from(element.labels ?? []).flatMap(label => [label, ...label.querySelectorAll('*')])];
    const visible = targets.filter(target => inView(target, element));
    const problem = !visible.length ? `${name} is outside the viewport or covered` :
      !visible.some(hasFocusMark) ? `${name} has no visible focus outline or box shadow` : null;
    return { id: ids.get(element), name, problem };
  };
}

for (const path of paths) {
  test(`${path} layout, text size and browser errors`, async ({ page }, testInfo) => {
    await openPage(page, path);
    const reduced = testInfo.project.use.reducedMotion === 'reduce';
    const layout = await page.evaluate(readLayout, reduced);
    expect.soft(layout.scrollWidth, `Page width ${layout.scrollWidth}px exceeds the viewport at ${layout.clientWidth}px`)
      .toBeLessThanOrEqual(layout.clientWidth);
    checkEmpty(layout.smallText, 'Rendered body text below 14 px');
    checkEmpty(layout.overlaps, 'Overlapping links or buttons');
    if (reduced) {
      expect(await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches)).toBe(true);
      checkEmpty(layout.motion, 'Animations or transitions longer than 0.01 seconds');
    }
  });

  test(`${path} first Tab reaches the skip link and Enter focuses main`, async ({ page }) => {
    await openPage(page, path);
    await page.keyboard.press('Tab');
    await expect(page.locator('a[href="#main"]'), 'The skip link must take the first Tab').toBeFocused();
    await page.keyboard.press('Enter');
    const main = page.locator('main');
    await expect.poll(() => main.evaluate(element => element.contains(document.activeElement)), {
      message: 'Enter on the skip link must move focus into main',
    }).toBe(true);
  });

  test(`${path} Tab reaches the end with visible focus and no trap`, async ({ page }) => {
    await openPage(page, path);
    const probe = await page.evaluateHandle(keyboardProbe);
    const seen = new Set();

    for (let step = 1; step <= 200; step++) {
      await page.keyboard.press('Tab');
      let focus;
      await expect.poll(async () => {
        focus = await probe.evaluate(read => read());
        return focus.problem ?? null;
      }, { timeout: 2000, message: `Tab ${step} must keep focus visible inside the page` }).toBeNull();
      if (focus.done) return;
      expect(seen.has(focus.id), `Tab ${step} returned to ${focus.name}`).toBe(false);
      seen.add(focus.id);
    }
    throw new Error('The Tab key did not reach the end of the page within 200 presses');
  });
}

test('The home hero free checker link is visible and reachable by Tab', async ({ page }) => {
  await openPage(page, '/');
  const link = page.locator('.home-hero > .wrap > .home-free-check')
    .getByRole('link', { name: 'Check your ad copy, free', exact: true });
  await expect(link).toBeVisible();
  await page.keyboard.press('Tab');
  await expect(page.locator('a[href="#main"]')).toBeFocused();
  await page.keyboard.press('Enter');
  for (let step = 0; step < 10; step++) {
    await page.keyboard.press('Tab');
    if (await link.evaluate(element => element === document.activeElement)) return;
  }
  await expect(link).toBeFocused();
});

test.describe('phone menu', () => {
  test.skip(({ hasTouch }) => !hasTouch, 'The menu check runs in the two phone projects');
  for (const path of paths) {
    test(`${path} opens and Escape restores focus`, async ({ page }) => {
      await openPage(page, path);
      const menu = page.locator('summary[aria-label="Menu"]');
      const panel = page.locator('.nav-menu-panel');
      await expect(panel).toBeHidden();
      await menu.focus();
      await page.keyboard.press('Enter');
      await expect(panel).toBeVisible();
      await page.keyboard.press('Tab');
      await expect(panel.getByRole('link').first()).toBeFocused();
      await page.keyboard.press('Escape');
      await expect.soft(panel, 'Escape must close the menu').toBeHidden();
      await expect(menu, 'Escape must return focus to the menu button').toBeFocused();
    });
  }
});
