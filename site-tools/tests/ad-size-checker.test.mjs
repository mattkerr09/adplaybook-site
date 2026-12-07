import assert from "node:assert/strict";
import { test } from "node:test";
import { adSpecs } from "../../site/tools/ad-size-checker/specs-data.js";
import {
  countDatedPlacements, formatWeight, keepClearBands, matchesRatio, placementDisplayName,
  sourceName, verdict, VIDEO_LENGTH_TOLERANCE, visiblePlacements,
} from "../../site/tools/ad-size-checker/checker.mjs";

const picture = (platform, name, ratio) => {
  const row = adSpecs.pictures.find(row => row.platform === platform
    && row.name === name && row.rules.ratio.value === ratio);
  assert.ok(row, `Missing ${platform} ${name} ${ratio}`);
  return row.rules;
};
const pmax = picture("Google", "Performance Max", "4:5");
const allPlacements = [...adSpecs.pictures, ...adSpecs.videos];
const dimensions = ([width, height], bytes = 1000) => ({ width, height, bytes });
const check = (file, rules) => verdict(file, rules, adSpecs);

test("an exact picture fit passes with no notes", () => {
  assert.deepEqual(check(dimensions(pmax.pixels.value), pmax), { status: "fits", issues: [] });
});

test("right shape with too few pixels fails the minimum", () => {
  const [wide, tall] = pmax.minimum.value;
  const result = check(dimensions([wide / 2, tall / 2]), pmax);
  assert.equal(result.status, "no");
  assert.ok(result.issues.some(issue => issue.message === `Too small: needs at least ${wide} x ${tall}`));
  assert.ok(!result.issues.some(issue => issue.key === "ratio"));
});

test("wrong shape names both the placement and file ratios", () => {
  const result = check(dimensions([1920, 1080]), pmax);
  assert.equal(result.status, "no");
  assert.ok(result.issues.some(issue => issue.message === "Wrong shape: this placement is 4:5 and your file is 16:9"));
});

test("a recommended shape mismatch works with a note that names both shapes", () => {
  const feed = picture("Meta", "IG Feed", "1:1");
  const result = check(dimensions([1440, 1800]), feed);
  assert.deepEqual(result, {
    status: "fits_with_notes",
    issues: [{
      key: "ratio", message: "Recommended shape is 1:1; your file is 4:5", recommended: true,
    }],
  });
});

test("a logo above its byte limit fails with decimal weights", () => {
  const logo = picture("Google", "Display logos", "1:1");
  const result = check(dimensions(logo.pixels.value, 412000), logo);
  assert.equal(result.status, "no");
  assert.deepEqual(result.issues, [{
    key: "maxBytes", message: "Too heavy: the limit is 150 KB and your file is 412 KB", recommended: false,
  }]);
});

test("an exceeded TikTok suggestion shows as recommended", () => {
  const carousel = picture("TikTok", "TikTok carousel", "9:16");
  const result = check(dimensions(carousel.pixels.value, carousel.maxBytes.value + 1000), carousel);
  assert.equal(result.status, "fits_with_notes");
  assert.equal(result.issues.length, 1);
  assert.match(result.issues[0].message, /recommended limit/);
  assert.ok(result.issues[0].recommended);
});

