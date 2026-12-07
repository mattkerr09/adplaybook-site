export function forwardTarget(config, kind, search) {
  if (config?.app?.released !== true || !config.hub?.base || !config.hub.slug) return null;

  const { base, slug } = config.hub;
  const params = new URLSearchParams(search);
  if (kind === "buy") {
    const source = params.get("src") ?? "";
    const src = /^[a-z0-9-]{1,40}$/.test(source) ? source : "buy-page";
    return { url: `${base}/buy/${slug}?src=${src}`, name: "Buy", props: { src } };
  }
  const platform = params.get("platform") === "win" ? "win" : "mac";
  return { url: `${base}/dl/${slug}?platform=${platform}`, name: "Download", props: { platform } };
}

function leave({ url, name, props }) {
  if (typeof window.plausible !== "function") {
    window.location.replace(url);
    return;
  }

  let leaving = false;
  function finish() {
    if (leaving) return;
    leaving = true;
    window.clearTimeout(timeout);
    window.location.replace(url);
  }
  // Give the async tracker time to send, even on a cold page load.
  const timeout = window.setTimeout(finish, 1000);
  try {
    window.plausible(name, { props, callback: finish });
  } catch {
    finish();
  }
}

if (typeof document !== "undefined") {
  const links = [...document.querySelectorAll("a[data-forward]")];
  if (links.length) {
    const target = forwardTarget(window.SITE_CONFIG, links[0].dataset.forward, window.location.search);
    if (target) {
      // A /dl/ page may lack a link for the asked platform: forward anyway, and point the first link there.
      const link = links.find(link => link.dataset.platform === target.props.platform) ?? links[0];
      link.href = target.url;
      leave(target);
    }
  } else if (window.SITE_CONFIG?.app?.released === false) {
    const form = document.getElementById("sub-form");
    if (form) form.hidden = false;
  }
}
