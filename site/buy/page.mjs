export function checkoutUrl(config, search) {
  if (config?.app?.released !== true) return null;

  const { base, slug } = config.hub;
  const source = new URLSearchParams(search).get("src");
  const tag = source && source.length <= 40 && !/[^a-z0-9-]/.test(source) ? source : "buy-page";
  return `${base}/buy/${slug}?src=${encodeURIComponent(tag)}`;
}

if (typeof document !== "undefined") {
  const destination = checkoutUrl(window.SITE_CONFIG, window.location.search);
  if (destination) {
    window.location.replace(destination);
  } else {
    document.getElementById("sub-form").hidden = false;
  }
}
