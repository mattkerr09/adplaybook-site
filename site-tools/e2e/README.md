# AdPlaybook browser checks

Use Node.js 20 or newer. From the repo root, install the pinned test package
and Chromium, then run the checks.

```sh
cd site-tools/e2e
npm ci
npx playwright install chromium
npx playwright test -c .
```

If the pinned Playwright is already available from the repo root, run
`npx playwright test -c site-tools/e2e` there. Setup serves `site/` on a free
port on `127.0.0.1` and stops the server when the run ends. Chromium runs
muted. The browser blocks requests to other hosts. The signup check also
blocks the signup POST and reads the body from that blocked request.

## Pages and screen sizes

The suite reads every URL in `site/sitemap.xml` and adds `/buy/`,
`/thank-you/`, and `/404.html`. Each page runs at 1280 by 800 and 375 by
812, in light and dark. A fifth run uses 640 by 400 in light mode, with a
device scale factor of 1. That checks the space a 1280 by 800 window has at
200 percent zoom. The dark phone run also turns on reduced motion.

## What a failure shows

The test name gives the page and project. The failure message gives the
check that broke and details such as the URL, text, or Tab number.

| Check | What it looks for |
| --- | --- |
| Page width | The page fits without sideways scrolling. A failure gives the page and viewport widths. |
| Browser errors | The console stays clear of errors and each request succeeds on the local server. A failure gives the message or request URL. |
| Skip link | The first Tab lands on the skip link. Enter puts focus in the main content. |
| Tab order | Each Tab moves to a new control in the page, scrolls it into view, and shows an outline or shadow. A visible label can show focus for a hidden file input. A marker after the last control ends the walk before Chromium moves focus to its own toolbar. The walk uses at most 200 presses. |
| Phone menu | Enter opens the menu. Tab moves to the first menu link. Escape shuts the menu and returns focus to its button. |
| Text size | Visible body text is at least 14 px. A failure shows the size and a sample of the text. |
| Overlap | The visible boxes of links and buttons, including menu toggles, stay apart. A failure names the two controls. |
| Reduced motion | CSS animations and transitions in the dark phone run are at most 0.01 seconds. A failure gives the element, property, and duration. |
| Ad size checker | A generated 1200 by 628 PNG shows its dimensions and `Fits` for Google Responsive Display at 1.91 to 1. Choosing the file makes no HTTP request. |
| Copy checker | A Google Search headline shows `Fits` at 30 characters and a cap error at 31. |
| Home and Download signup | A bad email shows a visible error linked with `aria-describedby` and sends no POST. The blocked request for a valid email has exactly `email` and `page` in its body. The page names used here are `home` and `download`. |

## What to look at by hand

Look at each page in both themes. Judge whether the spacing, images,
contrast, and reading order work. Try actual browser zoom at 200 percent.
Check that the focus marker is easy to see and that the phone menu is easy
to use. Follow the [manual browser checklist](../../docs-site-deploy/BROWSER-CHECKS.md).

## Offline server check

From the repo root, run `node --test site-tools/e2e/serve.test.mjs`. The
request handler tests use local files. The free-port and shutdown test also
needs permission to listen on loopback.
