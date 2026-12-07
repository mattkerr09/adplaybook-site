import facts from './facts.json' with { type: 'json' };
import { formatWeight, placementDisplayName } from '../../../site/tools/ad-size-checker/checker.mjs';
import copyPlatforms from '../../../site/check/limits.mjs';
import { countCharacters, verdict } from '../../../site/check/check.mjs';

const { app, byteUnits, home, copyPage, sizeChecker, pictures, videos, exportLengths } = facts;
const placements = [
  ...pictures.map((row) => ({ row, label: placementDisplayName(row, pictures), media: 'Picture' })),
  ...videos.map((row) => ({ row, label: placementDisplayName(row, videos), media: 'Video' })),
];
const sizePlatforms = [...new Set(placements.map(({ row }) => row.platform))];
const percent = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 2 });
const bumper = exportLengths.find((length) => length.bumper);

const normalize = (value) => value.trim().toLowerCase().replace(/[^a-z0-9:]+/g, ' ').trim();
const platformKey = (value) => normalize(value).replace(/ ads$/, '');
const copyName = (name) => name.replace(' (Facebook and Instagram)', '');

function sizePlatform(key) {
  if (['facebook', 'instagram', 'fb', 'ig'].includes(key)) return 'Meta';
  if (key === 'youtube shorts') return 'YouTube';
  return sizePlatforms.find((platform) => normalize(platform) === key);
}

function placementKey(name, platform) {
  const prefix = `${normalize(platform)} `;
  const key = normalize(name);
  const unprefixed = key.startsWith(prefix) ? key.slice(prefix.length) : key;
  return unprefixed.replace(/^facebook /, 'fb ').replace(/^instagram /, 'ig ')
    .replace(/^pmax\b/, 'performance max');
}

function knownPlacements(choices) {
  const names = choices.map(({ row, label }) => label.startsWith(row.platform) ? label : `${row.platform} ${label}`);
  return [...new Set(names)].join(', ');
}

function sourcesText(sources) {
  return [...new Set(sources.map(({ url, read_time }) => `${url}${read_time ? ` · Read ${read_time}` : ''}`))];
}

function answer(lines, sources, isError = false) {
  return { text: [...lines, '', ...sourcesText(sources)].join('\n'), isError };
}

const sizeText = (pair) => `${pair.join(' x ')} pixels`;

function durationText({ min, max, lengths }) {
  if (lengths?.length) return `Allowed video lengths are ${lengths.join(', ')} seconds.`;
  if (min != null && max != null) return `Video length is ${min} to ${max} seconds.`;
  if (min != null) return `Video length must be at least ${min} seconds.`;
  return `Video length limit is ${max} seconds.`;
}

function sizeLines({ row, label, media }) {
  const { ratio, pixels, minimum, minWidth, maxBytes, safeZone, duration } = row.rules;
  const lines = [`${label} · ${media}`];
  const sources = Object.values(row.rules).flatMap((rule) => rule.sources);
  if (ratio) lines.push(`${ratio.value} ${ratio.recommended ? 'recommended ratio' : 'ratio'}.`);
  if (pixels) {
    const kind = pixels.required ? 'Required size' : pixels.recommended ? 'Recommended size' : 'AdPlaybook export size';
    lines.push(`${kind} is ${sizeText(pixels.value)}.`);
  } else {
    lines.push('The size checker lists no pixel size for this placement.');
  }
  if (minimum) lines.push(`Minimum size is ${sizeText(minimum.value)}.`);
  if (minWidth) lines.push(`Minimum width is ${minWidth.value} pixels.`);
  if (maxBytes) {
    lines.push(`${maxBytes.recommended ? 'Recommended file limit' : 'File size limit'} is ${formatWeight(maxBytes.value, byteUnits)}.`);
  }
  if (safeZone) {
    const { top, bottom, left, right } = safeZone.value;
    const hint = safeZone.own ? 'AdPlaybook suggests keeping' : 'Keep';
    lines.push(`${hint} text and logos clear of the edges. Leave ${percent.format(top)} at the top, ${percent.format(bottom)} at the bottom, ${percent.format(left)} at the left and ${percent.format(right)} at the right.`);
  } else {
    lines.push('The size checker lists no keep-clear area.');
  }
  if (duration) {
    lines.push(durationText(duration.value));
  } else if (media === 'Video') {
    if (row.name === 'YouTube bumper' && bumper) {
      lines.push(`YouTube lists ${bumper.seconds} seconds for bumper ads.`);
      sources.push(bumper.bumper);
    } else {
      lines.push('The size checker lists no video length limit.');
    }
  }
  return { lines, sources };
}

