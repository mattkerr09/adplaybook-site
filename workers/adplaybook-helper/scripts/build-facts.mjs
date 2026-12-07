import { readFileSync, writeFileSync } from 'node:fs';
import { adSpecs } from '../../../site/tools/ad-size-checker/specs-data.js';

const siteDir = new URL('../../../site/', import.meta.url);
const output = new URL('../src/facts.json', import.meta.url);
const read = (path) => readFileSync(new URL(path, siteDir), 'utf8');
const llms = read('llms.txt');

function from(source, pattern) {
  const match = source.match(pattern);
  if (!match) throw new Error(`Expected a site fact matching ${pattern}`);
  return match[1];
}

const home = from(llms, /^- \[Home\]\((https:\/\/[^)]+)\)/m);
const sizePage = from(llms, /^- \[Ad size checker\]\((https:\/\/[^)]+)\)/m);
const copyPage = from(llms, /^- \[Ad copy checker\]\((https:\/\/[^)]+)\)/m);
const checked = (html) => from(html, /<time datetime="([^"]+)" data-checked>/);
const sizeChecker = { url: sizePage, read_time: checked(read('tools/ad-size-checker/index.html')) };

const videoSpec = read('specs/youtube/index.html');
const videoGuide = read('learn/video-length-by-platform/index.html');
const bumper = from(videoSpec, /describes bumpers as (\d+) seconds long and non-skippable/);
const bumperSource = {
  url: from(videoSpec, /<a href="([^"]+)"[^>]*>Google Ads bumper ad guide<\/a>/),
  read_time: from(videoSpec, /Read ([\d-]+)\. The <a [^>]+>Google Ads bumper ad guide/),
};
const viewMinimum = from(videoSpec, /An ad must run at least (\d+) seconds for YouTube to add views/);
const viewSource = {
  url: from(videoSpec, /<a href="([^"]+)"[^>]*>Google Ads video format guide<\/a>/),
  read_time: from(videoSpec, /Read ([\d-]+)\. <a [^>]+>Google Ads video format guide/),
};
const [awarenessMin, awarenessMax] = from(videoGuide, />(\d+ to \d+)s for awareness/).split(' to ').map(Number);
const awarenessSource = {
  url: from(videoGuide, /rel="canonical" href="([^"]+)"/),
  read_time: checked(videoGuide),
};

const facts = {
  home,
  sizeChecker,
  copyPage,
  app: {
    source: { url: new URL('llms.txt', home).href, read_time: from(llms, /^Checked ([^.]+)\.$/m) },
    description: from(llms, /^> (AdPlaybook [^\n]+)$/m),
    status: llms.match(/^(AdPlaybook is still in development\.)/m)?.[1] ?? '',
    price: from(llms, /^- \*\*How much (?:will|does) Pro cost\?\*\* (AdPlaybook Pro (?:will cost|costs) \$[\d.]+ once\.)$/m),
    mac: from(llms, /(Mac needs Apple silicon and macOS \d+ or later\.)/),
    windows: from(llms, /((?:The )?Windows [^\n]+?) See \[what you need\]/),
  },
  byteUnits: adSpecs.byteUnits,
  pictures: adSpecs.pictures,
  videos: adSpecs.videos,
  // Use only the checker export lengths. The guides say what those lengths can do.
  exportLengths: adSpecs.exportLengths.map((seconds) => ({
    seconds,
    ...(seconds === Number(bumper) && { bumper: bumperSource }),
    ...(seconds >= Number(viewMinimum) && { views: viewSource }),
    ...(seconds >= awarenessMin && seconds <= awarenessMax && { awareness: awarenessSource }),
  })),
};

const json = JSON.stringify(facts, null, 2) + '\n';
if (process.argv.includes('--check')) {
  let current;
  try {
    current = readFileSync(output, 'utf8');
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  if (current !== json) {
    console.error('facts.json is out of date. Run node scripts/build-facts.mjs.');
    process.exitCode = 1;
  }
} else {
  writeFileSync(output, json);
}
