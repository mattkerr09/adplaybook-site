#!/usr/bin/env python3
"""Build the rival pages from dated plan reads."""

import argparse
from datetime import date, datetime, timezone
from html import escape
import json
from pathlib import Path
import re
from runpy import run_path
from string import Template
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1] / "site"
BASE = "https://adplaybook.app/vs/"
PRO_PRICE = "$39 once"
CHROME = run_path(str(HERE.parent / "build_chrome.py"))
SALE_NOTE = "This was a sale price on the day we read it. Check their page for today's price."
SCOPE = """  <h2>About these plan guides</h2>
  <p>We read the listed plans and prices on the dates shown.</p>"""
ADPLAYBOOK_PLANS = f"""  <h2 id="adplaybook-plans">AdPlaybook plans</h2>
  <div class="tbl-wrap">
    <table aria-labelledby="adplaybook-plans">
      <thead><tr><th scope="col">Plan</th><th scope="col">Price</th><th scope="col">What you get</th></tr></thead>
      <tbody>
        <tr><th scope="row">Free</th><td>Free</td><td>Make picture and motion ads from your website and product photos. See where each line of ad text came from on your site.</td></tr>
        <tr><th scope="row">Pro</th><td>{PRO_PRICE}</td><td>One Pro key covers up to 3 computers at a time.</td></tr>
      </tbody>
    </table>
  </div>
  <p>AdPlaybook is still in development. Get one email when AdPlaybook is ready.</p>
  <p><a class="btn btn-primary" href="/download/#sub-form">Email me at launch</a></p>"""


def read_day(rival):
    return datetime.strptime(rival["read_at"], "%Y-%m-%dT%H:%M:%SZ").date()


def display_day(day):
    return f"{day.day} {day:%B %Y}"


def index_content(rivals):
    links = "\n".join(
        f'    <li><a href="/vs/{slug}/">{escape(rival["name"])} plan guide</a></li>'
        for slug, rival in rivals.items()
    )
    return f"""  <h1>AdPlaybook and other ad makers</h1>
  <ul>
{links}
  </ul>
{SCOPE}"""


def rival_content(rival, day, faq):
    name = escape(rival["name"])
    url = escape(rival["pricing_url"])
    plans = rival["plans"]
    rows = []
    for plan in plans:
        price = escape(plan["price"])
        if plan.get("sale_on_read_date"):
            price += "<br><small>Sale price</small>"
        rows.append(
            f'        <tr><th scope="row">{escape(plan["name"])}</th>'
            f'<td data-rival-price="{escape(plan["name"])}">{price}</td><td>{escape(plan["billing_basis"])}</td></tr>'
        )
    plan_rows = "\n".join(rows)
    sale_note = (
        f"\n  <p>{SALE_NOTE}</p>" if any(plan.get("sale_on_read_date") for plan in plans) else ""
    )
    faq_rows = "\n".join(
        f"    <details><summary>{escape(question)}</summary><p>{escape(answer)}</p></details>"
        for question, answer in faq
    )
    return f"""  <h1>{name} and AdPlaybook</h1>
  <p class="lede">Find the plans listed by {name} on the date below. AdPlaybook makes picture and motion ads from your website and product photos.</p>
  <h2>{name} plans</h2>
  <div class="tbl-wrap">
    <table>
      <caption><a href="{url}" rel="nofollow noopener">Read on <time datetime="{day}">{display_day(day)}</time></a></caption>
      <thead><tr><th scope="col">Plan</th><th scope="col">Price</th><th scope="col">Billing</th></tr></thead>
      <tbody>
{plan_rows}
      </tbody>
    </table>
  </div>{sale_note}
{ADPLAYBOOK_PLANS}
{SCOPE}
  <h2>Questions</h2>
  <div class="faq">
{faq_rows}
  </div>"""


def schema_script(data):
    block = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/")
    return f'<script type="application/ld+json">\n{block}\n</script>'


