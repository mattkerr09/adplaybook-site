import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { checkoutUrl } from "../../site/buy/page.mjs";

const released = {
  app: { released: true },
  hub: { base: "https://checkout.example", slug: "adplaybook" },
};
const checkout = "https://checkout.example/buy/adplaybook?src=";

test("buy stays on the signup page until the app is released", () => {
  for (const config of [undefined, {}, { ...released, app: { released: false } }]) {
    assert.equal(checkoutUrl(config, "?src=app-settings"), null);
  }
});

test("buy forwards valid source tags and drops other query values", () => {
  for (const source of ["app-make-ads", "app-settings", "a", "a".repeat(40), "app-8"]) {
    assert.equal(checkoutUrl(released, `?src=${source}&to=other`), checkout + source);
  }
  assert.equal(checkoutUrl(released, "?src=app%2Dsettings"), checkout + "app-settings");
});

test("buy uses the default source when the tag is missing or invalid", () => {
  for (const query of ["", "?src=", "?src=App", "?src=a_b", "?src=a%2Fb", "?src=a%0A",
    "?src=a+b", "?src=a%26to%3Db", "?src=" + "a".repeat(41)]) {
    assert.equal(checkoutUrl(released, query), checkout + "buy-page", query);
  }
});

test("buy page shows the launch form or replaces its URL with checkout", async () => {
  const form = { hidden: true };
  const redirects = [];
  globalThis.window = {
    SITE_CONFIG: { ...released, app: { released: false } },
    location: { search: "?src=app-make-ads", replace: (url) => redirects.push(url) },
  };
  globalThis.document = {
    getElementById(id) {
      assert.equal(id, "sub-form");
      return form;
    },
  };
  try {
    await import("../../site/buy/page.mjs?unreleased");
    assert.equal(form.hidden, false);
    assert.deepEqual(redirects, []);

    form.hidden = true;
    window.SITE_CONFIG = released;
    await import("../../site/buy/page.mjs?released");
    assert.equal(form.hidden, true);
    assert.deepEqual(redirects, [checkout + "app-make-ads"]);
  } finally {
    delete globalThis.document;
    delete globalThis.window;
  }
});

test("the static buy fallback matches the release flag and hub config", () => {
  const build = fileURLToPath(new URL("../build_buy.mjs", import.meta.url));
  execFileSync(process.execPath, [build, "--check"], { stdio: "pipe" });
});
