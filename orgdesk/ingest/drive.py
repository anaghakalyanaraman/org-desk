"""Mirror the customer's Google Drive folders into local markdown files.

`orgdesk sync-drive` copies every Google Doc, PDF, markdown and text file from the Drive
folders named in config/customer.yaml into data/drive/<folder>/. The normal ingest then
loads them, so chunking, embeddings and permissions work the same as for local files.

Access is read-only. A Google service account gets the drive.readonly scope and can only
see folders that were shared with its email address. Nothing is ever written to Drive.
"""
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Protocol

from orgdesk.ingest.fetch_handbook import SOURCE_PREFIX

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]

FOLDER = "application/vnd.google-apps.folder"
GOOGLE_DOC = "application/vnd.google-apps.document"
PDF = "application/pdf"
TEXT_TYPES = {"text/markdown", "text/x-markdown", "text/plain"}
TEXT_EXTENSIONS = (".md", ".markdown", ".txt")

DRIVE_ID = re.compile(r"^[A-Za-z0-9_-]{10,}$")
# Google Docs' markdown export puts pictures at the end as base64 data. They are not text.
IMAGE_REF = re.compile(r"!\[[^\]]*\]\[[^\]]*\]")
IMAGE_DEF = re.compile(r"^\[[^\]]+\]:\s*<?data:image/[^\n]*$", re.MULTILINE)
MAX_DEPTH = 5


@dataclass
class DriveFile:
    id: str
    name: str
    mime_type: str
    web_view_link: str


class DriveClient(Protocol):
    def list_folder(self, folder_id: str) -> list[DriveFile]: ...
    def export(self, file_id: str, mime_type: str) -> bytes: ...
    def download(self, file_id: str) -> bytes: ...


class GoogleDriveClient:
    """The real client. Needs a service account key file (see docs/drive-setup.md)."""

    def __init__(self, credentials_file: str):
        if not Path(credentials_file).is_file():
            raise SystemExit(f"No Drive key file at {credentials_file}. See docs/drive-setup.md.")
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        creds = service_account.Credentials.from_service_account_file(credentials_file, scopes=SCOPES)
        self.service = build("drive", "v3", credentials=creds, cache_discovery=False)

    def list_folder(self, folder_id: str) -> list[DriveFile]:
        files, token = [], None
        while True:
            resp = (
                self.service.files()
                .list(
                    q=f"'{folder_id}' in parents and trashed = false",
                    fields="nextPageToken, files(id, name, mimeType, webViewLink)",
                    pageSize=1000,
                    pageToken=token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            for f in resp.get("files", []):
                files.append(DriveFile(f["id"], f["name"], f["mimeType"], f.get("webViewLink", "")))
            token = resp.get("nextPageToken")
            if not token:
                return files

    def export(self, file_id: str, mime_type: str) -> bytes:
        return self.service.files().export(fileId=file_id, mimeType=mime_type).execute()

    def download(self, file_id: str) -> bytes:
        return self.service.files().get_media(fileId=file_id, supportsAllDrives=True).execute()


def walk(client: DriveClient, folder_id: str, depth: int = 0) -> Iterator[DriveFile]:
    """Every file under a folder, subfolders included. Subfolders get the same groups."""
    if not DRIVE_ID.match(folder_id):
        raise ValueError(f"That doesn't look like a Drive folder ID: {folder_id!r}")
    for f in client.list_folder(folder_id):
        if f.mime_type == FOLDER:
            if depth < MAX_DEPTH:
                yield from walk(client, f.id, depth + 1)
        else:
            yield f


def pdf_to_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    return "\n\n".join(p for p in pages if p)


def to_markdown(client: DriveClient, f: DriveFile) -> str | None:
    """The file's text as markdown, or None for a type we don't read (images, sheets...)."""
    if f.mime_type == GOOGLE_DOC:
        try:
            text = client.export(f.id, "text/markdown").decode("utf-8", "replace")
        except Exception:  # older Drive API versions only export plain text
            text = client.export(f.id, "text/plain").decode("utf-8", "replace")
        text = IMAGE_DEF.sub("", IMAGE_REF.sub("", text))
    elif f.mime_type == PDF:
        text = pdf_to_text(client.download(f.id))
    elif f.mime_type in TEXT_TYPES or f.name.lower().endswith(TEXT_EXTENSIONS):
        text = client.download(f.id).decode("utf-8", "replace")
    else:
        return None

    text = text.lstrip("\ufeff")
    # Pages downloaded with `orgdesk fetch` carry the handbook URL on line 1. In Drive the
    # Drive link is the source to cite, so drop the old line.
    if text.startswith(SOURCE_PREFIX):
        text = text.partition("\n")[2]
    if not text.startswith("---"):
        title = re.sub(r"\.(md|markdown|txt|pdf)$", "", f.name, flags=re.IGNORECASE)
        text = f'---\ntitle: "{title.replace(chr(34), "")}"\n---\n{text}'
    return text


def local_name(f: DriveFile) -> str:
    stem = re.sub(r"\.(md|markdown|txt|pdf)$", "", f.name, flags=re.IGNORECASE)
    slug = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")[:60] or "file"
    return f"{slug}--{f.id}.md"


def _written_by_sync(path: Path) -> bool:
    with path.open() as fh:
        first = fh.readline()
    return first.startswith(SOURCE_PREFIX + "https://docs.google.com") or first.startswith(
        SOURCE_PREFIX + "https://drive.google.com"
    )


def sync_drive(client: DriveClient, cfg: dict, out_dir: str) -> dict:
    """Make out_dir/<folder>/ match the Drive folders. Returns counts."""
    stats = {"written": 0, "unchanged": 0, "removed": 0, "skipped": 0}
    for folder, spec in cfg["folders"].items():
        folder_id = (spec.get("drive_folder_id") or "").strip()
        if not folder_id:
            print(f"  {folder}: no drive_folder_id in the customer config, skipping")
            continue
        target = Path(out_dir) / folder
        target.mkdir(parents=True, exist_ok=True)
        keep: set[str] = set()
        for f in walk(client, folder_id):
            text = to_markdown(client, f)
            if text is None:
                print(f"  {folder}: skipped {f.name} ({f.mime_type})")
                stats["skipped"] += 1
                continue
            link = f.web_view_link or f"https://drive.google.com/file/d/{f.id}/view"
            content = f"{SOURCE_PREFIX}{link} -->\n{text}"
            name = local_name(f)
            keep.add(name)
            path = target / name
            if path.exists() and path.read_text() == content:
                stats["unchanged"] += 1
            else:
                path.write_text(content)
                stats["written"] += 1
        # A file deleted or moved out of Drive disappears here too, and the next ingest
        # removes it from the database. Only files this sync wrote are ever deleted.
        for old in target.glob("*.md"):
            if old.name not in keep and _written_by_sync(old):
                old.unlink()
                stats["removed"] += 1
    return stats
