"""Render release copy from the checked-in launch pages."""

from datetime import date
from html import escape
import re


WINDOWS_PENDING = (
    "The Windows x64 version is not out yet. It needs a 64-bit PC and the Microsoft WebView2 Runtime. "
    "Windows 10 (version 1709 or later) or Windows 11, the versions Microsoft lists for the "
    "WebView2 Runtime that AdPlaybook needs. We are confirming AdPlaybook itself on a real Windows PC."
)
WINDOWS_RELEASED = (
    "The Windows x64 version needs a 64-bit PC and the Microsoft WebView2 Runtime. "
    "Microsoft lists Windows 10 version 1709 or later and Windows 11 for the WebView2 Runtime."
)
PRICE = '<span data-cfg="price.regular_line">$39 once</span>'
DOWNLOAD = '<p><a class="btn btn-primary" href="/download/">Download AdPlaybook</a></p>'
SIGNUP = re.compile(
    r'^([ ]*)<div class="(?:buy-block|wrap sub-wrap)">\n[ ]*<form id="sub-form"[^>]*>'
    r'.*?</form>(?:\n[ ]*<noscript>.*?</noscript>)?\n\1</div>\n',
    re.M | re.S,
)


def buy_link(source):
    return f'<a class="btn btn-primary" href="/buy/?src={source}">Buy Pro</a>'


def downloads(config):
    app = config["app"]
    day = date.fromisoformat(app["release_date"])
    label = f"{day:%B} {day.day}, {day.year}"
    mac_url = escape(config["downloads"]["mac"])
    win_url = escape(config["downloads"]["win"])
    mac_size = escape(config["download_sizes"]["mac"])
    win_size = escape(config["download_sizes"]["win"])
    version = escape(app["version"])
    return f"""<section aria-labelledby="installers-title">
    <h2 id="installers-title">Installers</h2>
    <p>Version <span data-cfg="app.version">{version}</span>. Released <time datetime="{day}">{label}</time>.</p>
    <p><a class="btn btn-primary" href="{mac_url}" rel="nofollow noopener">Download for Mac</a> ·
      <span data-cfg="download_sizes.mac">{mac_size}</span></p>
    <p><a class="btn btn-primary" href="{win_url}" rel="nofollow noopener">Download for Windows</a> ·
      <span data-cfg="download_sizes.win">{win_size}</span></p>
  </section>"""


