"""Read-only sitemap and HTTP helpers for the launch tools."""

from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener
from xml.etree import ElementTree


TOOLS = Path(__file__).resolve().parents[1]
SITE = TOOLS.parent / "site"
SITEMAP = SITE / "sitemap.xml"


def origin_of(url):
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def site_urls(urls, origin):
    if not isinstance(urls, list) or not urls:
        raise ValueError("The URL list is empty or invalid.")
    for url in urls:
        if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 for c in url):
            raise ValueError("The URL list contains an invalid URL.")
        parts = urlsplit(url)
        path = unquote(parts.path)
        if (origin_of(url) != origin or "#" in url or not path.startswith("/")
                or "//" in path or "\\" in path or any(ord(c) < 32 for c in path)
                or {".", ".."}.intersection(path.split("/"))):
            raise ValueError(f"Expected a URL on {origin}, got {url!r}.")
    if len(set(urls)) != len(urls):
        raise ValueError("The URL list contains duplicates.")
    return urls


def read_sitemap(path, origin):
    root = ElementTree.parse(path).getroot()
    if root.tag.rsplit("}", 1)[-1] != "urlset":
        raise ValueError(f"{path} needs a sitemap urlset.")
    urls = [entry.findtext("{*}loc", "").strip() for entry in root.findall("{*}url")]
    return site_urls(urls, origin)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def direct_opener():
    return build_opener(ProxyHandler({}), NoRedirect())