test("file weight uses whole bytes and at most one decimal for KB and MB", () => {
  const weight = bytes => formatWeight(bytes, adSpecs.byteUnits);
  assert.deepEqual(
    [0, 1, 999, 1000, 23405, 150001, 1234500].map(weight),
    ["0 bytes", "1 byte", "999 bytes", "1 KB", "23.4 KB", "150 KB", "1.2 MB"],
  );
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

test("video duration limits allow a quarter second past either bound", () => {
  const shorts = adSpecs.videos.find(row => row.name === "YouTube Shorts").rules;
  const [, middle, long] = adSpecs.exportLengths;
  const rules = { ...shorts, duration: { value: { min: middle, max: long } } };
  const checkLength = duration => check({ ...dimensions(shorts.pixels.value), duration }, rules);
  assert.equal(VIDEO_LENGTH_TOLERANCE, 0.25);
  assert.equal(checkLength(middle - 0.25).status, "fits");
  assert.equal(checkLength(long + 0.25).status, "fits");
  assert.deepEqual(checkLength(long + 0.251).issues, [{
    key: "duration", message: `Too long: the limit is ${long} seconds`, recommended: false,
  }]);
  assert.deepEqual(checkLength(middle - 0.251).issues, [{
    key: "duration", message: `Too short: needs at least ${middle} seconds`, recommended: false,
  }]);
});

test("listed video lengths match within a quarter second", () => {
  const lengths = adSpecs.exportLengths;
  const length = lengths[0];
  const rules = { duration: { value: { lengths } } };
  const checkLength = duration => check({ ...dimensions([1080, 1920]), duration }, rules);
  assert.equal(checkLength(length - 0.25).status, "fits");
  assert.equal(checkLength(length + 0.25).status, "fits");
  assert.deepEqual(checkLength(length + 0.251).issues, [{
    key: "duration", message: `Wrong length: use ${lengths.join(", ")} seconds`, recommended: false,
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

test("published rules have dated links except for AdPlaybook's own margins", () => {
  for (const row of allPlacements) {
    for (const [key, rule] of Object.entries(row.rules)) {
      if (rule.own) {
        assert.equal(key, "safeZone");
        assert.deepEqual(rule.sources, []);
        continue;
      }
      assert.ok(rule.sources.length, row.name);
      for (const source of rule.sources) {
        assert.equal(new URL(source.url).protocol, "https:");
        assert.ok(Number.isFinite(Date.parse(source.read_time)), row.name);
      }
    }
  }
});

test("keep-clear citations only link to the placement's platform", () => {
  const hosts = {
    Meta: /(^|\.)facebook\.com$/,
    TikTok: /(^|\.)tiktok\.com$/,
    Google: /(^|\.)google\.com$/,
    YouTube: /(^|\.)google\.com$/,
  };
  for (const { name, platform, rules } of allPlacements) {
    for (const { url } of rules.safeZone?.sources ?? []) {
      assert.match(new URL(url).hostname, hosts[platform], name);
    }
  }
});

test("keep-clear rules keep their own platform's links when available", () => {
  const meta = picture("Meta", "IG Stories", "9:16");
  const shorts = adSpecs.videos.find(({ name }) => name === "YouTube Shorts").rules;
  for (const { safeZone } of [meta, pmax, shorts]) {
    assert.ok(safeZone.sources.length);
    assert.ok(!safeZone.own);
  }
});

test("an unknown citation host keeps its bare name", () => {
  assert.equal(sourceName("https://not-google.com/help"), "not-google.com");
});

test("the placement filter keeps only rows with rules", () => {
  const missing = { name: "No size rules", platform: "YouTube", rules: {} };
  const shorts = adSpecs.videos.find(({ name }) => name === "YouTube Shorts");
  assert.deepEqual(visiblePlacements([missing, shorts]), [shorts]);
  assert.deepEqual(visiblePlacements(adSpecs.videos),
    adSpecs.videos.filter(({ rules }) => Object.keys(rules).length > 0));
});

test("the video count includes each placement with dated rules once", () => {
  const shorts = adSpecs.videos.find(({ name }) => name === "YouTube Shorts");
  const { safeZone } = picture("Meta", "FB Feed", "4:5");
  const ownMargin = { rules: { safeZone } };
  assert.equal(countDatedPlacements([shorts, ownMargin, { rules: {} }]), 1);
});

test("duplicate placement names get their shape within the same platform", () => {
  const labels = (platform, name) => adSpecs.pictures
    .filter(placement => placement.platform === platform && placement.name === name)
    .map(placement => placementDisplayName(placement, adSpecs.pictures));
  assert.deepEqual(labels("Meta", "IG Feed"), ["IG Feed 4:5", "IG Feed 1:1"]);
  assert.deepEqual(labels("TikTok", "TikTok carousel"),
    ["TikTok carousel 9:16", "TikTok carousel 1.91:1", "TikTok carousel 1:1"]);
  const feed = adSpecs.pictures.find(({ name }) => name === "FB Feed");
  assert.equal(placementDisplayName(feed, [...adSpecs.pictures, { ...feed, platform: "TikTok" }]), "FB Feed");
});
