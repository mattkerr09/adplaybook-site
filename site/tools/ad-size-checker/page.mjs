import { adSpecs } from "./specs-data.js";
import {
  countDatedPlacements, formatLength, formatWeight, keepClearBands, matchesRatio,
  placementDisplayName, shapeLabel, sourceName, verdict, visiblePlacements,
} from "./checker.mjs";

const PLATFORMS = ["Meta", "TikTok", "Google", "YouTube"];
const VERDICT_LABELS = { fits: "Fits", fits_with_notes: "Works, with notes", no: "Does not fit" };
const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"];
const VIDEO_TYPES = ["video/mp4", "video/quicktime", "video/webm"];
const dateFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
});
const element = id => document.getElementById(id);
const input = element("ad-file");
const drop = element("drop-zone");
const status = element("file-status");
const metrics = element("file-metrics");
const results = element("placement-results");
const preview = element("keep-clear");
const previewSelect = element("preview-placement");
const previewCanvas = element("preview-canvas");
const previewKey = element("preview-key");
const tabs = [...document.querySelectorAll("[data-media]")];

let active = "pictures";
let selection;
let pending;
let previewChoices = [];

function tag(name, value) {
  const node = document.createElement(name);
  if (value !== undefined) node.textContent = value;
  return node;
}

function weight(bytes) {
  return formatWeight(bytes, adSpecs.byteUnits);
}

function fileKind(file) {
  if (IMAGE_TYPES.includes(file.type) || /\.(?:png|jpe?g|webp|gif)$/i.test(file.name)) return "pictures";
  if (VIDEO_TYPES.includes(file.type) || /\.(?:mp4|mov|webm)$/i.test(file.name)) return "videos";
}

function waitForMedia(media, event, signal, start) {
  return new Promise((resolve, reject) => {
    const events = new AbortController();
    function finish(error) {
      clearTimeout(timer);
      signal.removeEventListener("abort", cancel);
      events.abort();
      if (error) reject(error);
      else resolve();
    }
    const cancel = () => finish(new Error("Canceled"));
    const timer = setTimeout(() => finish(new Error("Media timed out")), 15000);
    if (signal.aborted) {
      cancel();
      return;
    }
    signal.addEventListener("abort", cancel, { once: true });
    const options = { once: true, signal: events.signal };
    media.addEventListener(event, () => finish(), options);
    media.addEventListener("error", () => finish(new Error("Unreadable media")), options);
    start();
  });
}

async function readFile(file, kind, signal) {
  const isVideo = kind === "videos";
  const media = isVideo ? tag("video") : new Image();
  const url = URL.createObjectURL(file);
  try {
    if (isVideo) {
      media.defaultMuted = true;
      media.muted = true;
      media.playsInline = true;
      media.preload = "auto";
    }
    await waitForMedia(media, isVideo ? "loadeddata" : "load", signal, () => { media.src = url; });
    const width = isVideo ? media.videoWidth : media.naturalWidth;
    const height = isVideo ? media.videoHeight : media.naturalHeight;
    const duration = isVideo ? media.duration : undefined;
    if (!width || !height || (isVideo && !Number.isFinite(duration))) {
      throw new Error("Unreadable media");
    }
    const frame = tag("canvas");
    const scale = Math.min(1, 640 / Math.max(width, height));
    frame.width = Math.max(1, Math.round(width * scale));
    frame.height = Math.max(1, Math.round(height * scale));
    frame.getContext("2d").drawImage(media, 0, 0, frame.width, frame.height);
    return { kind, width, height, bytes: file.size, duration, frame, name: file.name };
  } finally {
    media.removeAttribute("src");
    if (isVideo) media.load();
    URL.revokeObjectURL(url);
  }
}

function showMetrics(file) {
  const values = [
    ["Dimensions", `${file.width} x ${file.height} px`],
    ["Shape", shapeLabel(file.width, file.height)],
    ["File size", weight(file.bytes)],
  ];
  if (file.kind === "videos") values.push(["Length", formatLength(file.duration)]);
  element("file-name").textContent = file.name;
  metrics.replaceChildren(...values.map(([label, value]) => {
    const pair = tag("div");
    pair.append(tag("dt", label), tag("dd", value));
    return pair;
  }));
  element("file-summary").hidden = false;
  return values.map(([, value]) => value).join(", ");
}

