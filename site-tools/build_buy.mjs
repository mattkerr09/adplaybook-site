// Build the Buy and Download forwarders' fallback links from site config.
import { readFileSync, writeFileSync } from "node:fs";
import { forwardTarget } from "../site/buy/page.mjs";

const configFile = new URL("../site/site-config.js", import.meta.url);
const config = JSON.parse(readFileSync(configFile, "utf8").split("/* config:begin */")[1].split("/* config:end */")[0]);
const buy = forwardTarget(config, "buy", "");
if (config.app.released === true && !buy) throw new Error("The released forwarders need a link service URL.");
const price = config.price.regular_line;
const buyContent = buy
  ? `<p class="lede">Pro costs <span data-cfg="price.regular_line">${price}</span>.</p>
  <p><a class="btn btn-primary" data-forward="buy" href="${buy.url}" rel="nofollow noopener">Go to checkout</a></p>`
  : `<p class="lede">Pro goes on sale with the app.</p>
  <noscript><p>Turn on JavaScript to sign up for the launch email.</p></noscript>`;

const dlContent = buy ? [["mac", "Mac"], ["win", "Windows"]].map(([platform, label]) => {
  const { url } = forwardTarget(config, "dl", `?platform=${platform}`);
  // The shared site check requires a source tag on static link service URLs.
  return `<p><a class="btn btn-primary" data-forward="dl" data-platform="${platform}" href="${url}&amp;src=dl-page" rel="nofollow noopener">Download for ${label}</a></p>`;
}).join("\n  ") : '<p class="lede">See the <a href="/download/">Download page</a> for details.</p>';

for (const [kind, content] of [["buy", buyContent], ["dl", dlContent]]) {
  const file = new URL(`../site/${kind}/index.html`, import.meta.url);
  const page = readFileSync(file, "utf8");
  const block = new RegExp(`<!-- ${kind}:begin -->[\\s\\S]*?<!-- ${kind}:end -->`);
  if (!block.test(page)) throw new Error(`/${kind}/ is missing its fallback markers.`);
  const expected = page.replace(block, () => `<!-- ${kind}:begin -->\n  ${content}\n  <!-- ${kind}:end -->`);
  if (page === expected) continue;
  if (process.argv.includes("--check")) {
    console.error(`${file.pathname} is out of date. Run node site-tools/build_buy.mjs.`);
    process.exitCode = 1;
  } else {
    writeFileSync(file, expected);
  }
}