def render_pages(rivals, dates):
    template = Template((HERE / "page.html").read_text(encoding="utf-8"))
    kit = run_path(str(HERE.parent / "jsonld.py"))
    config = kit["load_config"](SITE / "site-config.js")

    def render(title, description, canonical, day, content, faq=()):
        # The kit stamps the page graph. This builder owns the separate FAQ block.
        faq_schema = ""
        if faq:
            faq_schema = schema_script({
                "@context": "https://schema.org",
                "@type": "FAQPage",
                "@id": canonical + "#faq",
                "mainEntity": [
                    {"@type": "Question", "name": question,
                     "acceptedAnswer": {"@type": "Answer", "text": answer}}
                    for question, answer in faq
                ],
            }) + "\n"
        route = canonical.removeprefix("https://adplaybook.app")
        page = template.substitute(
            title=escape(title), description=escape(description),
            canonical=escape(canonical), checked_at=day, checked_date=display_day(day),
            content=content, faq_schema=faq_schema,
            header=CHROME["header"](route), footer=CHROME["footer"](),
        )
        reader = kit["PageReader"]()
        reader.feed(page)
        values = kit["Values"](config, datetime(day.year, day.month, day.day, tzinfo=timezone.utc))
        script = schema_script(kit["graph"]("page", config, values, reader))
        return kit["BEGIN"].sub(
            lambda _: f"<!-- jsonld:begin page -->\n{script}\n<!-- jsonld:end -->", page, count=1
        )

    names = [rival["name"] for rival in rivals.values()]
    name_list = ", ".join(names[:-1]) + " and " + names[-1]
    yield "vs/index.html", render(
        "AdPlaybook and other ad makers | Plan guides",
        f"Find dated plan details for {name_list}. Each guide links to the source and explains what AdPlaybook offers.",
        BASE, max(dates.values()), index_content(rivals),
    )
    for slug, rival in rivals.items():
        name, day = rival["name"], dates[slug]
        faq = (
            (f"Where did you read the {name} prices?",
             f"We read them on the {name} pricing page on {display_day(day)}."),
            ("Will I need a subscription for AdPlaybook Pro?",
             f"No. AdPlaybook Pro will cost {PRO_PRICE}."),
            ("Can I get AdPlaybook now?",
             "AdPlaybook is still in development. You can sign up for an email when it is ready."),
        )
        yield f"vs/{slug}/index.html", render(
            f"{name} and AdPlaybook | Plan details",
            f"See the plans we read on the {name} pricing page and when we read them. Find out what comes with AdPlaybook Free and Pro.",
            BASE + slug + "/", day, rival_content(rival, day, faq), faq,
        )


def ship_day(value):
    try:
        day = date.fromisoformat(value)
        if value == day.isoformat():
            return day
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("expected YYYY-MM-DD")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check for missing or changed pages")
    parser.add_argument("--ship-date", type=ship_day, help="check that each rival was read on YYYY-MM-DD")
    args = parser.parse_args()
    rivals = json.loads((HERE / "rivals.json").read_text(encoding="utf-8"))
    dates = {}
    for slug, rival in rivals.items():
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            parser.error(f"invalid rival slug: {slug}")
        try:
            dates[slug] = read_day(rival)
        except (KeyError, TypeError, ValueError):
            parser.error(f'{rival["name"]}: expected read_at in UTC as YYYY-MM-DDTHH:MM:SSZ')

    if args.ship_date is not None:
        stale = [slug for slug, day in dates.items() if day != args.ship_date]
        for slug in stale:
            print(f'{rivals[slug]["name"]}: read on {dates[slug]}, expected {args.ship_date}')
        if stale:
            return 1
        print(f"All {len(rivals)} rivals read on {args.ship_date}")
        if not args.check:
            return 0

    pages = list(render_pages(rivals, dates))
    changed = []
    for relative, page in pages:
        path = SITE / relative
        content = page.encode("utf-8")
        if path.is_file() and path.read_bytes() == content:
            continue
        changed.append(relative)
        if args.check:
            print(f"out of date: site/{relative}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".vs-build-", dir=path.parent) as folder:
            staged = Path(folder) / path.name
            staged.write_bytes(content)
            staged.replace(path)
        print(f"wrote site/{relative}")
    if not changed:
        print(f"All {len(pages)} comparison pages are up to date")
    return int(args.check and bool(changed))


if __name__ == "__main__":
    raise SystemExit(main())