function limitText(key, rule) {
  const value = rule.value;
  switch (key) {
    case "ratio": return `${value} shape${rule.recommended ? " recommended" : ""}`;
    case "pixels": {
      const size = `${value.join(" x ")} px`;
      if (rule.recommended) return `${size} recommended`;
      return rule.required ? size : `${size} AdPlaybook export size`;
    }
    case "minimum": return `${value.join(" x ")} px minimum`;
    case "minWidth": return `${value} px minimum width`;
    case "maxBytes": return `${weight(value)} ${rule.recommended ? "recommended limit" : "limit"}`;
    case "safeZone": return rule.own ? "AdPlaybook's suggested margin" : "Keep-clear area";
    default: return "";
  }
}

function ruleList(rules) {
  const content = document.createDocumentFragment();
  content.append(tag("div", Object.entries(rules).map(([key, rule]) => limitText(key, rule)).join(" · ")));
  const details = tag("details");
  const summary = tag("summary", "Sources");
  const list = tag("ul");
  list.className = "rule-list";
  for (const [key, rule] of Object.entries(rules)) {
    const item = tag("li", limitText(key, rule));
    const links = tag("div");
    links.className = "rule-links";
    for (const source of rule.sources) {
      const date = dateFormat.format(new Date(source.read_time));
      const link = tag("a", `${sourceName(source.url)}, read ${date}`);
      link.href = source.url;
      link.rel = "noopener";
      links.append(link);
    }
    if (rule.sources.length) item.append(links);
    list.append(item);
  }
  details.append(summary, list);
  content.append(details);
  return content;
}

function resultCell(file, rules) {
  const cell = tag("td");
  cell.className = "verdict";
  const result = verdict(file, rules, adSpecs);
  const label = tag("strong", VERDICT_LABELS[result.status]);
  if (result.status === "fits") label.className = "fit";
  cell.append(label);
  if (result.issues.length) {
    const list = tag("ul");
    for (const issue of result.issues) {
      const suffix = issue.recommended && !/recommended/i.test(issue.message) ? " · recommended" : "";
      list.append(tag("li", issue.message + suffix));
    }
    cell.append(list);
  }
  return cell;
}

function placementRow(placement, name, file) {
  const row = tag("tr");
  const heading = tag("th", name);
  heading.scope = "row";
  const limits = tag("td");
  limits.append(ruleList(placement.rules));
  row.append(heading, limits);
  if (file) row.append(resultCell(file, placement.rules));
  return row;
}

function showPlacements() {
  const file = active === selection?.kind ? selection : null;
  const placements = visiblePlacements(adSpecs[active]);
  const table = tag("table");
  const head = table.createTHead().insertRow();
  const columns = file ? ["Placement", "Size rules and sources", "Result"] : ["Placement", "Size rules and sources"];
  for (const title of columns) {
    const heading = tag("th", title);
    heading.scope = "col";
    head.append(heading);
  }
  for (const platform of PLATFORMS) {
    const rows = placements.filter(row => row.platform === platform);
    if (!rows.length) continue;
    const body = table.createTBody();
    const group = tag("th", platform);
    group.scope = "rowgroup";
    group.colSpan = columns.length;
    group.className = "platform";
    body.insertRow().append(group);
    body.append(...rows.map(placement => placementRow(placement, placementDisplayName(placement, rows), file)));
  }
  results.replaceChildren(table);
  const videoNote = element("video-note");
  videoNote.hidden = active !== "videos";
  if (active === "videos") {
    const count = countDatedPlacements(placements);
    const subject = count === 1 ? "video placement has" : "video placements have";
    videoNote.textContent = `${count} ${subject} dated rules. More are being added.`;
  }
  updatePreview(file, placements);
}

