import assert from "node:assert/strict";
import { test } from "node:test";
import { adSpecs } from "../../site/tools/ad-size-checker/specs-data.js";
import { formatWeight, keepClearBands, matchesRatio, verdict } from "../../site/tools/ad-size-checker/checker.mjs";

const picture = (platform, name, ratio) => {
  const row = adSpecs.pictures.find(row => row.platform === platform
    && row.name === name && row.rules.ratio.value === ratio);
  assert.ok(row, `Missing ${platform} ${name} ${ratio}`);
  return row.rules;
};
const pmax = picture("Google", "Performance Max", "4:5");
const dimensions = ([width, height], bytes = 1000) => ({ width, height, bytes });
const check = (file, rules) => verdict(file, rules, adSpecs);

test("an exact picture fit passes with no notes", () => {
  assert.deepEqual(check(dimensions(pmax.pixels.value), pmax), { fits: true, issues: [] });
});

test("right shape with too few pixels fails the minimum", () => {
  const [wide, tall] = pmax.minimum.value;
  const result = check(dimensions([wide / 2, tall / 2]), pmax);
  assert.equal(result.fits, false);
  assert.ok(result.issues.some(issue => issue.message === `Too small: needs at least ${wide} x ${tall}`));
  assert.ok(!result.issues.some(issue => issue.key === "ratio"));
});

test("wrong shape names both the placement and file ratios", () => {
  const result = check(dimensions([1920, 1080]), pmax);
  assert.equal(result.fits, false);
  assert.ok(result.issues.some(issue => issue.message === "Wrong shape: this placement is 4:5 and your file is 16:9"));
});

test("a logo above its byte limit fails with decimal weights", () => {
  const logo = picture("Google", "Display logos", "1:1");
  const result = check(dimensions(logo.pixels.value, 412000), logo);
  assert.equal(result.fits, false);
  assert.deepEqual(result.issues, [{
    key: "maxBytes", message: "Too heavy: the limit is 150 KB and your file is 412 KB", recommended: false,
  }]);
  assert.equal(formatWeight(logo.maxBytes.value + 1, adSpecs.byteUnits), "150.001 KB");
});

test("an exceeded TikTok suggestion shows as recommended", () => {
  const carousel = picture("TikTok", "TikTok carousel", "9:16");
  const result = check(dimensions(carousel.pixels.value, carousel.maxBytes.value + 1), carousel);
  assert.equal(result.fits, true);
  assert.equal(result.issues.length, 1);
  assert.match(result.issues[0].message, /recommended limit/);
  assert.ok(result.issues[0].recommended);
});

test("the rounded landscape ratio uses the absolute tolerance in the data", () => {
  const landscape = picture("Google", "Performance Max", "1.91:1");
  const ratio = landscape.ratio.value;
  const tolerance = adSpecs.ratioTolerance;
  const height = 100000;
  const atRatio = Number(ratio.split(":")[0]) * height;
  assert.ok(matchesRatio(...landscape.pixels.value, ratio, tolerance));
  assert.equal(matchesRatio(atRatio + tolerance * height - 1, height, ratio, tolerance), true);
  assert.equal(matchesRatio(atRatio + tolerance * height + 1, height, ratio, tolerance), false);
});

test("duration checks use seconds and include both bounds", () => {
  const shorts = adSpecs.videos.find(row => row.name === "YouTube Shorts").rules;
  const [short, middle, long] = adSpecs.exportLengths;
  // The export cuts are real. This test range is not a platform rule.
  assert.equal(shorts.duration, undefined);
  const rules = { ...shorts, duration: { value: { min: middle, max: long } } };
  const video = duration => ({ ...dimensions(shorts.pixels.value), duration });
  assert.equal(check(video(middle), rules).fits, true);
  assert.equal(check(video(long), rules).fits, true);
  assert.deepEqual(check(video(long + 1), rules).issues, [{
    key: "duration", message: `Too long: the limit is ${long} seconds`, recommended: false,
  }]);
  assert.deepEqual(check(video(short), rules).issues, [{
    key: "duration", message: `Too short: needs at least ${middle} seconds`, recommended: false,
  }]);
});

test("keep-clear bands scale to the checked file in pixels", () => {
  const rules = picture("Meta", "FB Stories", "9:16");
  assert.deepEqual(keepClearBands(720, 1280, rules.safeZone.value), [
    { side: "Top", x: 0, y: 0, width: 720, height: 192 },
    { side: "Bottom", x: 0, y: 768, width: 720, height: 512 },
    { side: "Left", x: 0, y: 192, width: 44, height: 576 },
    { side: "Right", x: 590, y: 192, width: 130, height: 576 },
  ]);
});

test("every published rule has at least one URL and read date", () => {
  for (const row of [...adSpecs.pictures, ...adSpecs.videos]) {
    for (const rule of Object.values(row.rules)) {
      assert.ok(rule.sources.length, row.name);
      for (const source of rule.sources) {
        assert.equal(new URL(source.url).protocol, "https:");
        assert.ok(Number.isFinite(Date.parse(source.read_time)), row.name);
      }
    }
  }
});
