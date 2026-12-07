/* Shared page controls. Edit site-config.js and run site-tools/build_chrome.py to refresh the config. */
/* shared-config:begin */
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
/* shared-config:end */

/* == component: sale-bar == */
(function () {
  if (window.__kitSale) return; window.__kitSale = true;
  var root = document.documentElement, bar = document.querySelector('[data-sale-bar]');
  function fit() { root.style.setProperty('--kc-bar-h', (bar && bar.offsetHeight ? bar.offsetHeight : 0) + 'px'); }
  if (bar && window.ResizeObserver) new ResizeObserver(fit).observe(bar);
  document.addEventListener('click', function (e) {
    if (!e.target.closest || !e.target.closest('.sb-x')) return;
    root.classList.add('sale-dismissed'); fit();
    try { localStorage.setItem('kit-sale-dismissed', String(Date.now())); } catch (err) {}
  });
})();

/* == component: nav == */
(function () {
  if (window.__kitNav) return; window.__kitNav = true;
  document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest ? e.target.closest('.nav-menu-panel a') : null;
    if (a) { var d = a.closest('details'); if (d) d.open = false; }
    // The skip link must move focus into main, not only scroll: main is not focusable on its own.
    var skip = e.target && e.target.closest ? e.target.closest('a.skip[href^="#"]') : null;
    var target = skip && document.getElementById(skip.getAttribute('href').slice(1));
    if (target) {
      if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1');
      target.focus();
    }
  });
  // Escape closes the open phone menu and gives focus back to its button.
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    var d = document.querySelector('details.nav-menu[open]');
    if (!d) return;
    d.open = false;
    var s = d.querySelector('summary');
    if (s) s.focus();
  });
})();

