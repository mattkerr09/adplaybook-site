# Rehearse and release AdPlaybook

## Run the offline rehearsal

From the root of the reviewed checkout, run the test with the fake values.

```sh
python3 -I site-tools/release/test_release_flip.py
```

The test builds a release copy in a temp folder and runs the full gate on
it. It also checks that every file in `site/` stayed byte for byte the same.
Run `python3 -I site-tools/test_analytics_buy_dl.py` to test the configured
analytics state, a test-only script on a copy, and the forwarders.
To keep a copy for review, run these commands. The links in this copy use
the public forwarder address. Keep the rehearsal offline.

```sh
rehearsal_work=$(mktemp -d) &&
  python3 -I site-tools/release/flip.py --src site \
    --out "$rehearsal_work/site" --values site-tools/release/values.example.json --rehearsal &&
  python3 -I site-tools/release/test_release_flip.py --root "$rehearsal_work/site"
```

## Release day

Analytics is already on: `"script"` under `"analytics"` in
`site/site-config.js` holds the real `pa-` filename from the Kerr & Company
stats server, because the live site counts visits before release (RULES 8).
Check it is still set before the flip.
The flip rebuilds the copy of the config in `starter.js` and adds the
script to every page. Run `python3 -I site-tools/build_chrome.py` if you
need to refresh the source pages too.

1. **HUMAN** Fill in the release values. Make a private working folder and
   copy `values.example.json` to it as `values.json`. Use public links and
   details from the final build. Keep this file outside the checkout.

   ```sh
   release_work=$(mktemp -d) &&
     cp site-tools/release/values.example.json "$release_work/values.json"
   ```

   | Key | Where to get it |
   | --- | --- |
   | `buy_url` | Copy the public checkout link for AdPlaybook Pro from the Dodo product page. Check that Dodo returns buyers to `https://adplaybook.app/thank-you/`. |
   | `hub_slug` | Use `adplaybook`. The link service must have the Dodo checkout and both installer URLs for this slug. |
   | `mac_url` | Copy the direct link to the Apple silicon installer from the GitHub release. |
   | `windows_url` | Copy the direct link to the Windows x64 installer from the same release. |
   | `mac_size` | Copy the size of the Mac installer from the GitHub release. Include the unit, such as MB. |
   | `windows_size` | Copy the size of the Windows installer from the GitHub release. Include the unit. |
   | `version` | Copy the app version from the release notes. Leave off the leading `v` from the tag. |
   | `release_date` | Copy the release day from the release notes or the GitHub release. Use `YYYY-MM-DD`. |

2. **HUMAN** Run the flip. Stop if either command fails. The first command
   checks a temp build and leaves the output path free. The second writes
   the checked build to that path. The output folder must be new or empty
   and must sit outside `site/`. A bad or missing value gives exit code 2.

   ```sh
   release_out="$release_work/site-release"
   python3 -I site-tools/release/flip.py --src site --out "$release_out" \
     --values "$release_work/values.json" --check &&
     python3 -I site-tools/release/flip.py --src site --out "$release_out" \
       --values "$release_work/values.json"
   ```

3. **HUMAN** Run the full gate on the copy. The `--root` form requires every
   check to pass. The local check verifies that Buy and installer links go
   through `/buy/` and `/dl/`. Test the actual checkout and both downloads
   in a browser during the live checks.

   ```sh
   python3 -I site-tools/release/test_release_flip.py --root "$release_out" \
     --values "$release_work/values.json"
   ```

4. **HUMAN** Record the current live commit and give it a fresh rollback tag
   before changing Pages. Use the [deploy recipe](DEPLOY.md) for the public
   files, saved URL check, and Pages steps. Use `release_out` as the source for
   the publish folder in step 3. The proposed workflow copies its own
   checkout's `site/`. Have the release reviewer confirm that the Pages
   artifact uses the checked copy.

5. **HUMAN** Follow the [launch-day checklist](LAUNCH-DAY.md) after Pages
   finishes. Start with the cache wait since the deploy is done. Run the
   live verifier from a release checkout where `site/` holds the same
   released files as the deploy. It compares live files with that folder.
   Use the released sitemap to make the IndexNow payload. Click through
   Buy, open the thank-you page, and check the Mac and Windows installers
   before sending the sitemap or announcing the release. Check that
   Plausible receives a page view, Buy, Download and Purchase. Monthly
   Signup runs on the launch signup form before release.

6. **HUMAN** If the release needs to roll back, follow the rollback steps
   in [DEPLOY.md](DEPLOY.md). Restore the Pages artifact from the old tag,
   or restore the tagged branch and root if that was the old Pages source.
   Keep the custom domain. Check the home page and saved URLs after the
   rollback. Pause search submissions until the release passes again.
