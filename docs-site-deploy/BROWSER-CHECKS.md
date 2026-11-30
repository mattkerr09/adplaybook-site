# Browser checks by hand

Use a local copy of the site for these checks. From the repo root, start the
test server and open the address it prints.

```sh
node --input-type=module -e 'import { start } from "./site-tools/e2e/serve.mjs"; console.log((await start(0)).url)'
```

Open every page listed in `site/sitemap.xml`. Keep each path and use the
local server address in place of the live site address. Also open `/buy/`,
`/thank-you/`, and `/404.html`.

## On every page

1. Use the browser's responsive view at 1280 by 800 and 375 by 812.
   Check both light and dark at each size. In a 1280 by 800 browser window,
   try 200 percent browser zoom as well. The automated zoom check uses a
   640 by 400 view in light mode.
2. Try scrolling sideways. The whole page should fit the window. Read
   the main text, labels, and footer. Inspect the computed font size in
   the browser if any text looks small. It should be at least 14 px.
   Check that links and buttons stay apart and each one is easy to click.
3. Open the Console and Network panels and reload the page. Check for
   console errors, failed requests, and requests to any address other
   than the local server.
4. Reload and press Tab once. The skip link should show. Press Enter.
   Focus should move to the main content.
5. Reload and Tab through the whole page, up to 200 times. Before the end
   of the page, every Tab should move focus to a different control in view.
   Look for an outline or shadow around it. Check that a fixed header does
   not cover it and that you can reach both the first and last controls.
6. At both phone settings, focus the menu button. Press Enter to open it
   and Tab into the menu. Press Escape. The menu should close and the
   button should have focus again.
7. At 375 by 812 in dark mode, turn on reduced motion in the browser.
   The page should stay still. Look at the computed CSS for any motion
   you see. Each animation or transition should last at most 0.01 seconds.

## Tools and signup

- On `/tools/ad-size-checker/`, choose a 1200 by 628 PNG. Check the shown
  size and look for `Fits` on the Google Responsive Display 1.91 to 1
  row. The Network panel should show no HTTP request when you choose the
  file. Page loads should only use the local server.
- On `/check/`, enter a 30-character Google Search headline. Check for
  `Fits`. Add one character and check for the error about the 30 character
  cap.
- On Home and Download, use a bad email such as `not-an-email`. Check that
  the form shows an error and that the input's `aria-describedby` points
  to that message. The Network panel should show no signup request.
- On each signup page, use the browser's request blocking tool to block
  `https://kerr-subscribe.kerrco.workers.dev/` before submitting a valid
  test email such as `browser-check@example.test`. Keep the block on while
  you submit. Inspect the blocked request in the Network panel. The body
  should contain exactly `email` and `page`, with `home` or `download`
  as the page name. If your browser hides the blocked body, use the
  automated check to read it.

Judge the page as a visitor would. Check whether it looks good, reads
clearly, and is easy to use in each theme and at actual browser zoom. The
[automated checks](../site-tools/e2e/README.md) cover the measured parts.