/* == component: button-block == */
(function () {
  if (window.__kitCfg) return; window.__kitCfg = true;
  var C = window.SITE_CONFIG; if (!C) return;
  var P = C.price || {}, H = C.hub || {};
  var ends = Date.parse(P.sale_ends || '');
  function now() { return typeof window.__kcNow === 'number' ? window.__kcNow : Date.now(); }
  function live() { return !!P.sale && !isNaN(ends) && now() < ends; }
  function each(sel, fn) { Array.prototype.forEach.call(document.querySelectorAll(sel), fn); }
  function get(path) { return path.split('.').reduce(function (o, k) { return o == null ? o : o[k]; }, C); }
  function fmt(s, map) { return String(s || '').replace(/\{(\w+)\}/g, function (m, k) { return map[k] != null ? map[k] : m; }); }
  function val(key) {
    if (key === 'sale_line') return fmt(P.sale_line_format, { name: P.sale_name, sale: P.sale, last_day: P.sale_last_day, regular: P.regular });
    if (key === 'sale_line_short') return fmt(P.sale_line_short_format, { name: P.sale_name, sale: P.sale, last_day: P.sale_last_day, regular: P.regular });
    if (key === 'price_line') return live() ? val('sale_line') : P.regular_line;
    if (key === 'price_now') return live() ? P.sale : P.regular;
    return get(key);
  }
  function hub(kind, src, to) {
    var u = H.base + '/' + kind + '/' + H.slug + '?src=' + encodeURIComponent(src);
    return to ? u + '&to=' + encodeURIComponent(to) : u;
  }
  function plat() { return document.documentElement.classList.contains('win') ? 'win' : 'mac'; }
  function left() {
    var ms = ends - now(), d = Math.floor(ms / 864e5), h = Math.floor(ms % 864e5 / 36e5), m = Math.ceil(ms / 6e4);
    return ms < 36e5 ? m + (m === 1 ? ' minute' : ' minutes') : d + (d === 1 ? ' day ' : ' days ') + h + (h === 1 ? ' hour' : ' hours');
  }
  function costLine(el) {
    var K = C.cost_compare || {};
    var n = parseFloat(K.price_amount), y = parseInt(K.years, 10);
    if (!K.rival || isNaN(n) || !y) { el.hidden = true; el.textContent = ''; return; }
    var sym = K.currency_symbol || '', a = document.createElement('a');
    a.href = K.source_url; a.rel = 'nofollow noopener'; a.textContent = String(K.source_url).replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '');
    var parts = fmt(K.format, { rival: K.rival, price: sym + n.toLocaleString('en-US'), period: K.period, years: y,
      total: sym + (n * y).toLocaleString('en-US'), read: K.read, source: '\u0000' }).split('\u0000');
    el.textContent = parts[0]; el.appendChild(a); el.appendChild(document.createTextNode(parts[1] || '')); el.hidden = false;
  }
  var timer;
  function apply() {
    each('[data-cost-compare]', costLine);
    var on = live();
    document.documentElement.classList.toggle('sale-live', on);
    each('[data-cfg]', function (el) { var v = val(el.getAttribute('data-cfg')); if (typeof v === 'string' && v) el.textContent = v; });
    each('[data-sale-only]', function (el) { el.hidden = !on; });
    each('[data-sale-countdown]', function (el) { if (on) el.textContent = fmt(P.countdown_format, { left: left() }); });
    each('[data-dl][data-src]', function (el) {
      var k = el.getAttribute('data-dl'); if (k === 'auto' || !k) k = plat();
      var to = (C.downloads || {})[k]; if (to) { el.href = hub('dl', el.getAttribute('data-src'), to); el.rel = 'nofollow noopener'; }
    });
    each('[data-buy][data-src]', function (el) { el.href = hub('buy', el.getAttribute('data-src')); el.rel = 'nofollow noopener'; });
    each('[data-store][data-src]', function (el) { if (C.store && C.store.url) { el.href = hub('dl', el.getAttribute('data-src'), C.store.url); el.rel = 'nofollow noopener'; } });
    if (!on && timer) { clearInterval(timer); timer = null; }
  }
  function start() { apply(); if (live()) timer = setInterval(apply, 60000); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();

/* == component: platform == */
(function () {
  if (window.__kitSend) return; window.__kitSend = true;
  var C = window.SITE_CONFIG || {}, S = C.send_link || {}, site = (C.site && C.site.url) || location.origin;
  function ev(name, props) { try { if (window.plausible) window.plausible(name, { props: props }); } catch (e) {} }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; }
  function copy(t, done) {
    try { if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(t).then(function () { done(true); }, function () { done(false); }); return; } } catch (e) {}
    done(false);
  }
  function box(b, url, say, full) {
    var to = b.getAttribute('data-send-box'), host = (to && document.getElementById(to)) || (b.closest && b.closest('p')) || b;
    var s = host.nextElementSibling;
    if (!s || !s.classList.contains('sendlink')) {
      s = el('div', 'sendlink'); s.setAttribute('role', 'group');
      s.appendChild(el('p', 'sendlink-msg')).setAttribute('role', 'status');
      s.appendChild(el('p', 'sendlink-url'));
      var w = s.appendChild(el('p', 'sendlink-ways'));
      var c = w.appendChild(el('button', 'btn btn-ghost', S.copy)); c.type = 'button';
      c.addEventListener('click', function () { copy(url, function (ok) { s.firstChild.textContent = ok ? S.copied : S.other; ev('Send Link Result', { result: ok ? 'copy' : 'copy-failed' }); }); });
      w.appendChild(el('a', 'btn btn-ghost', S.email));
      w.appendChild(el('a', 'btn btn-ghost', S.sms));
      host.parentNode.insertBefore(s, host.nextSibling);
    }
    var links = s.querySelectorAll('.sendlink-ways a');
    links[0].href = 'mailto:?subject=' + encodeURIComponent(S.title || '') + '&body=' + encodeURIComponent((S.text || '') + '\n\n' + url);
    links[1].href = 'sms:?&body=' + encodeURIComponent((S.text || '') + ' ' + url);
    s.firstChild.textContent = say;
    s.querySelector('.sendlink-url').textContent = url;
    s.querySelector('.sendlink-url').hidden = !full;
    s.querySelector('.sendlink-ways').hidden = !full;
  }
  function send(b) {
    var url = site.replace(/\/$/, '') + location.pathname + '?utm_source=phone-share&utm_medium=share';
    var data = { title: S.title, text: S.text, url: url };
    ev('Send Link', { where: b.getAttribute('data-send-link') || 'page' });
    if (typeof navigator.share === 'function') {
      navigator.share(data).then(function () { box(b, url, S.shared, false); ev('Send Link Result', { result: 'shared' }); },
        function () { box(b, url, S.other, true); ev('Send Link Result', { result: 'cancelled' }); });
      return;
    }
    copy(url, function (ok) { box(b, url, ok ? S.copied : S.other, true); ev('Send Link Result', { result: ok ? 'copied' : 'copy-failed' }); });
  }
  document.addEventListener('click', function (e) {
    var b = e.target && e.target.closest ? e.target.closest('[data-send-link]') : null;
    if (b) send(b);
  });
})();

