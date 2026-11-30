export function checkoutUrl(config, search) {
  if (config?.app?.released !== true || !config.checkout?.url) return null;

  const source = new URLSearchParams(search).get("src");
  const destination = config.checkout.url;
  if (!source || source.length > 40 || /[^a-z0-9-]/.test(source)) return destination;
  const url = new URL(destination);
  if (!url.searchParams.has("metadata_src")) url.searchParams.set("metadata_src", source);
  return url.href;
}

if (typeof document !== "undefined") {
  const destination = checkoutUrl(window.SITE_CONFIG, window.location.search);
  if (destination) window.location.replace(destination);
}
