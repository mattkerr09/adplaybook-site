import platforms from './limits.mjs';

const fields = {
  headline: { input: 'in-headline', label: 'Headline' },
  primary_text: { input: 'in-body', label: 'Body text' },
  description: { input: 'in-desc', label: 'Description' },
};

export function countCharacters(text) {
  return Array.from(text).length;
}

export function verdict(count, limits, platform) {
  if (!count) return ['', ''];

  const cap = limits.hard ?? (platform.single_is_hard ? limits.work : null);
  if (cap !== null && count > cap) {
    return ['bad', `Over the ${cap} character cap. The platform rejects it.`];
  }
  if (count <= limits.work) return ['ok', 'Fits'];
  if (platform.x_link) return ['warn', 'Fits only without a link. A link takes 23 of the 280 characters.'];
  if (limits.hard !== null) return ['warn', `Accepted, but cut off after ${limits.work} characters.`];
  return ['warn', `Over the stated ${limits.work} characters.`];
}

function escapeHtml(text) {
  const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' };
  return text.replace(/[&<>"]/g, (character) => entities[character]);
}

function resultTable(platform, counts) {
  const rows = [];
  for (const row of platform.rows) {
    for (const [key, limits] of Object.entries(row.fields)) {
      const count = counts[key];
      if (!count) continue;

      const [status, message] = verdict(count, limits, platform);
      const limit = limits.hard !== null && limits.hard !== limits.work
        ? `${limits.work} / ${limits.hard}`
        : limits.work;
      rows.push(`<tr><th scope="row">${escapeHtml(row.name)}</th><td>${fields[key].label}</td>` +
        `<td>${count}</td><td>${limit}</td><td class="lim-${status}">${message}</td></tr>`);
    }
  }

  return `<h2><a href="/specs/${escapeHtml(platform.key)}/">${escapeHtml(platform.name)}</a></h2>
    <div class="tbl-wrap" tabindex="0" role="region" aria-label="${escapeHtml(platform.name)} results">
      <table><thead><tr><th scope="col">Placement</th><th scope="col">Field</th>
        <th scope="col">Yours</th><th scope="col">Limit</th><th scope="col">Result</th></tr></thead>
        <tbody>${rows.join('')}</tbody>
      </table>
    </div>`;
}

export function setupChecker(page) {
  const inputs = Object.entries(fields).map(([key, field]) => ({
    key,
    input: page.getElementById(field.input),
    counter: page.getElementById(`cnt-${key}`),
  }));
  const output = page.getElementById('lim-out');
  const prompt = page.getElementById('lim-prompt');

  function draw() {
    const counts = {};
    for (const { key, input, counter } of inputs) {
      const count = countCharacters(input.value);
      counts[key] = count;
      counter.textContent = `${count} ${count === 1 ? 'character' : 'characters'}`;
    }
    const hasCopy = Object.values(counts).some(Boolean);
    prompt.hidden = hasCopy;
    output.innerHTML = hasCopy ? platforms.map((platform) => resultTable(platform, counts)).join('') : '';
  }

  for (const { input } of inputs) input.addEventListener('input', draw);
  draw();
}

// This page's security policy blocks starter.js (it has no network access), so the two keyboard
// rules from starter.js's nav component live here too: the skip link focuses main, and Escape
// closes the phone menu and returns focus to its button.
export function setupKeyboard(doc) {
  doc.addEventListener('click', (event) => {
    const skip = event.target?.closest?.('a.skip[href^="#"]');
    const target = skip && doc.getElementById(skip.getAttribute('href').slice(1));
    if (!target) return;
    if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1');
    target.focus();
  });
  doc.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    const menu = doc.querySelector('details.nav-menu[open]');
    if (!menu) return;
    menu.open = false;
    menu.querySelector('summary')?.focus();
  });
}

if (typeof document !== 'undefined') {
  setupChecker(document);
  setupKeyboard(document);
}