/* == component: ba == */
(function () {
  if (window.__kitBa) return; window.__kitBa = true;
  var still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  Array.prototype.forEach.call(document.querySelectorAll('.ba'), function (ba) {
    var range = ba.querySelector('.ba-range');
    if (!range) return;
    function put(v) { ba.style.setProperty('--x', Math.max(0, Math.min(100, v)) + '%'); }
    range.addEventListener('input', function () { put(parseFloat(range.value)); });
    put(parseFloat(range.value));
    var period = parseFloat(ba.getAttribute('data-sweep'));
    if (period > 0 && !still && window.requestAnimationFrame) {
      var held = false, seen = true, t0 = null, x0 = parseFloat(range.value);
      var hold = function () { held = true; ba.classList.remove('sweeping'); };
      ['pointerdown', 'touchstart', 'keydown', 'focusin', 'wheel'].forEach(function (n) { ba.addEventListener(n, hold, { passive: true }); });
      if ('IntersectionObserver' in window) new IntersectionObserver(function (es) { seen = es[0].isIntersecting; }).observe(ba);
      ba.classList.add('sweeping');
      (function frame(t) {
        if (held) return;
        if (t0 === null) t0 = t;
        if (seen) {
          var k = ((t - t0) % period) / period, v = x0 + 28 * Math.sin(2 * Math.PI * k);
          range.value = v.toFixed(1); put(v); ba.style.setProperty('--sweep', (k * 100).toFixed(1) + '%');
        } else t0 = t - (parseFloat(ba.style.getPropertyValue('--sweep')) || 0) / 100 * period;
        requestAnimationFrame(frame);
      })(performance.now());
    }
    var a = ba.querySelector('video.ba-after'), b = ba.querySelector('video.ba-before');
    if (!a || !b) return;
    a.addEventListener('timeupdate', function () { if (Math.abs(b.currentTime - a.currentTime) > 0.05) b.currentTime = a.currentTime; });
    a.addEventListener('play', function () { var p = b.play(); if (p && p.catch) p.catch(function () {}); });
    a.addEventListener('pause', function () { b.pause(); });
    var started = false;
    function start() {
      if (started) return; started = true;
      [a, b].forEach(function (v) {
        if (v.getAttribute('data-src')) { v.src = v.getAttribute('data-src'); v.load(); }
        if (still) { a.controls = true; return; }
        var p = v.play(); if (p && p.catch) p.catch(function (err) { if (err && err.name === 'NotAllowedError') a.controls = true; });
      });
    }
    function watch() {
      if (!('IntersectionObserver' in window)) { start(); return; }
      var io = new IntersectionObserver(function (es) {
        es.forEach(function (e) { if (e.isIntersecting) { start(); io.disconnect(); } });
      }, { rootMargin: '500px 0px' });
      io.observe(ba);
    }
    function later() { setTimeout(watch, 1200); }
    if (document.readyState === 'complete') later(); else window.addEventListener('load', later);
  });
})();

/* == component: demo-frame == */
(function () {
  if (window.__kitDemo) return; window.__kitDemo = true;
  var still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  Array.prototype.forEach.call(document.querySelectorAll('video[data-demo], video[data-play-in-view]'), function (v) {
    var loaded = false;
    function load() {
      if (loaded) return; loaded = true;
      Array.prototype.forEach.call(v.querySelectorAll('source[data-src]'), function (s) { s.src = s.getAttribute('data-src'); });
      if (v.getAttribute('data-src')) v.src = v.getAttribute('data-src');
      v.load();
    }
    if (v.getAttribute('data-poster') && !v.getAttribute('poster')) {
      if (document.readyState !== 'complete') { window.addEventListener('load', function () { setPoster(); }); }
      else setPoster();
    }
    function setPoster() {
      if (v.getAttribute('poster')) return;
      if ('IntersectionObserver' in window) {
        var po = new IntersectionObserver(function (es) {
          if (es[0].isIntersecting) { v.setAttribute('poster', v.getAttribute('data-poster')); po.disconnect(); }
        }, { rootMargin: '600px 0px' });
        po.observe(v);
      } else v.setAttribute('poster', v.getAttribute('data-poster'));
    }
    var t0 = parseFloat(v.getAttribute('data-start')) || 0;
    if (still || t0 > 0) v.loop = false;
    if (t0 > 0) {
      v.addEventListener('loadedmetadata', function () { if (v.currentTime < t0) v.currentTime = t0; });
      if (!still) v.addEventListener('ended', function () { v.currentTime = t0; var p = v.play(); if (p && p.catch) p.catch(function () {}); });
    }
    if (still) v.controls = true;
    if (!('IntersectionObserver' in window)) { load(); return; }
    new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (e.isIntersecting) { load(); if (!still) { var p = v.play(); if (p && p.catch) p.catch(function (err) { if (err && err.name === 'NotAllowedError') v.controls = true; }); } }
        else if (!v.paused) v.pause();
      });
    }, { threshold: 0.35 }).observe(v);
  });
})();

