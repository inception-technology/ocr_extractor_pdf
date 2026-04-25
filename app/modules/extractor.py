"""
extractor.py — Deterministic PDF extraction pipeline.

Strategy (per page):
  1. Try native text extraction via pdfplumber
  2. If a page yields < MIN_CHARS characters → fallback to OCR (Tesseract)
  3. Table detection: pdfplumber (lattice then stream)
  4. Field / key-value detection on text blocks
  5. Return structured dict per page + global metadata
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pdfplumber
import pytesseract
from PIL import Image

logger = logging.getLogger(__name__)

TESSERACT_CMD = os.getenv("TESSERACT_CMD", "/usr/bin/tesseract")
pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

MIN_CHARS = 30          # below this threshold, treat page as image-based
OCR_DPI   = 300


# ─────────────────────────────────────────────
# Image pre-processing helpers
# ─────────────────────────────────────────────

def _preprocess_image(img: Image.Image) -> Image.Image:
    """Denoise + binarize for better OCR accuracy."""
    arr = np.array(img.convert("RGB"))
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    denoised = cv2.fastNlMeansDenoising(gray, h=10)
    _, binary = cv2.threshold(denoised, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return Image.fromarray(binary)


def _deskew(img: Image.Image) -> Image.Image:
    """Correct slight rotation (deskew) before OCR."""
    arr = np.array(img.convert("L"))
    coords = np.column_stack(np.where(arr < 128))
    if len(coords) == 0:
        return img
    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = 90 + angle
    if abs(angle) < 0.5:
        return img
    (h, w) = arr.shape
    center = (w // 2, h // 2)
    M = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(arr, M, (w, h), flags=cv2.INTER_CUBIC,
                              borderMode=cv2.BORDER_REPLICATE)
    return Image.fromarray(rotated)


# ─────────────────────────────────────────────
# Table extraction
# ─────────────────────────────────────────────

def _extract_tables_pdfplumber(page: pdfplumber.page.Page) -> list[dict]:
    """Extract tables using pdfplumber (lattice first, stream fallback)."""
    tables_out = []

    # Try lattice (bordered tables)
    tables = page.extract_tables({
        "vertical_strategy": "lines",
        "horizontal_strategy": "lines",
    })

    if not tables:
        # Fallback: stream mode (borderless)
        tables = page.extract_tables({
            "vertical_strategy": "text",
            "horizontal_strategy": "text",
        })

    for tbl in tables:
        if not tbl or len(tbl) < 2:
            continue
        headers = [str(c).strip() if c else f"col_{i}" for i, c in enumerate(tbl[0])]
        rows = []
        for row in tbl[1:]:
            rows.append({headers[i]: str(cell).strip() if cell else ""
                         for i, cell in enumerate(row)})
        tables_out.append({"headers": headers, "rows": rows})

    return tables_out


# ─────────────────────────────────────────────
# Key-value field detection
# ─────────────────────────────────────────────

_KV_PATTERN = re.compile(
    r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\-_]{1,40}?)\s*[:：]\s*(.{1,120})"
)

def _extract_fields(text: str) -> dict[str, str]:
    """
    Simple regex-based key-value detection.
    Matches patterns like  'Label : value'  or  'Label: value'.
    """
    fields: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        m = _KV_PATTERN.match(line)
        if m:
            key = m.group(1).strip()
            val = m.group(2).strip()
            if key and val:
                fields[key] = val
    return fields


# ─────────────────────────────────────────────
# Page-level classifier
# ─────────────────────────────────────────────

def _classify_page(text: str, tables: list, fields: dict) -> str:
    if tables and text:
        return "mixed"
    if tables:
        return "table"
    if fields:
        return "form"
    if len(text) > MIN_CHARS:
        return "text"
    return "image"


# ─────────────────────────────────────────────
# OCR fallback
# ─────────────────────────────────────────────

def _ocr_page(page: pdfplumber.page.Page) -> tuple[str, float]:
    """Render page to image and run Tesseract OCR."""
    try:
        img = page.to_image(resolution=OCR_DPI).original
        img = _deskew(_preprocess_image(img))
        data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT,
                                         lang="fra+eng")
        words = [w for w, c in zip(data["text"], data["conf"])
                 if w.strip() and int(c) > 0]
        confs = [int(c) for c in data["conf"] if int(c) > 0]
        text = " ".join(words)
        confidence = round(sum(confs) / len(confs) / 100, 3) if confs else 0.0
        return text, confidence
    except Exception as exc:
        logger.warning("OCR failed on page: %s", exc)
        return "", 0.0


# ─────────────────────────────────────────────
# Main pipeline
# ─────────────────────────────────────────────

def extract_pdf(filepath: str | Path) -> dict[str, Any]:
    """
    Full extraction pipeline for a PDF file.

    Returns
    -------
    dict with keys:
        - document  : global metadata
        - pages     : list of per-page dicts
        - summary   : processing statistics
    """
    filepath = Path(filepath)
    result: dict[str, Any] = {
        "document": {
            "filename": filepath.name,
            "pages": 0,
            "type": "unknown",
        },
        "pages": [],
        "summary": {
            "total_pages": 0,
            "native_pages": 0,
            "ocr_pages": 0,
            "tables_found": 0,
            "fields_found": 0,
            "errors": [],
        },
    }

    try:
        with pdfplumber.open(filepath) as pdf:
            meta = pdf.metadata or {}
            n_pages = len(pdf.pages)
            result["document"].update({
                "pages": n_pages,
                "title": meta.get("Title", ""),
                "author": meta.get("Author", ""),
                "created": meta.get("CreationDate", ""),
            })
            result["summary"]["total_pages"] = n_pages

            ocr_count = 0
            native_count = 0

            for page_num, page in enumerate(pdf.pages, start=1):
                page_result: dict[str, Any] = {
                    "page_number": page_num,
                    "type": "unknown",
                    "method": "native",
                    "text": "",
                    "tables": [],
                    "fields": {},
                    "confidence": 1.0,
                }

                try:
                    # 1. Native text extraction
                    raw_text = page.extract_text() or ""

                    if len(raw_text.strip()) < MIN_CHARS:
                        # 2. OCR fallback
                        raw_text, conf = _ocr_page(page)
                        page_result["method"] = "ocr"
                        page_result["confidence"] = conf
                        ocr_count += 1
                    else:
                        native_count += 1

                    # 3. Table extraction
                    tables = _extract_tables_pdfplumber(page)
                    result["summary"]["tables_found"] += len(tables)

                    # 4. Field / KV detection
                    fields = _extract_fields(raw_text)
                    result["summary"]["fields_found"] += len(fields)

                    # 5. Page classification
                    page_type = _classify_page(raw_text, tables, fields)

                    page_result.update({
                        "type": page_type,
                        "text": raw_text,
                        "tables": tables,
                        "fields": fields,
                    })

                except Exception as exc:
                    logger.error("Error processing page %d: %s", page_num, exc)
                    page_result["type"] = "error"
                    result["summary"]["errors"].append(
                        {"page": page_num, "error": str(exc)}
                    )

                result["pages"].append(page_result)

            result["summary"]["native_pages"] = native_count
            result["summary"]["ocr_pages"] = ocr_count
            result["document"]["type"] = (
                "image_based" if ocr_count > native_count else "text_based"
            )

    except Exception as exc:
        logger.error("Failed to open PDF %s: %s", filepath, exc)
        result["summary"]["errors"].append({"page": 0, "error": str(exc)})

    return result
