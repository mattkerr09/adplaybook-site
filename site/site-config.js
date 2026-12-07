/* site-config.js holds the site look, prices, sale dates, requirements, hub slugs and store URL.
   Run python3 -I site-tools/build_chrome.py to refresh the browser copy in starter.js.
   Run python3 -I site-tools/jsonld.py site to refresh values in the static pages and schema.
   A price change also needs the same-day Bing and IndexNow send after deploy (RULES 60).
   Keep everything between config:begin and config:end strict JSON: double quotes, no comments, no
   trailing commas. jsonld.py reads it with a JSON parser.
   Never put an invented number here. Every price is the real price; every size and requirement is
   measured on the shipped build. */
window.SITE_CONFIG = /* config:begin */ {
  "site": {
    "name": "AdPlaybook",
    "url": "https://adplaybook.app",
    "description": "Picture and video ads from your product photos and website.",
    "logo": "https://adplaybook.app/favicon.svg",
    "support_email": "support@adplaybook.app",
    "language": "en"
  },
  "analytics": {
    "script": "pa-ZjkWffWKp7Xya4NHAWDwx.js"
  },
  "org": {
    "name": "Kerr & Company",
    "legal_name": "Kerr & Company LLC",
    "url": "https://kerrandcompanyholdings.com/",
    "city": "Grand Rapids",
    "region": "Michigan",
    "country": "US"
  },
  "person": {
    "name": "Matthew Kerr",
    "url": "https://adplaybook.app/about/"
  },
  "app": {
    "name": "AdPlaybook",
    "category": "DesignApplication",
    "os": "macOS 14 or later on Apple silicon, Windows x64",
    "software_requirements": "Microsoft WebView2 Runtime on Windows",
    "version": "0.3.0",
    "has_free": true,
    "free_name": "Free",
    "paid_name": "Pro",
    "released": false
  },
  "look": {
    "layout": "showcase",
    "type": "clean",
    "order": "product"
  },
  "price": {
    "currency": "USD",
    "regular": "$39",
    "regular_amount": "39",
    "regular_line": "$39 once",
    "sale": "",
    "sale_amount": "",
    "sale_name": "",
    "sale_ends": "",
    "sale_last_day": "",
    "sale_line_format": "{name}: {sale} once through {last_day}. Then {regular}.",
    "sale_line_short_format": "{name}: {sale} once through {last_day}. Then {regular}.",
    "countdown_format": "{left} left",
    "refund_days": "30"
  },
  "requirements": {
    "mac": "",
    "win": "",
    "phone": "",
    "short": ""
  },
  "size": "",
  "hub": {
    "base": "https://kerr-affiliate-hub.kerrco.workers.dev",
    "slug": "adplaybook"
  },
  "downloads": {
    "mac": "",
    "win": ""
  },
  "cost_compare": {
    "rival": "",
    "price_amount": "",
    "currency_symbol": "$",
    "period": "a year",
    "years": "5",
    "source_url": "",
    "read": "",
    "format": "{rival} is {price} {period}, so {total} over {years} years ({source}, read {read})."
  },
  "store": {
    "url": "",
    "name": ""
  },
  "signup": {
    "endpoint": "https://kerr-subscribe.kerrco.workers.dev/",
    "ok": "You’re on the list.",
    "fail": "Sign-up failed. Please try again.",
    "bad_email": "Enter your email address."
  },
  "send_link": {
    "title": "",
    "text": "",
    "shared": "",
    "copied": "",
    "other": "",
    "copy": "",
    "email": "",
    "sms": ""
  }
} /* config:end */;
