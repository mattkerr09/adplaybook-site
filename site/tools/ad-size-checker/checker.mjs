export const VIDEO_LENGTH_TOLERANCE = 0.25;

export function visiblePlacements(placements) {
  return placements.filter(({ rules }) => Object.keys(rules).length > 0);
}

export function countDatedPlacements(placements) {
  return placements.filter(({ rules }) => Object.values(rules)
    .some(rule => rule.sources.some(source => source.read_time))).length;
}

export function placementDisplayName(placement, placements) {
  const { name, platform, rules } = placement;
  const duplicate = placements.some(other =>
    other !== placement && other.platform === platform && other.name === name);
  return duplicate && rules.ratio ? `${name} ${rules.ratio.value}` : name;
}

export function sourceName(url) {
  const { hostname, pathname } = new URL(url);
  const onDomain = domain => hostname === domain || hostname.endsWith(`.${domain}`);
  if (onDomain("facebook.com")) {
    return pathname.includes("/ads-guide/") ? "Meta ads guide" : "Meta Business Help";
  }
  if (onDomain("tiktok.com")) return "TikTok Business Help";
  if (onDomain("google.com")) return "Google Ads Help";
  return hostname;
}

export function shapeLabel(width, height) {
  let a = width;
  let b = height;
  while (b) {
    [a, b] = [b, a % b];
  }
  const wide = width / a;
  const tall = height / a;
  if (wide <= 24 && tall <= 24) return `${wide}:${tall}`;
  return `${(width / height).toFixed(4).replace(/0+$/, "").replace(/\.$/, "")}:1`;
}

export function matchesRatio(width, height, ratio, tolerance) {
  const [wide, tall] = ratio.split(":").map(Number);
  return Math.abs(width / height - wide / tall) <= tolerance;
}

export function formatWeight(bytes, units) {
  const unit = bytes >= units.MB ? "MB" : bytes >= units.KB ? "KB" : "bytes";
  const divisor = units[unit] ?? 1;
  const number = (bytes / divisor).toLocaleString("en-US", {
    maximumFractionDigits: unit === "bytes" ? 0 : 1,
  });
  return `${number} ${bytes === 1 ? "byte" : unit}`;
}

export function formatLength(seconds) {
  const number = seconds.toLocaleString("en-US", { maximumFractionDigits: 3 });
  return `${number} ${seconds === 1 ? "second" : "seconds"}`;
}

export function verdict(file, rules, { ratioTolerance, byteUnits }) {
  const { width, height, bytes, duration } = file;
  const issues = [];
  const add = (key, message) => issues.push({
    key,
    message,
    recommended: Boolean(rules[key].recommended),
  });

  if (rules.ratio && !matchesRatio(width, height, rules.ratio.value, ratioTolerance)) {
    const expected = rules.ratio.value;
    const actual = shapeLabel(width, height);
    const message = rules.ratio.recommended
      ? `Recommended shape is ${expected}; your file is ${actual}`
      : `Wrong shape: this placement is ${expected} and your file is ${actual}`;
    add("ratio", message);
  }
  if (rules.minimum && (width < rules.minimum.value[0] || height < rules.minimum.value[1])) {
    add("minimum", `Too small: needs at least ${rules.minimum.value.join(" x ")}`);
  }
  if (rules.minWidth && width < rules.minWidth.value) {
    add("minWidth", `Too small: needs to be at least ${rules.minWidth.value} pixels wide`);
  }
  if (rules.pixels?.required || rules.pixels?.recommended) {
    const [targetWidth, targetHeight] = rules.pixels.value;
    if (width !== targetWidth || height !== targetHeight) {
      const size = `${targetWidth} x ${targetHeight}`;
      const message = rules.pixels.recommended ? `${size} pixels recommended` : `Wrong size: needs ${size}`;
      add("pixels", message);
    }
  }
  if (rules.maxBytes && bytes > rules.maxBytes.value) {
    const cap = formatWeight(rules.maxBytes.value, byteUnits);
    const weight = formatWeight(bytes, byteUnits);
    add("maxBytes", `Too heavy: the ${rules.maxBytes.recommended ? "recommended limit" : "limit"} is ${cap} and your file is ${weight}`);
  }
  if (rules.duration && Number.isFinite(duration)) {
    const { min, max, lengths } = rules.duration.value;
    if (duration < min - VIDEO_LENGTH_TOLERANCE) {
      add("duration", `Too short: needs at least ${formatLength(min)}`);
    } else if (duration > max + VIDEO_LENGTH_TOLERANCE) {
      add("duration", `Too long: the limit is ${formatLength(max)}`);
    } else if (lengths && !lengths.some(length => Math.abs(duration - length) <= VIDEO_LENGTH_TOLERANCE)) {
      add("duration", `Wrong length: use ${lengths.join(", ")} seconds`);
    }
  }

  let status = "fits";
  if (issues.some(issue => !issue.recommended)) status = "no";
  else if (issues.length) status = "fits_with_notes";
  return { status, issues };
}

export function keepClearBands(width, height, zone) {
  const top = Math.ceil(height * zone.top);
  const bottom = Math.ceil(height * zone.bottom);
  const left = Math.ceil(width * zone.left);
  const right = Math.ceil(width * zone.right);
  const middle = Math.max(0, height - top - bottom);
  return [
    { side: "Top", x: 0, y: 0, width, height: top },
    { side: "Bottom", x: 0, y: height - bottom, width, height: bottom },
    { side: "Left", x: 0, y: top, width: left, height: middle },
    { side: "Right", x: width - right, y: top, width: right, height: middle },
  ].filter(band => band.width && band.height);
}
