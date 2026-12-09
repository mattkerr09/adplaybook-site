# adplaybook.app

This repo contains the source for [adplaybook.app](https://adplaybook.app).
The website files live in `site/`. GitHub Pages publishes them through the
[Pages workflow](.github/workflows/pages.yml).

## Run the checks locally

From the repo root, run these commands with Python 3, Node.js, and Bash.

```sh
python3 -I site-tools/test_no_internal_notes_in_public_repo.py
node --test site-tools/tests/
bash site-tools/check.sh site
python3 -I site-tools/jsonld.py site --check
python3 -I site-tools/test_whole_site.py
python3 -I site-tools/test_site_quality.py
python3 -I site-tools/build_chrome.py --check
```