/* == component: app-window == */
(function () {
  if (window.__kitType) return; window.__kitType = true;
  var still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  Array.prototype.forEach.call(document.querySelectorAll('[data-type-out]'), function (box) {
    var caret = document.createElement('span'); caret.className = 'caret'; caret.setAttribute('aria-hidden', 'true');
    if (still || !('IntersectionObserver' in window)) { box.appendChild(caret); return; }
    var nodes = [], walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT), n;
    while ((n = walker.nextNode())) nodes.push({ node: n, text: n.nodeValue });
    var io = new IntersectionObserver(function (es) {
      if (!es[0].isIntersecting) return; io.disconnect();
      var minH = box.offsetHeight; box.style.minHeight = minH + 'px';
      nodes.forEach(function (o) { o.node.nodeValue = ''; });
      var i = 0, pos = 0;
      (function tick() {
        if (i >= nodes.length) { box.style.minHeight = ''; return; }
        var o = nodes[i]; pos = Math.min(o.text.length, pos + 6);
        o.node.nodeValue = o.text.slice(0, pos);
        if (o.node.parentNode) o.node.parentNode.appendChild(caret);
        if (pos >= o.text.length) { i++; pos = 0; }
        setTimeout(tick, 16);
      })();
    }, { threshold: 0.4 });
    io.observe(box);
  });
})();

/* == component: hero-check == */
(function () {
  if (window.__kitCheck) return; window.__kitCheck = true;
  function verdictText(value) {
    if (Array.isArray(value)) {
      var parts = [];
      for (var i = 0; i < value.length; i++) parts.push(verdictText(value[i]));
      return parts.join(',');
    }
    if (value == null) return '';
    if (typeof value === 'object' || typeof value === 'function') throw new TypeError('Invalid check verdict');
    return String(value);
  }
  Array.prototype.forEach.call(document.querySelectorAll('form.hero-check'), function (f) {
    var out = f.querySelector('.hero-check-result'), next = f.querySelector('.hero-check-next');
    var request = 0;
    f.addEventListener('submit', function (e) {
      if (typeof window.kitHeroCheck !== 'function') return;
      e.preventDefault();
      var v = f.querySelector('input').value.trim(); if (!v) return;
      var current = ++request; next.hidden = true;
      out.hidden = false; out.querySelector('.hc-status').textContent = f.getAttribute('data-running');
      out.querySelector('.hc-items').textContent = ''; out.querySelector('.hc-summary').textContent = '';
      try { if (window.plausible) window.plausible('Hero Check'); } catch (err) {}
      Promise.resolve().then(function () { return window.kitHeroCheck(v); }).then(function (r) {
        if (current !== request) return;
        var items = r.items == null ? [] : r.items;
        if (!Array.isArray(items)) throw new TypeError('Invalid check items');
        var list = document.createDocumentFragment();
        for (var i = 0; i < items.length; i++) {
          var it = items[i];
          if (!Array.isArray(it) || it.length !== 2 || typeof it[0] !== 'string') {
            throw new TypeError('Invalid check item');
          }
          var li = document.createElement('li'), b = document.createElement('strong');
          li.textContent = it[0]; b.textContent = verdictText(it[1]); li.appendChild(b); list.appendChild(li);
        }
        out.querySelector('.hc-status').textContent = r.status || '';
        out.querySelector('.hc-items').appendChild(list);
        out.querySelector('.hc-summary').textContent = r.summary || '';
        next.hidden = false;
      }).catch(function () {
        if (current === request) out.querySelector('.hc-status').textContent = f.getAttribute('data-failed');
      });
    });
  });
})();

/* == component: cost-bars == */
(function () {
  if (window.__kitCost) return; window.__kitCost = true;
  Array.prototype.forEach.call(document.querySelectorAll('[data-cost]'), function (box) {
    var bars = box.querySelectorAll('.cost-bar[data-amount]'), max = 0;
    Array.prototype.forEach.call(bars, function (b) { max = Math.max(max, parseFloat(b.getAttribute('data-amount')) || 0); });
    if (!max) return;
    Array.prototype.forEach.call(bars, function (b) {
      b.style.setProperty('--p', ((parseFloat(b.getAttribute('data-amount')) || 0) / max * 100).toFixed(1) + '%');
    });
  });
})();

