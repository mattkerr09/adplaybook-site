import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { checkoutUrl } from "../release/buy.mjs";

const configScript = readFileSync(new URL("../../site/site-config.js", import.meta.url), "utf8");
const siteConfig = JSON.parse(configScript.split("/* config:begin */")[1].split("/* config:end */")[0]);
const checkout = "https://example.invalid/adplaybook-pro?code=rehearsal";
const released = {
  app: { released: true },
  checkout: { url: checkout },
};

test("buy stays on the signup page until the app is released", () => {
  for (const config of [undefined, {}, { app: { released: true } }, { ...released, app: { released: false } }]) {
    assert.equal(checkoutUrl(config, "?src=app-settings"), null);
  }
});

test("buy forwards valid source tags and drops other query values", () => {
  for (const source of ["app-make-ads", "app-settings", "a", "a".repeat(40), "app-8"]) {
    assert.equal(checkoutUrl(released, `?src=${source}&to=other`), checkout + "&metadata_src=" + source);
  }
  assert.equal(checkoutUrl(released, "?src=app%2Dsettings"), checkout + "&metadata_src=app-settings");
  const fixed = checkout + "&metadata_src=fixed";
  assert.equal(checkoutUrl({ ...released, checkout: { url: fixed } }, "?src=app-settings"), fixed);
});

test("buy keeps the checkout URL as given when the tag is missing or invalid", () => {
  for (const query of ["", "?src=", "?src=App", "?src=a_b", "?src=a%2Fb", "?src=a%0A",
    "?src=a+b", "?src=a%26to%3Db", "?src=" + "a".repeat(41)]) {
    assert.equal(checkoutUrl(released, query), checkout, query);
  }
});

test("the installed Buy page uses its config and the expected browser behavior", async () => {
  const form = { hidden: true };
  const redirects = [];
  globalThis.window = {
    SITE_CONFIG: siteConfig,
    location: { search: "?src=app-make-ads", replace: (url) => redirects.push(url) },
  };
  globalThis.document = {
    getElementById(id) {
      assert.equal(id, "sub-form");
      return form;
    },
  };
  try {
    await import("../../site/buy/page.mjs");
    if (siteConfig.app.released) {
      assert.equal(form.hidden, true);
      assert.deepEqual(redirects, [checkoutUrl(siteConfig, "?src=app-make-ads")]);
    } else {
      assert.equal(form.hidden, false);
      assert.deepEqual(redirects, []);
    }
  } finally {
    delete globalThis.document;
    delete globalThis.window;
  }
});

test("the static Buy fallback and browser script match the release config", () => {
  const build = fileURLToPath(new URL("../build_buy.mjs", import.meta.url));
  execFileSync(process.execPath, [build, "--check"], { stdio: "pipe" });
});
