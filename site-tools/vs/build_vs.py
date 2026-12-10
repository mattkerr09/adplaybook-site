#!/usr/bin/env python3
"""Build the rival pages from dated plan reads."""

import argparse
from datetime import date, datetime, timezone
from decimal import Decimal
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
INDEX_FAQ = (
    ("Why show 12 months for monthly plans?",
     "It gives you a common span to plan around. Twelve monthly payments at an unchanged rate and one yearly bill can have the same total while coming due at different times."),
    ("Can I compare credit counts across tools?",
     "Find out what each tool charges credits for first. A total credit count does not tell you how many finished ads you can make, especially if you need to redo a draft."),
    ("How should I compare free access?",
     "Check what you can finish before you pay. For example, previewing a draft and taking a clean file into an ad account are different steps. Look for a time limit if the offer is a trial."),
    ("Do these guides rank the ads the tools make?",
     "We read the pricing pages. To judge the output for your business, try the same product page and photos in each tool and check the text and files you get back."),
)


def read_day(rival):
    return datetime.strptime(rival["read_at"], "%Y-%m-%dT%H:%M:%SZ").date()


def display_day(day):
    return f"{day.day} {day:%B %Y}"


def question_section(faq):
    rows = "\n".join(
        f"    <details><summary>{escape(question)}</summary><p>{escape(answer)}</p></details>"
        for question, answer in faq
    )
    return f"""  <h2>Questions</h2>
  <div class="faq">
{rows}
  </div>"""


def index_content(rivals, pro_price, link):
    rows = "\n".join(
        f'        <tr><th scope="row"><a href="/vs/{slug}/">{escape(rival["name"])}</a></th>'
        f'<td>{escape(rival["guide_note"])}</td></tr>'
        for slug, rival in rivals.items()
    )
    return f"""  <h1>AdPlaybook and other ad makers</h1>
  <p class="lede">Use these guides to compare how ad tools charge. Each guide shows when we read the plans, links to the source and works out 12 months at the listed rates.</p>
  <h2 id="plan-guides">Pick a guide by how you work</h2>
  <div class="tbl-wrap" tabindex="0" role="region" aria-labelledby="plan-guides">
    <table>
      <thead><tr><th scope="col">Plan guide</th><th scope="col">What to compare</th></tr></thead>
      <tbody>
{rows}
      </tbody>
    </table>
  </div>
  <h2>Work through a real batch</h2>
  <p>Say you make a fresh set of ads when a product range changes. Write down how many drafts you need for one batch and how many you'll send to the ad platform. For a tool with credits, check which of those steps use credits and what happens to any credits left over. For a price per person, count the people who need their own access.</p>
  <p>AdPlaybook is for people who have a product page and photos ready and want picture or motion ads with a source for each line of copy. Free is for making and previewing drafts. {pro_price} to export clean files. A Pro key works on up to 3 computers at a time. If you skip making ads for a month, there is no Pro bill for that month.</p>
{link}
{question_section(INDEX_FAQ)}"""


def annual_math(plan):
    """Extend the listed monthly rate over twelve months in the same currency."""
    price = plan["price"]
    amount = Decimal(0) if price == "Free" else Decimal(price.split("$")[-1].replace(",", ""))
    prefix = "From " if price.startswith("From ") else ""
    return f"{prefix}{amount:,} × 12 = {amount * 12:,}"


def rival_content(rival, day, pro_price, link):
    name = escape(rival["name"])
    url = escape(rival["pricing_url"])
    plans = rival["plans"]
    rows = []
    for plan in plans:
        listed_price = escape(plan["price"])
        if plan.get("sale_on_read_date"):
            listed_price += "<br><small>Promotional rate</small>"
        plan_name = escape(plan["name"])
        rows.append(
            f'        <tr><th scope="row">{plan_name}</th>'
            f'<td data-rival-price="{plan_name}">{listed_price}</td><td>{escape(plan["billing_basis"])}</td>'
            f'<td data-rival-annual="{plan_name}">{annual_math(plan)}</td></tr>'
        )
    plan_rows = "\n".join(rows)
    plan_notes = "\n".join(
        f'    <li><strong>{escape(plan["name"])}</strong>. {escape(plan["use"])}</li>' for plan in plans
    )
    return f"""  <h1>{name} and AdPlaybook</h1>
  <p class="lede">{escape(rival["intro"])}</p>
  <h2 id="rival-plans">{name} plans</h2>
  <div class="tbl-wrap" tabindex="0" role="region" aria-labelledby="rival-plans">
    <table>
      <caption><a href="{url}" rel="nofollow noopener">Read on <time datetime="{day}">{display_day(day)}</time></a></caption>
      <thead><tr><th scope="col">Plan</th><th scope="col">Listed price</th><th scope="col">Billing and credits</th><th scope="col">12 months in USD</th></tr></thead>
      <tbody>
{plan_rows}
      </tbody>
    </table>
  </div>
  <p>{escape(rival["math_note"])}</p>
  <h2>{escape(rival["use_heading"])}</h2>
  <ul>
{plan_notes}
  </ul>
  <h2>Where AdPlaybook fits</h2>
  <p>{escape(rival["adplaybook"].format(pro_price=pro_price))}</p>
{link}
{question_section(rival["questions"])}"""


def render_pages(rivals, dates):
    template = Template((HERE / "page.html").read_text(encoding="utf-8"))
    kit = run_path(str(HERE.parent / "jsonld.py"))
    config = kit["load_config"](SITE / "site-config.js")
    released = config["app"].get("released") is True
    href, label = (("/download/", "Download AdPlaybook") if released
                   else ("/download/#sub-form", "Email me at launch"))
    price = config["price"]["regular_line"] if released else PRO_PRICE
    pro_price = f'Pro {"costs" if released else "will cost"} {price}'
    status = "" if released else "AdPlaybook is still in development. "
    link = f'  <p>{status}<a class="btn btn-primary" href="{href}">{label}</a></p>'

    def render(title, description, canonical, day, content, faq=()):
        # The kit stamps the page graph. This builder owns the separate FAQ block.
        faq_schema = ""
        if faq:
            faq_schema = kit["schema_scripts"]({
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
        page = CHROME["analytics_head"](page, config.get("analytics", {}).get("script", ""))
        reader = kit["PageReader"]()
        reader.feed(page)
        values = kit["Values"](config, datetime(day.year, day.month, day.day, tzinfo=timezone.utc))
        script = kit["schema_scripts"](kit["graph"]("page", config, values, reader))
        return kit["BEGIN"].sub(
            lambda _: f"<!-- jsonld:begin page -->\n{script}\n<!-- jsonld:end -->", page, count=1
        )

    names = [rival["name"] for rival in rivals.values()]
    name_list = ", ".join(names[:-1]) + " and " + names[-1]
    yield "vs/index.html", render(
        "AdPlaybook and other ad makers | Plan guides",
        f"Find dated plan details for {name_list}. Each guide links to the source and explains what AdPlaybook offers.",
        BASE, max(dates.values()), index_content(rivals, escape(pro_price), link), INDEX_FAQ,
    )
    for slug, rival in rivals.items():
        name, day = rival["name"], dates[slug]
        yield f"vs/{slug}/index.html", render(
            f"{name} and AdPlaybook | Plan details",
            f"See the plans we read on the {name} pricing page and when we read them. Find out what comes with AdPlaybook Free and Pro.",
            BASE + slug + "/", day, rival_content(rival, day, pro_price, link), rival["questions"],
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
    parser.add_argument("--ship-date", type=ship_day, help="require pricing reads dated YYYY-MM-DD")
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
