"""Google Drive sync, tested against a fake Drive so no Google account is needed."""
import pytest

from orgdesk.db import connect
from orgdesk.ingest.drive import FOLDER, GOOGLE_DOC, PDF, DriveFile, local_name, sync_drive, walk
from orgdesk.ingest.load import ingest
from orgdesk.permissions import groups_for_user, sync_config
from orgdesk.retrieval import search

COMPANY_ID = "folder_company_0001"
FINANCE_ID = "folder_finance_0001"
LEGAL_ID = "folder_legal_000001"
SUB_ID = "folder_company_sub01"


def make_pdf(text: str) -> bytes:
    """A one-page PDF with one line of text, built by hand so the test needs no extra library."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


class FakeDrive:
    def __init__(self):
        self.folders = {
            COMPANY_ID: [
                DriveFile("doc_timeoff_01", "Time off policy", GOOGLE_DOC, "https://docs.google.com/document/d/doc_timeoff_01/edit"),
                DriveFile(SUB_ID, "Onboarding", FOLDER, ""),
                DriveFile("img_logo_0001", "logo.png", "image/png", "https://drive.google.com/file/d/img_logo_0001/view"),
            ],
            SUB_ID: [
                DriveFile("md_laptop_001", "Laptop setup.md", "text/markdown", "https://drive.google.com/file/d/md_laptop_001/view"),
            ],
            FINANCE_ID: [
                DriveFile("pdf_expense_1", "Expense policy.pdf", PDF, "https://drive.google.com/file/d/pdf_expense_1/view"),
            ],
            LEGAL_ID: [
                DriveFile("md_nda_000001", "NDA requests.md", "text/markdown", "https://drive.google.com/file/d/md_nda_000001/view"),
            ],
        }
        self.content = {
            "doc_timeoff_01": b"# Time off\n\nGive two weeks of notice before time off.\n\n"
            b"![logo][image1]\n\n[image1]: <data:image/png;base64,AAAA>\n",
            "md_laptop_001": b"<!-- source: https://handbook.gitlab.com/old/ -->\n# Laptop\n\nIT ships laptops before day one.\n",
            "pdf_expense_1": make_pdf("Submit expense reports by the end of the fiscal quarter."),
            "md_nda_000001": b"---\ntitle: NDA requests\n---\n# NDA\n\nLegal reviews every NDA with a vendor.\n",
        }

    def list_folder(self, folder_id):
        return list(self.folders.get(folder_id, []))

    def export(self, file_id, mime_type):
        assert mime_type == "text/markdown"
        return self.content[file_id]

    def download(self, file_id):
        return self.content[file_id]


@pytest.fixture
def drive_cfg(customer):
    ids = {"company": COMPANY_ID, "finance": FINANCE_ID, "legal": LEGAL_ID}
    return {
        **customer,
        "folders": {name: {**spec, "drive_folder_id": ids[name]} for name, spec in customer["folders"].items()},
    }


def read(path):
    return path.read_text()


def test_sync_writes_docs_pdfs_and_markdown(tmp_path, drive_cfg):
    stats = sync_drive(FakeDrive(), drive_cfg, str(tmp_path))
    assert stats == {"written": 4, "unchanged": 0, "removed": 0, "skipped": 1}  # the PNG is skipped

    company = {p.name for p in (tmp_path / "company").glob("*.md")}
    assert company == {"time-off-policy--doc_timeoff_01.md", "laptop-setup--md_laptop_001.md"}  # subfolder included

    doc = read(tmp_path / "company" / "time-off-policy--doc_timeoff_01.md")
    assert doc.startswith("<!-- source: https://docs.google.com/document/d/doc_timeoff_01/edit -->\n")
    assert 'title: "Time off policy"' in doc
    assert "data:image" not in doc and "![logo]" not in doc

    laptop = read(tmp_path / "company" / "laptop-setup--md_laptop_001.md")
    assert "handbook.gitlab.com" not in laptop  # the Drive link replaces the old source line

    pdf = read(tmp_path / "finance" / "expense-policy--pdf_expense_1.md")
    assert "end of the fiscal quarter" in pdf


def test_resync_is_a_no_op_and_mirrors_deletes(tmp_path, drive_cfg):
    drive = FakeDrive()
    sync_drive(drive, drive_cfg, str(tmp_path))
    own_file = tmp_path / "company" / "my-notes.md"
    own_file.write_text("# Notes I wrote myself\n")

    assert sync_drive(drive, drive_cfg, str(tmp_path))["unchanged"] == 4

    drive.folders[SUB_ID] = []  # someone deletes the laptop page in Drive
    stats = sync_drive(drive, drive_cfg, str(tmp_path))
    assert stats["removed"] == 1
    assert not (tmp_path / "company" / "laptop-setup--md_laptop_001.md").exists()
    assert own_file.exists()  # files the sync didn't write are never deleted


def test_folder_without_id_is_skipped(tmp_path, drive_cfg):
    cfg = {**drive_cfg, "folders": {**drive_cfg["folders"], "legal": {"groups": ["legal"]}}}
    sync_drive(FakeDrive(), cfg, str(tmp_path))
    assert not (tmp_path / "legal").exists()


def test_bad_folder_id_is_rejected():
    with pytest.raises(ValueError):
        list(walk(FakeDrive(), "x' or name contains '"))


def test_local_name_is_safe():
    f = DriveFile("abc123XYZ_-9", "../../Q4 Budget: FINAL (v2).pdf", PDF, "")
    assert local_name(f) == "q4-budget-final-v2--abc123XYZ_-9.md"


def test_drive_documents_keep_folder_permissions(tmp_path, drive_cfg, empty_db_url, embedder):
    sync_drive(FakeDrive(), drive_cfg, str(tmp_path))
    with connect(empty_db_url) as conn:
        sync_config(conn, drive_cfg)
        stats = ingest(conn, embedder, str(tmp_path), drive_cfg)
        assert stats["added_or_changed"] == 4

        def folders(user_id):
            groups = groups_for_user(conn, user_id, [])
            hits = search(conn, embedder.embed_query("expense reports NDA vendor time off laptop"), groups, k=10)
            return {h.folder for h in hits}, {h.source_url for h in hits}

        seen, urls = folders("U_CONTRACTOR")
        assert seen == {"company"}
        assert all(u.startswith(("https://docs.google.com", "https://drive.google.com")) for u in urls)
        assert folders("U_FIN")[0] == {"company", "finance"}
        assert "legal" in folders("U_LEGAL")[0]