function updatePreview(file, placements) {
  previewChoices = file ? placements.filter(({ rules }) =>
    rules.safeZone && matchesRatio(file.width, file.height, rules.ratio.value, adSpecs.ratioTolerance)
  ) : [];
  preview.hidden = previewChoices.length === 0;
  if (preview.hidden) {
    previewCanvas.width = 0;
    return;
  }
  previewSelect.replaceChildren(...previewChoices.map((placement, index) => {
    const option = tag("option", `${placement.platform} · ${placementDisplayName(placement, placements)}`);
    option.value = String(index);
    return option;
  }));
  drawPreview();
}

function drawPreview() {
  const choice = previewChoices[previewSelect.value];
  if (!choice || !selection) return;
  const { width, height, frame } = selection;
  const zone = choice.rules.safeZone.value;
  const canvas = previewCanvas;
  canvas.width = frame.width;
  canvas.height = frame.height;
  const ctx = canvas.getContext("2d");
  ctx.drawImage(frame, 0, 0);
  const bands = keepClearBands(width, height, zone);
  for (const band of bands) {
    const x = band.x / width * canvas.width;
    const y = band.y / height * canvas.height;
    const w = band.width / width * canvas.width;
    const h = band.height / height * canvas.height;
    ctx.fillStyle = "rgba(24, 18, 48, .65)";
    ctx.fillRect(x, y, w, h);
    const vertical = band.side === "Left" || band.side === "Right";
    const labelSize = Math.floor(Math.min(22, (vertical ? w : h) * .55));
    if (labelSize < 10) continue;
    ctx.save();
    ctx.translate(x + w / 2, y + h / 2);
    if (vertical) ctx.rotate(-Math.PI / 2);
    ctx.font = `600 ${labelSize}px system-ui`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = "#fff";
    ctx.fillText(band.side, 0, 0, vertical ? h : w);
    ctx.restore();
  }
  previewKey.replaceChildren(...bands.map(band => {
    const inset = band.side === "Top" || band.side === "Bottom" ? band.height : band.width;
    return tag("li", `${band.side} ${inset} px`);
  }));
}

function showMedia(kind) {
  active = kind;
  for (const tab of tabs) tab.setAttribute("aria-pressed", String(tab.dataset.media === active));
  showPlacements();
}

async function checkFiles(files) {
  pending?.abort();
  const current = new AbortController();
  pending = current;
  selection = null;
  element("file-summary").hidden = true;
  showPlacements();
  const file = files[0];
  const kind = file && fileKind(file);
  status.classList.toggle("file-error", files.length !== 1 || !kind);
  if (files.length !== 1 || !kind) {
    status.textContent = files.length > 1 ? "Choose one file at a time." : "Choose a PNG, JPG, WebP, GIF, MP4, MOV, or WebM file.";
    return;
  }
  status.textContent = "Reading your file…";
  let result;
  try {
    result = await readFile(file, kind, current.signal);
  } catch {
    if (current.signal.aborted) return;
    status.classList.add("file-error");
    status.textContent = "This browser could not read that file. Try a different picture or video.";
    return;
  }
  if (current.signal.aborted) return;
  selection = result;
  const description = showMetrics(result);
  showMedia(kind);
  status.textContent = `File checked. ${description}. Placement results are below.`;
}

input.disabled = false;
input.addEventListener("change", () => {
  if (input.files.length) checkFiles(input.files);
  input.value = "";
});
drop.addEventListener("dragover", event => {
  if (!event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "copy";
  drop.classList.add("dragging");
});
drop.addEventListener("dragleave", event => {
  if (!drop.contains(event.relatedTarget)) drop.classList.remove("dragging");
});
drop.addEventListener("drop", event => {
  event.preventDefault();
  drop.classList.remove("dragging");
  if (event.dataTransfer.files.length) checkFiles(event.dataTransfer.files);
});
for (const tab of tabs) tab.addEventListener("click", () => showMedia(tab.dataset.media));
previewSelect.addEventListener("change", drawPreview);
element("sub-form").hidden = false;
showMedia(active);
