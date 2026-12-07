import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { adSpecs } from "../../site/tools/ad-size-checker/specs-data.js";

const folder = new URL("../../site/tools/ad-size-checker/", import.meta.url);
const html = readFileSync(new URL("index.html", folder), "utf8");
const script = readFileSync(new URL("page.mjs", folder), "utf8");
const formats = readFileSync(new URL("checker.mjs", folder), "utf8");
const browser = readFileSync(new URL("browser.mjs", folder), "utf8");
const configScript = readFileSync(new URL("../../site/site-config.js", import.meta.url), "utf8");
const config = JSON.parse(configScript.split("/* config:begin */")[1].split("/* config:end */")[0]);
const origin = "https://adplaybook.app";
const sources = new Set([...adSpecs.pictures, ...adSpecs.videos].flatMap(row =>
  Object.values(row.rules).flatMap(rule => rule.sources.map(source => source.url))));

test("the file picker stays outside the email form and browser file handling has no transport", () => {
  assert.match(html, /Your file stays on this device\. This page reads its size in your browser and sends nothing\./);
  assert.doesNotMatch(html + script + formats + browser, /\bfetch\s*\(|\b(?:XMLHttpRequest|sendBeacon|WebSocket|localStorage|sessionStorage|indexedDB)\b/);
  assert.match(html, /<script type="module" src="\.\/browser\.mjs">/);
  const forms = [...html.matchAll(/<form\b[^>]*>([\s\S]*?)<\/form>/gi)];
  if (config.app.released) {
    assert.equal(forms.length, 0);
    assert.doesNotMatch(browser, /element\("sub-form"\)/);
  } else {
    assert.equal(forms.length, 1);
    assert.match(forms[0][0], /id="sub-form"/);
    assert.doesNotMatch(forms[0][0], /multipart\/form-data|type="file"|\baction=/i);
  }
  assert.match(html, /<input id="ad-file" type="file"/);
});

test("the page loads its own assets and links only to allowed addresses", () => {
  for (const [tag] of html.matchAll(/<[a-z][\w-]*\b[^>]*>/gi)) {
    const attributes = [...tag.matchAll(/\s(href|src|srcset|poster|action|formaction|data|content)="([^"]*)"/gi)];
    for (const [, key, value] of attributes) {
      if (key === "content" && !/^(?:https?:)?\/\//i.test(value)) continue;
      const url = new URL(value, origin);
      if (url.origin === origin || value === "mailto:support@adplaybook.app") continue;
      if (key === "src" && /^<script\s/i.test(tag) && /^pa-[A-Za-z0-9]+\.js$/.test(config.analytics?.script)
        && value === `https://stats.kerrandcompanyholdings.com/js/${config.analytics.script}`) continue;
      assert.match(tag, /^<a\s/i, tag);
      assert.ok(sources.has(url.href) || url.href === "https://kerrandcompanyholdings.com/", tag);
    }
  }
  assert.equal([...html.matchAll(/href="https:\/\/kerrandcompanyholdings\.com\//g)].length, 1);
});

test("the FAQ questions and answers match the schema on the page", () => {
  const faq = html.match(/<div class="faq">([\s\S]*?)<\/div>/)[1];
  const items = [...faq.matchAll(/<details>\s*<summary>([^<]+)<\/summary>\s*<p>([^<]+)<\/p>\s*<\/details>/g)];
  const schema = JSON.parse(html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)[1]);
  const faqSchema = schema["@graph"].find(item => item["@type"] === "FAQPage");
  assert.equal(items.length, 5);
  assert.equal(faqSchema.mainEntity.length, items.length);
  assert.deepEqual(faqSchema.mainEntity.map(item => [item.name, item.acceptedAnswer.text]),
    items.map(([, question, answer]) => [question, answer]));
  for (const type of ["WebApplication", "BreadcrumbList"]) {
    assert.ok(schema["@graph"].some(item => item["@type"] === type));
  }
});

test("the tool navigation only links to the Ad size checker", () => {
  const [, header] = html.match(/<header class="nav">([\s\S]*?)<\/header>/);
  assert.doesNotMatch(header, /href="\/(?:check|specs)\//);
  assert.equal([...header.matchAll(/href="\/tools\/ad-size-checker\/" aria-current="page"/g)].length, 2);
});

test("the download or signup names the supported export sizes", () => {
  assert.match(html, config.app.released
    ? /rows marked AdPlaybook export size[\s\S]*?href="\/download\/">Download AdPlaybook/
    : /will make ads in the sizes marked AdPlaybook export size/);
});
