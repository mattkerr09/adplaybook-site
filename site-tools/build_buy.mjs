// Run after changing app.released or hub details to update the static buy page.
import { readFileSync, writeFileSync } from "node:fs";
import { checkoutUrl } from "../site/buy/page.mjs";

const configFile = new URL("../site/site-config.js", import.meta.url);
const pageFile = new URL("../site/buy/index.html", import.meta.url);
const config = JSON.parse(readFileSync(configFile, "utf8").split("/* config:begin */")[1].split("/* config:end */")[0]);
const page = readFileSync(pageFile, "utf8");
const block = /<!-- buy:begin -->[\s\S]*?<!-- buy:end -->/;
if (!block.test(page)) throw new Error("The buy page is missing its static fallback markers.");

const destination = checkoutUrl(config, "");
const content = destination
  ? `<p class="lede"><a href="${destination.replaceAll("&", "&amp;").replaceAll('"', "&quot;")}" rel="nofollow noopener">Continue to checkout</a></p>`
  : `<p class="lede">Pro goes on sale with the app.</p>
  <noscript><p>Turn on JavaScript to sign up for the launch email.</p></noscript>`;

const rebuilt = page.replace(block, () => `<!-- buy:begin -->
  ${content}
  <!-- buy:end -->`);
if (process.argv.includes("--check")) {
  if (page !== rebuilt) {
    console.error("The static buy page is out of date. Run node site-tools/build_buy.mjs.");
    process.exitCode = 1;
  }
} else if (page !== rebuilt) {
  writeFileSync(pageFile, rebuilt);
}
