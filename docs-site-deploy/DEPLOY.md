# Move adplaybook.app to the rebuilt site

Run these steps from the root of the reviewed AdPlaybook site checkout. Stop if
any command fails. The Pages
artifact becomes the web root. `site/index.html` becomes `/index.html`, and
`site/pricing/index.html` becomes `/pricing/index.html`. Keep the source tree
in Git so it can still build the site and check the old URLs.

1. Confirm the current Pages source and the SHA of the last successful live
   deploy in GitHub. The repo records `main` and `/ (root)` as the prior
   source. Write down the source and custom domain. Use the deployed SHA even
   if `main` has newer commits. Tag that commit before changing the serving
   source. Keep the tag with the repo through the normal release process.

   ```sh
   live_commit=REPLACE_WITH_THE_DEPLOYED_SHA
   rollback_tag=adplaybook-pages-before-site
   git cat-file -e "${live_commit}^{commit}" &&
     git tag -a "$rollback_tag" "$live_commit" -m "AdPlaybook site before the Pages artifact" &&
     git branch adplaybook-pages-rollback "$rollback_tag" &&
     git show --no-patch "$rollback_tag"
   ```

2. Run the site gate. Stop if any command fails.

   ```sh
   node --test site-tools/tests/ &&
     bash site-tools/check.sh site &&
     python3 -I site-tools/jsonld.py site --check &&
     python3 -I site-tools/test_whole_site.py &&
     python3 -I site-tools/test_site_quality.py &&
     python3 -I site-tools/build_chrome.py --check
   ```

3. Build and check a fresh copy of the publish folder. Copy the contents of
   `site/` to the top of that folder. Copy over `CNAME`, `updater.json`,
   both public IndexNow proof files, and `img/` from the old root.
   Keeping the old image files also keeps their direct URLs.

   ```sh
   publish_dir=$(mktemp -d "$PWD/docs-site-deploy/.pages.XXXXXX") &&
     cp -R site/. "$publish_dir/" &&
     cp CNAME updater.json 2aa951d12c45a6d1c298538cd74e8fef.txt \
       39a190ab445d73f57af4ed54a6992c18.txt "$publish_dir/" &&
     cp -R img "$publish_dir/img" &&
     python3 -I site-tools/check_live_urls.py --root "$publish_dir"
   ```

   The URL check reads `site-tools/live-sitemap.xml`, the saved 58-URL copy
   from the repo root. It uses the files on disk. To check a more recent saved
   copy, add `--sitemap path/to/saved.xml`. If the URL count has changed,
   review the new list before cutover.

   The whole-site check found all 58 saved sitemap paths. The old
   `thank-you/index.html` also has a match. There are no old HTML pages
   without a replacement, so the deletion and redirect lists are empty.
   The artifact leaves out the old HTML and other root build files.
   Keep `_build/`, `_data/`, `_config.yml`, `docs/`, `scripts/`, and the
   legacy pages in Git for the existing checks and rollback. Leave the
   scratch publish folder out of the commit.

4. Review the Pages workflow and pin each action tag to a full commit SHA.
   Confirm the Pages environment can deploy from `main`. Make the rollback
   branch available in the repo and check that it can be picked as a Pages
   source. After review, install the workflow in the usual release checkout.

   ```sh
   mkdir -p .github/workflows
   cp docs-site-deploy/pages.yml.proposed .github/workflows/pages.yml
   git diff --check
   git status --short
   ```

   In GitHub, set the Pages source to **GitHub Actions** and keep the custom
   domain set to `adplaybook.app`. Run **AdPlaybook Pages** from `main`
   when the reviewed revision is ready. It runs the gate and checks the
   artifact before the deploy step. Keep the old source and tag at hand
   while the change goes live.

5. Check the custom domain over HTTPS. Walk the 58 paths from the saved list
   and check the new sitemap, robots file, share card, update file, proof files,
   and 404 page. Test both checkers and launch email. Finish the live and
   browser checks before sending the sitemap or announcing the change.

6. To roll back, confirm the rollback branch still points to the tagged live
   commit.

   ```sh
   git diff --exit-code adplaybook-pages-before-site^{commit} adplaybook-pages-rollback
   test "$(git rev-parse adplaybook-pages-before-site^{commit})" = \
     "$(git rev-parse adplaybook-pages-rollback)"
   ```

   In Pages settings, choose **Deploy from a branch**, select `adplaybook-pages-rollback` and
   `/ (root)`, and wait for the build for that SHA. Keep the custom domain in
   place. Check the homepage and the saved URLs after the build. Leave the
   new workflow idle until the issue is fixed.