/* == component: final-footer == */
(function () {
  if (window.__kitSub) return; window.__kitSub = true;
  var f = document.getElementById('sub-form'); if (!f) return;
  var C = (window.SITE_CONFIG || {}).signup || {}, msg = f.querySelector('.sub-msg'), go = f.querySelector('button');
  // Show our own error in the status line, linked to the field, instead of the browser's bubble.
  f.noValidate = true;
  if (msg && !msg.id) msg.id = 'sub-msg';
  f.addEventListener('submit', function (e) {
    e.preventDefault();
    var email = (f.email.value || '').trim();
    if (email.indexOf('@') < 1 || !f.email.checkValidity()) {
      msg.textContent = C.bad_email || ''; msg.className = 'sub-msg is-bad';
      f.email.setAttribute('aria-invalid', 'true'); f.email.setAttribute('aria-describedby', msg.id);
      f.email.focus(); return;
    }
    f.email.removeAttribute('aria-invalid');
    go.disabled = true; msg.textContent = ''; msg.className = 'sub-msg';
    var body = new URLSearchParams(new FormData(f)); body.set('site', location.hostname);
    fetch(C.endpoint || f.action, { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body: body })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return r.ok && d && d.ok === true; }); })
      .then(function (ok) {
        if (ok) { f.querySelector('.sub-row').hidden = true; msg.textContent = C.ok || ''; try { if (window.plausible) window.plausible('Monthly Signup'); } catch (e) {} return; }
        msg.textContent = C.fail || ''; msg.className = 'sub-msg is-bad'; go.disabled = false;
      }, function () { msg.textContent = C.fail || ''; msg.className = 'sub-msg is-bad'; go.disabled = false; });
  });
  if (!f.hasAttribute('data-signup-manual')) f.hidden = false;
})();

/* == component: found-question == */
(function () {
  if (window.__kitFound) return; window.__kitFound = true;
  var H = (window.SITE_CONFIG || {}).hub || {};
  Array.prototype.forEach.call(document.querySelectorAll('[data-found-box]'), function (box) {
    box.addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('[data-found]'); if (!b) return;
      var u = H.base + '/found/' + H.slug + '?a=' + encodeURIComponent(b.getAttribute('data-found')) + (e.isTrusted ? '&ct=1' : '');
      try { fetch(u, { method: 'POST', mode: 'cors', credentials: 'omit', keepalive: true }).catch(function () {}); } catch (err) {}
      box.querySelector('.found-row').hidden = true;
      box.querySelector('.found-done').textContent = box.getAttribute('data-done') || '';
    });
  });
})();

/* == component: reveal-countup == */
(function () {
  if (window.__kitReveal) return; window.__kitReveal = true;
  var still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var els = document.querySelectorAll('.rv'), counts = document.querySelectorAll('[data-count-to]');
  function show(el) { el.classList.add('in'); if (!el._rvd) el._rvd = setTimeout(function () { el.classList.add('rvd'); }, 1150); }
  function count(el) {
    var to = el.getAttribute('data-count-to'), n = parseFloat(String(to).replace(/,/g, ''));
    if (isNaN(n) || el._counted) return; el._counted = true;
    var dec = (String(to).split('.')[1] || '').length, comma = String(to).indexOf(',') > -1, t0 = null;
    function out(v) { var s = v.toFixed(dec); return comma ? s.replace(/\B(?=(\d{3})+(?!\d))/g, ',') : s; }
    function step(t) { if (t0 === null) t0 = t; var k = Math.min(1, (t - t0) / 1200), e = 1 - Math.pow(1 - k, 3);
      el.textContent = out(n * e); if (k < 1) requestAnimationFrame(step); else el.textContent = to; }
    requestAnimationFrame(step);
  }
  if (still || !('IntersectionObserver' in window)) { Array.prototype.forEach.call(els, show); return; }
  var seen = 0;
  var io = new IntersectionObserver(function (es) {
    es.forEach(function (e) { if (e.isIntersecting) { seen++; show(e.target); io.unobserve(e.target); } });
  }, { rootMargin: '0px 0px -8% 0px', threshold: 0.05 });
  Array.prototype.forEach.call(els, function (el) { io.observe(el); });
  setTimeout(function () { if (!seen) Array.prototype.forEach.call(els, show); }, 2500);
  var co = new IntersectionObserver(function (es) {
    es.forEach(function (e) { if (e.isIntersecting) { count(e.target); co.unobserve(e.target); } });
  }, { threshold: 0.6 });
  Array.prototype.forEach.call(counts, function (el) { co.observe(el); });
})();
