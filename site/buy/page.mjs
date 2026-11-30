import { checkoutUrl } from "./buy.mjs";

const destination = checkoutUrl(window.SITE_CONFIG, window.location.search);
if (destination) {
  window.location.replace(destination);
} else {
  document.getElementById("sub-form").hidden = false;
}