def page_copy(route, page, config, signup_endpoint):
    if signup_endpoint:
        page = page.replace(f" {signup_endpoint};", ";").replace("connect-src;", "connect-src 'self';")
    if route == "/" or route.startswith("/vs/"):
        return page
    if route == "/download/":
        page = page.replace(
            "AdPlaybook is still in development. See which Macs it is being built for, "
            "where the Windows version stands, and how to get the launch email.",
            "Download AdPlaybook for Mac with Apple silicon or Windows x64. See both installer sizes and what you need to run the app.",
        ).replace(
            '<h1>Get AdPlaybook when it’s ready</h1>\n  <p class="lede">AdPlaybook is still in development.</p>',
            '<h1>Download AdPlaybook</h1>\n  <p class="lede">Choose the installer for your computer.</p>',
        )
    elif route == "/buy/":
        page = page.replace("AdPlaybook Pro | Launch and purchase status", "Buy AdPlaybook Pro | One-time purchase").replace(
            "AdPlaybook Pro goes on sale with the app. Sign up to hear when it is ready and find out what you can save with Pro.",
            "Buy AdPlaybook Pro to save clean picture and video ads in every export size. One Pro key covers up to 3 computers at a time.",
        )
    elif route == "/pricing/":
        page = page.replace("Pro saves the clean files and will cost", "Pro saves the clean files. Pro costs")
        page = page.replace("  <p>Pro goes on sale with the app.</p>\n", "")
    elif route == "/free-vs-pro/":
        page = page.replace("When AdPlaybook comes out, Free will let you", "Free lets you")
        page = page.replace("Pro will let you save the clean files.", "Pro lets you save the clean files.")
        page = page.replace("Pro will save clean picture and motion ads", "Pro saves clean picture and motion ads")
        page = page.replace(f"<li>Pro will cost {PRICE}.</li>",
                            f"<li>Pro costs {PRICE}. {buy_link('free-vs-pro')}</li>")
    elif route == "/contact/":
        page = page.replace("Check when Pro goes on sale", "Buy Pro")
    elif route == "/support/":
        page = page.replace('For an email when the app is ready, <a href="/download/">sign up for launch news</a>.',
                            '<a href="/download/">Download AdPlaybook</a> for Mac or Windows.')
    elif route == "/privacy/":
        page = page.replace("and what the launch signup sends.", "and what this website sends.").replace(
            "    <p>If you sign up for the launch email, the form sends your email address to kerr-subscribe.kerrco.workers.dev.</p>\n", "",
        ).replace(
            "When sales open, checkout links go through kerr-affiliate-hub.kerrco.workers.dev.",
            "The checkout opens when you choose to buy Pro. The installer link opens when you choose a download.",
        )
    elif route == "/learn/pay-once-ai-ad-maker-windows/":
        page = page.replace(
            f"AdPlaybook is still in development. The Windows x64 version is not out yet. Pro will cost {PRICE} "
            'when it goes on sale. Check <a href="/download/">the launch page</a> for availability. '
            "If you need a Windows file today, use a released tool you can try before paying.",
            f'Try the <a href="/download/">Windows x64 download</a> on your own PC before you pay. Pro costs {PRICE}.',
        ).replace(
            "The Windows x64 version is not out yet. AdPlaybook is still in development.",
            "Yes. The Windows x64 version needs a 64-bit PC and the Microsoft WebView2 Runtime.",
        )

    if route in {"/download/", "/support/"}:
        page = page.replace(WINDOWS_PENDING, WINDOWS_RELEASED)
    if route in {"/about/", "/buy/", "/download/", "/free-vs-pro/", "/pricing/", "/tools/ad-size-checker/"}:
        if route == "/download/":
            action = downloads(config)
        elif route == "/pricing/":
            action = f"<p>{buy_link('pricing')}</p>"
        elif route == "/buy/":
            action = ""
        elif route == "/tools/ad-size-checker/":
            action = (
                '<section class="wrap sub-wrap" aria-labelledby="make-ads-title">\n'
                '  <h2 id="make-ads-title">Make ads with AdPlaybook</h2>\n'
                '  <p>AdPlaybook makes ads from your product photos and website. '
                'Look for the rows marked AdPlaybook export size.</p>\n'
                f"  {DOWNLOAD}\n</section>"
            )
        else:
            action = DOWNLOAD
        page = SIGNUP.sub(lambda match: match[1] + action + "\n" if action else "", page)

    return (page.replace("AdPlaybook is still in development. It is being built to make ", "AdPlaybook makes ")
            .replace("AdPlaybook is still in development. It's being built to make ", "AdPlaybook makes ")
            .replace("AdPlaybook is still in development. Its models", "AdPlaybook’s models")
            .replace(" AdPlaybook is still in development.</p>", "</p>")
            .replace("AdPlaybook is still in development. ", "")
            .replace(" is being built to make ", " makes ")
            .replace(", so use your ads manager", ". Use your ads manager")
            .replace("YouTube Shorts, and you ", "YouTube Shorts. You ")
            .replace("YouTube Shorts, and LinkedIn ads", "YouTube Shorts. LinkedIn ads")
            .replace("YouTube Shorts, and Pinterest ads", "YouTube Shorts. Pinterest ads")
            .replace("YouTube Shorts, and X ads", "YouTube Shorts. X ads")
            .replace("Free will let you ", "Free lets you ")
            .replace("Pro will cost ", "Pro costs ")
            .replace(" when the app goes on sale.", ".")
            .replace('See <a href="/download/">the launch page</a> for availability.',
                     '<a href="/download/">Download AdPlaybook</a>.')
            .replace('<a href="/download/">the launch page</a> for availability.',
                     '<a href="/download/">the Download page</a> to get the app.'))


def build(root, config, signup_endpoint):
    if config["app"].get("released") is not True:
        return
    for path in sorted(root.rglob("*.html")):
        route = "/" + path.relative_to(root).as_posix().removesuffix("index.html")
        source = path.read_text(encoding="utf-8")
        released = page_copy(route, source, config, signup_endpoint)
        if source != released:
            path.write_text(released, encoding="utf-8")
    checker = root / "tools/ad-size-checker/page.mjs"
    source = checker.read_text(encoding="utf-8")
    released = source.replace('element("sub-form").hidden = false;\n', "")
    if source != released:
        checker.write_text(released, encoding="utf-8")
