import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import { countCharacters, setupChecker, verdict } from '../../site/check/check.mjs';

const checkerPage = readFileSync(new URL('../../site/check/index.html', import.meta.url), 'utf8');
const inlineLimits = checkerPage.match(/<script type="application\/json" id="lim-data">([\s\S]+?)<\/script>/)[1];
const platforms = JSON.parse(inlineLimits);

function check(platformKey, field, text) {
  const platform = platforms.find((item) => item.key === platformKey);
  return verdict(countCharacters(text), platform.rows[0].fields[field], platform)[0];
}

test('counts Unicode code points, including spaces and newlines', () => {
  assert.equal(countCharacters(''), 0);
  assert.equal(countCharacters('a b\n'), 4);
  assert.equal(countCharacters('A😀字'), 3);
  assert.equal(countCharacters('e\u0301'), 2);
});

test('accepts a 30 character Google Ads headline and rejects a 31 character headline', () => {
  const headline = 'Save on every order this month';
  assert.equal(countCharacters(headline), 30);
  assert.equal(check('google', 'headline', headline), 'ok');
  assert.equal(check('google', 'headline', headline + '!'), 'bad');
});

test('distinguishes the visible limit from the hard cap on LinkedIn', () => {
  assert.equal(check('linkedin', 'headline', ''), '');
  assert.equal(check('linkedin', 'headline', 'a'.repeat(70)), 'ok');
  assert.equal(check('linkedin', 'headline', 'a'.repeat(71)), 'warn');
  assert.equal(check('linkedin', 'headline', 'a'.repeat(200)), 'warn');
  assert.equal(check('linkedin', 'headline', 'a'.repeat(201)), 'bad');
});

test('warns above the stated Meta limit and keeps the X link budget', () => {
  assert.equal(check('meta', 'headline', 'a'.repeat(28)), 'warn');
  assert.equal(check('x', 'primary_text', 'a'.repeat(257)), 'ok');
  assert.equal(check('x', 'primary_text', 'a'.repeat(258)), 'warn');
  assert.equal(check('x', 'primary_text', 'a'.repeat(280)), 'warn');
  assert.equal(check('x', 'primary_text', 'a'.repeat(281)), 'bad');
});

test('typing updates results and clearing the field restores the prompt', () => {
  const elements = new Map();
  for (const [, id] of checkerPage.matchAll(/\bid="([^"]+)"/g)) elements.set(id, {});
  elements.get('lim-data').textContent = inlineLimits;
  for (const id of ['in-headline', 'in-body', 'in-desc']) {
    const input = elements.get(id);
    input.value = '';
    input.addEventListener = (event, handler) => { input[event] = handler; };
  }
  setupChecker({ getElementById: (id) => elements.get(id) });

  const headline = elements.get('in-headline');
  const prompt = elements.get('lim-prompt');
  const output = elements.get('lim-out');
  assert.equal(prompt.hidden, false);
  assert.equal(output.innerHTML, '');

  headline.value = 'Save on every order this month!';
  headline.input();
  assert.equal(elements.get('cnt-headline').textContent, '31 characters');
  assert.equal(prompt.hidden, true);
  assert.match(output.innerHTML, /Over the 30 character cap/);
  assert.equal([...output.innerHTML.matchAll(/<table>/g)].length, platforms.length);
  const links = [...output.innerHTML.matchAll(/href="(\/specs\/[^"]+)"/g)].map((match) => match[1]);
  assert.deepEqual(links, platforms.map((platform) => `/specs/${platform.key}/`));
  for (const href of links) {
    assert.ok(existsSync(new URL(`../../site${href}index.html`, import.meta.url)), href);
  }

  headline.value = '';
  headline.input();
  assert.equal(prompt.hidden, false);
  assert.equal(output.innerHTML, '');
});
