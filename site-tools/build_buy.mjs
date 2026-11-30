// Build the Buy fallback and the released browser redirect from site config.
import { readFileSync, writeFileSync } from "node:fs";
import { checkoutUrl } from "./release/buy.mjs";

const configFile = new URL("../site/site-config.js", import.meta.url);
const pageFile = new URL("../site/buy/index.html", import.meta.url);
const scriptFile = new URL("../site/buy/page.mjs", import.meta.url);
const config = JSON.parse(readFileSync(configFile, "utf8").split("/* config:begin */")[1].split("/* config:end */")[0]);
const page = readFileSync(pageFile, "utf8");
const block = /<!-- buy:begin -->[\s\S]*?<!-- buy:end -->/;
if (!block.test(page)) throw new Error("The buy page is missing its static fallback markers.");

const destination = checkoutUrl(config, "");
if (config.app.released === true && !destination) throw new Error("The released Buy page needs a checkout URL.");
const price = config.price.regular_line;
const content = destination
  ? `<p class="lede">Pro costs <span data-cfg="price.regular_line">${price}</span>.</p>
  <p><a class="btn btn-primary" href="${destination.replaceAll("&", "&amp;").replaceAll('"', "&quot;")}" rel="nofollow noopener">Continue to checkout</a></p>`
  : `<p class="lede">Pro goes on sale with the app.</p>
  <noscript><p>Turn on JavaScript to sign up for the launch email.</p></noscript>`;

const rebuilt = page.replace(block, () => `<!-- buy:begin -->
  ${content}
  <!-- buy:end -->`);
const files = [[pageFile, rebuilt]];
if (destination) files.push([scriptFile, readFileSync(new URL("./release/buy.mjs", import.meta.url), "utf8")]);
for (const [file, expected] of files) {
  if (readFileSync(file, "utf8") === expected) continue;
  if (process.argv.includes("--check")) {
    console.error(`${file.pathname} is out of date. Run node site-tools/build_buy.mjs.`);
    process.exitCode = 1;
  } else {
    writeFileSync(file, expected);
  }
}
