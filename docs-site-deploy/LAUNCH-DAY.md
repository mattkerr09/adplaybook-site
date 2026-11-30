# AdPlaybook launch day

Run these steps in order from the root of the reviewed release checkout. Keep
the same shell open for the commands below. Stop on a failed command.

1. **HUMAN** Sign in to GitHub and follow the [deploy recipe](DEPLOY.md).
   Record the old live commit and keep the rollback branch ready. Wait for
   the new Pages deploy to finish.
2. **HUMAN** Wait for the site cache to refresh. Open the home page at
   `https://adplaybook.app/` and check that it shows the new release. If it
   still shows the old page, wait and check again.
3. Run the live checks. The Markdown report goes in a temp folder.

   ```sh
   launch_dir=$(mktemp -d) &&
     python3 -I site-tools/launchday/verify_live.py --base https://adplaybook.app \
       > "$launch_dir/verify-live.md"
   ```

   **HUMAN** Read the report with `cat "$launch_dir/verify-live.md"`. Fix
   any failed checks and run the verifier again before you go on. Finish the
   browser checks in the deploy recipe.
4. Make an IndexNow key.

   ```sh
   python3 -I site-tools/launchday/indexnow.py make-key
   ```

   **HUMAN** Copy the value after `Key` into the shell prompt below. Add the
   file named on the `File` line to `site/` in the release checkout so it lands
   at the web root. Put only the key in the file.

   ```sh
   printf 'Paste the IndexNow key and press Enter.\n' &&
     IFS= read -r indexnow_key &&
     printf '%s\n' "$indexnow_key" > "site/$indexnow_key.txt"
   ```

   **HUMAN** Review and deploy the key file through Pages. Wait for the cache
   and open `https://adplaybook.app/<key>.txt` with your key in place of
   `<key>`. Check that the page shows the same key.
5. Build the payload. It uses every URL in the new sitemap.

   ```sh
   python3 -I site-tools/launchday/indexnow.py payload --key "$indexnow_key" \
     --sitemap site/sitemap.xml > "$launch_dir/indexnow.json"
   ```

6. **HUMAN** Send the payload once. The tool checks the public key file before
   it sends. HTTP 200 or 202 means IndexNow received the request. If it fails,
   read the error or HTTP code before deciding what to do next.

   ```sh
   python3 -I site-tools/launchday/indexnow.py send \
     --payload "$launch_dir/indexnow.json" --i-mean-it
   ```

7. **HUMAN** Sign in to Google Search Console and Bing Webmaster Tools. Add
   `https://adplaybook.app/sitemap.xml` to the AdPlaybook site in both. Request
   indexing for `https://adplaybook.app/` in Google's URL Inspection and
   submit the same URL in Bing.
8. **HUMAN** Sign in to Plausible and open AdPlaybook. Try the site actions
   that have goals and check that they show up in the dashboard.
9. **HUMAN** Sign in to `support@adplaybook.app` and watch for launch reports.

## Roll back

**HUMAN** Follow the rollback steps in the [deploy recipe](DEPLOY.md#move-adplaybookapp-to-the-rebuilt-site).
Switch Pages back to the saved branch, wait for it to go live, and check the
home page and saved URLs. Hold the submissions until the rebuilt site passes
the live checks.
