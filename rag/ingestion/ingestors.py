"""#6: the two ingestion methods. Each class has the same interface: .ingest() -> IngestResult.

  FileUploadIngestor  a file the person gives us (saved .html page, .txt, .md)
  UrlIngestor         the server downloads a page itself (scraping)

Ready.gov and fema.gov answer scripted requests with HTTP 403, so those pages
must come in through FileUploadIngestor (save the page in a browser first).
UrlIngestor is for sites that allow it, e.g. weather.gov and fcc.gov.

    FileUploadIngestor("ready-kit.html", source="Ready.gov", url="https://www.ready.gov/kit").ingest()
    UrlIngestor("https://www.weather.gov/safety/flood").ingest()

FileUploadIngestor accepts a path or any file-like object (e.g. a Django
UploadedFile), so a web upload form can call it directly.
"""

from pathlib import Path
from urllib.parse import urlparse

import requests

from .cleaning import clean_html, clean_text
from .pipeline import IngestError, save_document

HTML_SUFFIXES = {".html", ".htm"}
TEXT_SUFFIXES = {".txt", ".md", ".markdown"}
UPLOAD_SOURCE = "upload"  # Document.source for files with no known origin
USER_AGENT = "Mozilla/5.0"
REQUEST_TIMEOUT = 30  # seconds

SOURCE_BY_DOMAIN = {
    "weather.gov": "NWS",
    "noaa.gov": "NOAA",
    "ready.gov": "Ready.gov",
    "fema.gov": "FEMA",
    "fcc.gov": "FCC",
}


def guess_source(url):
    """Document.source for a url: a known agency name, otherwise the bare hostname."""
    host = (urlparse(url).hostname or "").lower()
    for domain, name in SOURCE_BY_DOMAIN.items():
        if host == domain or host.endswith("." + domain):
            return name
    return host.removeprefix("www.")


def _http_get(url):
    """Download a page and return its HTML as text. Raises IngestError with a readable message."""
    try:
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        raise IngestError(f"Could not fetch {url}: {exc}") from exc
    if response.status_code == 403:
        raise IngestError(
            f"{url} blocked the request (HTTP 403). Ready.gov and fema.gov block scripts: "
            "save the page in a browser (Ctrl+S, 'Webpage, HTML Only') and use `ingest file` instead."
        )
    if not response.ok:
        raise IngestError(f"{url} returned HTTP {response.status_code}.")
    kind = response.headers.get("Content-Type", "").lower()
    if kind and "html" not in kind and "text" not in kind:
        raise IngestError(f"{url} is not a web page or text file (Content-Type: {kind}).")
    return response.content.decode("utf-8", errors="replace")


class FileUploadIngestor:
    def __init__(self, file, *, filename=None, source=None, url="", title=None, embedder=None):
        """file: a path, or a file-like object with .read() (and ideally .name).

        source: Document.source; defaults to a name guessed from `url`, or "upload".
        url:    where the page originally lives (shown in citations); optional.
        title:  overrides the title found in the file.
        """
        self.file, self.filename = file, filename
        self.source, self.url, self.title, self.embedder = source, url or "", title, embedder

    def _read(self):
        if hasattr(self.file, "read"):
            data = self.file.read()
            name = self.filename or getattr(self.file, "name", "") or ""
        else:
            path = Path(self.file)
            data, name = path.read_bytes(), self.filename or path.name
        if isinstance(data, bytes):
            data = data.decode("utf-8-sig", errors="replace")
        return Path(name).name, data

    def ingest(self):
        name, raw = self._read()
        suffix = Path(name).suffix.lower()
        if suffix in HTML_SUFFIXES:
            page_title, text = clean_html(raw)
        elif suffix in TEXT_SUFFIXES:
            page_title, text = "", clean_text(raw)
        else:
            raise IngestError(f"Unsupported file type '{suffix or name}'. Use .html, .htm, .txt or .md.")
        fallback_title = Path(name).stem.replace("-", " ").replace("_", " ").strip().title()
        source = self.source or (guess_source(self.url) if self.url else UPLOAD_SOURCE)
        return save_document(title=self.title or page_title or fallback_title, source=source,
                             url=self.url, text=text, embedder=self.embedder)


class UrlIngestor:
    def __init__(self, url, *, source=None, title=None, embedder=None, fetch=None):
        """fetch: function url -> html text; defaults to a real HTTP GET (tests pass a fake)."""
        self.url, self.source, self.title, self.embedder = url.strip(), source, title, embedder
        self.fetch = fetch or _http_get

    def ingest(self):
        if urlparse(self.url).scheme not in ("http", "https"):
            raise IngestError(f"Not a web address (must start with http:// or https://): {self.url}")
        page_title, text = clean_html(self.fetch(self.url))
        return save_document(title=self.title or page_title or self.url,
                             source=self.source or guess_source(self.url),
                             url=self.url, text=text, embedder=self.embedder)
