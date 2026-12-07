import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { runInNewContext } from "node:vm";
import { forwardTarget } from "../../site/buy/page.mjs";

const configScript = readFileSync(new URL("../../site/site-config.js", import.meta.url), "utf8");
const siteConfig = JSON.parse(configScript.split("/* config:begin */")[1].split("/* config:end */")[0]);
const released = { ...siteConfig, app: { ...siteConfig.app, released: true } };
const hub = "https://kerr-affiliate-hub.kerrco.workers.dev";

test("forwarders stay off until release", () => {
  for (const kind of ["buy", "dl"]) {
    for (const config of [undefined, {}, { app: { released: true } }, { ...released, app: { released: false } }]) {
      assert.equal(forwardTarget(config, kind, "?src=app-settings&platform=win"), null);
    }
  }
});

test("Buy keeps valid source tags and ignores other query values", () => {
  for (const source of ["home", "free-vs-pro", "app-settings", "a".repeat(40)]) {
    assert.deepEqual(forwardTarget(released, "buy", `?src=${source}&to=other`), {
      url: `${hub}/buy/adplaybook?src=${source}`,
      name: "Buy",
      props: { src: source },
    });
  }
  assert.equal(forwardTarget(released, "buy", "?src=app%2Dsettings").props.src, "app-settings");
  for (const query of ["", "?src=", "?src=App", "?src=a%2Fb", "?src=a%0A", "?src=a%26to%3Db", "?src=" + "a".repeat(41)]) {
    assert.equal(forwardTarget(released, "buy", query).url, `${hub}/buy/adplaybook?src=buy-page`, query);
  }
});

test("Download keeps the requested platform and ignores other query values", () => {
  for (const platform of ["mac", "win"]) {
    assert.deepEqual(forwardTarget(released, "dl", `?platform=${platform}&to=other`), {
      url: `${hub}/dl/adplaybook?platform=${platform}`,
      name: "Download",
      props: { platform },
    });
  }
  assert.equal(forwardTarget(released, "dl", "?platform=other").props.platform, "mac");
});

test("the pre-release Buy page still shows its signup form", async () => {
  const form = { hidden: true };
  globalThis.window = { SITE_CONFIG: { ...released, app: { released: false } } };
  globalThis.document = {
    querySelectorAll: () => [],
    getElementById: (id) => id === "sub-form" ? form : null,
  };
  try {
    await import("../../site/buy/page.mjs?signup");
    assert.equal(form.hidden, false);
  } finally {
    delete globalThis.document;
    delete globalThis.window;
  }
});

test("forwarders send once, then leave with or without the analytics callback", async () => {
  for (const [kind, search, platform, delivery] of [
    ["buy", "?src=contact", undefined, "callback"],
    ["dl", "?platform=win", "win", "timeout"],
    ["dl", "?platform=mac", "mac", "disabled"],
  ]) {
    const links = kind === "buy" ? [{ dataset: { forward: kind } }] :
      ["mac", "win"].map(value => ({ dataset: { forward: kind, platform: value } }));
    const actions = [];
    let timeout, callback;
    globalThis.document = { querySelectorAll: () => links };
    globalThis.window = {
      SITE_CONFIG: released,
      location: { search, replace: url => actions.push(["redirect", url]) },
      setTimeout: fn => { timeout = fn; return 1; },
      clearTimeout: () => {},
    };
    if (delivery !== "disabled") {
      window.plausible = (name, options) => {
        actions.push([name, options.props]);
        callback = options.callback;
      };
    }
    try {
      const { url, name, props } = forwardTarget(released, kind, search);
      await import(`../../site/buy/page.mjs?${delivery}`);
      assert.equal(links.find(link => link.dataset.platform === platform).href, url);
      if (delivery === "disabled") {
        assert.deepEqual(actions, [["redirect", url]]);
      } else {
        assert.deepEqual(actions, [[name, props]]);
        if (delivery === "callback") callback();
        timeout();
        callback();
        assert.deepEqual(actions, [[name, props], ["redirect", url]]);
      }
    } finally {
      delete globalThis.document;
      delete globalThis.window;
    }
  }
});

test("the analytics init queues one Purchase per thank-you load", () => {
  const source = readFileSync(new URL("../../site/plausible-init.js", import.meta.url), "utf8");
  for (const pathname of ["/", "/buy/", "/dl/", "/thank-you/", "/thank-you/index.html"]) {
    const window = { location: { pathname } };
    runInNewContext(source, { window });
    const events = Array.from(window.plausible.q ?? [], args => args[0]);
    assert.deepEqual(events, pathname.startsWith("/thank-you/") ? ["Purchase"] : []);
  }
});

test("the static fallback links match the site's release config", () => {
  const build = fileURLToPath(new URL("../build_buy.mjs", import.meta.url));
  execFileSync(process.execPath, [build, "--check"], { stdio: "pipe" });
});