export function adSizeFor({ platform, placement }) {
  const key = platformKey(platform);
  const chosen = sizePlatform(key);
  if (!chosen) {
    return answer([`Choose a platform from ${sizePlatforms.join(', ')}.`, `Known placements include ${knownPlacements(placements)}.`], [sizeChecker], true);
  }
  const choices = placements.filter(({ row }) => row.platform === chosen);
  const wanted = placementKey(placement, chosen);
  const matches = choices.filter(({ row, label }) =>
    [row.name, label].some((name) => placementKey(name, chosen) === wanted));
  if (!matches.length) {
    return answer([`Choose a ${chosen} placement from this list.`, knownPlacements(choices) + '.'], [sizeChecker], true);
  }
  const results = matches.map(sizeLines);
  return answer(results.flatMap(({ lines }) => lines), [...results.flatMap(({ sources }) => sources), sizeChecker]);
}

const fields = { headline: 'Headline', primary_text: 'Primary text', description: 'Description' };

export function checkAdCopyLength({ text, field, platform }) {
  const key = platformKey(platform);
  const copyKey = sizePlatform(key) === 'Meta' ? 'meta' : key;
  const chosen = copyPlatforms.find((item) => item.key === copyKey || platformKey(item.name) === copyKey);
  const fieldKey = normalize(field).replaceAll(' ', '_');
  if (!Object.hasOwn(fields, fieldKey)) {
    return answer(['Choose headline, primary text or description.'], [{ url: copyPage }], true);
  }
  const sizeOnlyPlatform = ['tiktok', 'youtube shorts'].includes(key);
  if (!chosen && !sizeOnlyPlatform) {
    const names = copyPlatforms.map(({ name }) => copyName(name));
    return answer([`Choose a platform from ${[...names, 'TikTok', 'YouTube Shorts'].join(', ')}.`], [{ url: copyPage }], true);
  }

  const count = countCharacters(text);
  const lines = [`${fields[fieldKey]} has ${count} ${count === 1 ? 'character' : 'characters'}.`];
  const rows = chosen?.rows.filter(({ fields }) => Object.hasOwn(fields, fieldKey)) ?? [];
  const sources = [{ url: copyPage }];
  if (!count) {
    lines.push('Enter some ad copy to check if it fits.');
  } else if (!rows.length) {
    lines.push('The copy checker has no limit for this field on that platform.');
  } else {
    const specsPage = new URL(`specs/${chosen.key}/`, home).href;
    for (const row of rows) {
      const limits = row.fields[fieldKey];
      const [status, message] = verdict(count, limits, chosen);
      lines.push(`${row.name}. ${status === 'ok' ? `Fits the listed limit of ${limits.work} characters.` : message}`);
      sources.push({ url: specsPage, read_time: row.read });
    }
  }
  return answer(lines, sources);
}

export function adplaybookFacts() {
  const status = app.status && `${app.status} The app has yet to launch.`;
  return answer([app.description, status, app.price, app.mac, app.windows].filter(Boolean), [app.source, { url: home }]);
}

function fitsLength(seconds, { value: { min, max, lengths } }) {
  return (min == null || seconds >= min) && (max == null || seconds <= max)
    && (!lengths || lengths.includes(seconds));
}

export function videoAdLengths() {
  const lengths = new Intl.ListFormat('en-US').format(exportLengths.map(({ seconds }) => String(seconds)));
  const lines = [`AdPlaybook exports videos at ${lengths} seconds.`];
  const sources = [app.source, sizeChecker];
  for (const { seconds, bumper, views, awareness } of exportLengths) {
    const matches = videos.filter(({ rules }) => rules.duration && fitsLength(seconds, rules.duration));
    const known = matches.map(({ name }) => name);
    if (bumper && !known.includes('YouTube bumper')) known.push('YouTube bumper');
    if (known.length) {
      lines.push(`A ${seconds}-second video fits the listed length for ${known.join(', ')}.`);
      sources.push(...matches.flatMap(({ rules }) => rules.duration.sources));
    } else {
      lines.push(`The checker gives no confirmed placement for ${seconds} seconds.`);
    }
    if (views) lines.push(`${seconds} seconds meets YouTube's length minimum for counting views.`);
    if (awareness) lines.push(`${seconds} seconds fits the site's guidance for YouTube awareness ads.`);
    sources.push(...[bumper, views, awareness].filter(Boolean));
  }
  return answer(lines, sources);
}
