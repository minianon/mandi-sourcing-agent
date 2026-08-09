"""Turn whatever procurement actually sends us into plain text.

In production this is a set of connectors (shared mailbox, WhatsApp Business API,
Drive folder, ERP export). Here it is a directory walk, which is the same shape.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

import pypdf

from .schema import Demand


@dataclass
class SourceDoc:
    doc_id: str
    channel: str  # "quote_pdf" | "whatsapp" | "email"
    path: Path
    text: str


_CHAT_LINE = re.compile(r"^\[\d{2}/\d{2}/\d{4},\s*\d{2}:\d{2}:\d{2}\]\s*(?P<sender>[^:]+):\s*(?P<body>.*)$")


def _read_pdf(path: Path) -> str:
    reader = pypdf.PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _read_chat(path: Path) -> str:
    """Strip the WhatsApp export scaffolding.

    Timestamps are digits, and every downstream regex that looks for a number
    near a keyword will trip over them. Removing them up front is cheaper than
    defending against them everywhere.
    """
    out: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := _CHAT_LINE.match(line.strip()):
            out.append(f"{m.group('sender').strip()}: {m.group('body').strip()}")
        elif line.strip():
            out.append(line.strip())
    return "\n".join(out)


def load_documents(raw_dir: Path) -> list[SourceDoc]:
    docs: list[SourceDoc] = []

    for path in sorted((raw_dir / "quotes").glob("*.pdf")):
        docs.append(SourceDoc(path.stem, "quote_pdf", path, _read_pdf(path)))

    for path in sorted((raw_dir / "chats").glob("*.txt")):
        docs.append(SourceDoc(path.stem, "whatsapp", path, _read_chat(path)))

    for path in sorted((raw_dir / "emails").glob("*.txt")):
        docs.append(SourceDoc(path.stem, "email", path, path.read_text(encoding="utf-8")))

    return docs


def _rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_demand(raw_dir: Path) -> list[Demand]:
    """The one structured input we do have: what each brand plans to consume.

    In production this is the ERP / planning extract, and it is the only part of
    the picture that is already clean.
    """
    return [
        Demand(
            brand=r["brand"],
            sku_id=r["sku_id"],
            annual_qty=float(r["annual_qty"]),
            incumbent_vendor=r["incumbent_vendor"],
            incumbent_unit_price=float(r["incumbent_unit_price"]),
        )
        for r in _rows(raw_dir / "demand_plan.csv")
    ]


def load_price_history(raw_dir: Path) -> list[dict]:
    return _rows(raw_dir / "price_history.csv")


def load_vendor_history(raw_dir: Path) -> list[dict]:
    return _rows(raw_dir / "vendor_history.csv")
