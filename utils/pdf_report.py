from datetime import datetime, timezone
from typing import List


def _pdf_escape(text: str) -> str:
    """Escape text for PDF literal strings (ASCII-safe)."""
    clean = (text or "").encode("latin-1", errors="replace").decode("latin-1")
    return clean.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_campuscare_pdf(
    report_title: str,
    subtitle: str,
    kpi_lines: List[str],
    section_heading: str,
    table_headers: List[str],
    table_rows: List[List[str]],
    col_widths: List[int],
) -> bytes:
    """
    Generate a crisp, multi-page branded PDF 1.4 report using Python stdlib only.
    Returns raw PDF bytes ready for Flask Response(mimetype='application/pdf').
    """
    generated_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    page_w, page_h = 595, 842  # A4 portrait
    margin_x = 36

    pages_streams: List[str] = []

    def new_page_header(is_first: bool) -> tuple:
        cmds = []
        # Deep Navy Header Banner
        cmds.append("0.043 0.071 0.157 rg")
        cmds.append(f"0 {page_h - 84} {page_w} 84 re f")
        # Cyan/Violet Accent Stripe
        cmds.append("0.024 0.714 0.831 rg")
        cmds.append(f"0 {page_h - 88} {page_w} 4 re f")

        # Branding Title
        cmds.append("1 1 1 rg")
        cmds.append("BT /F2 18 Tf 36 798 Td (CampusCare - Smart Campus Platform) Tj ET")
        cmds.append("0.647 0.953 0.988 rg")
        cmds.append(f"BT /F1 9.5 Tf 36 780 Td (Report. Track. Resolve.  |  Generated: {_pdf_escape(generated_str)}) Tj ET")

        y = page_h - 114
        if is_first:
            cmds.append("0.043 0.071 0.157 rg")
            cmds.append(f"BT /F2 15 Tf {margin_x} {y} Td ({_pdf_escape(report_title)}) Tj ET")
            y -= 18
            cmds.append("0.278 0.333 0.412 rg")
            cmds.append(f"BT /F1 10 Tf {margin_x} {y} Td ({_pdf_escape(subtitle)}) Tj ET")
            y -= 20

            # Summary KPI Box
            box_h = 18 + len(kpi_lines) * 15
            cmds.append("0.953 0.965 1.0 rg")
            cmds.append(f"{margin_x} {y - box_h} {page_w - 2 * margin_x} {box_h} re f")
            cmds.append("0.78 0.824 0.996 RG 1 w")
            cmds.append(f"{margin_x} {y - box_h} {page_w - 2 * margin_x} {box_h} re S")

            ky = y - 16
            cmds.append("0.043 0.071 0.157 rg")
            for kline in kpi_lines:
                cmds.append(f"BT /F2 9.5 Tf {margin_x + 12} {ky} Td ({_pdf_escape(kline)}) Tj ET")
                ky -= 15
            y -= box_h + 22

        # Section Heading
        cmds.append("0.31 0.275 0.898 rg")
        cmds.append(f"BT /F2 11.5 Tf {margin_x} {y} Td ({_pdf_escape(section_heading)}) Tj ET")
        y -= 16

        # Table Header Row
        cmds.append("0.043 0.071 0.157 rg")
        cmds.append(f"{margin_x} {y - 18} {page_w - 2 * margin_x} 20 re f")
        cmds.append("1 1 1 rg")
        cx = margin_x + 6
        for h_txt, w_px in zip(table_headers, col_widths):
            cmds.append(f"BT /F2 8.5 Tf {cx} {y - 11} Td ({_pdf_escape(h_txt)}) Tj ET")
            cx += w_px
        y -= 24
        return cmds, y

    cmds, y = new_page_header(is_first=True)
    row_idx = 0
    for row in table_rows:
        if y < 58:
            # Footer on current page
            cmds.append("0.4 0.45 0.55 rg")
            cmds.append(f"BT /F1 8 Tf {margin_x} 24 Td (CampusCare Analytics & Operations Report) Tj ET")
            pages_streams.append("\n".join(cmds))
            cmds, y = new_page_header(is_first=False)

        if row_idx % 2 == 1:
            cmds.append("0.973 0.98 1.0 rg")
            cmds.append(f"{margin_x} {y - 14} {page_w - 2 * margin_x} 18 re f")

        cmds.append("0.059 0.09 0.165 rg")
        cx = margin_x + 6
        for cell_txt, w_px in zip(row, col_widths):
            max_chars = max(8, int(w_px / 4.7))
            val = str(cell_txt or "")
            if len(val) > max_chars:
                val = val[: max_chars - 2] + ".."
            cmds.append(f"BT /F1 8 Tf {cx} {y - 8} Td ({_pdf_escape(val)}) Tj ET")
            cx += w_px

        cmds.append("0.886 0.91 0.941 RG 0.5 w")
        cmds.append(f"{margin_x} {y - 14} m {page_w - margin_x} {y - 14} l S")
        y -= 18
        row_idx += 1

    cmds.append("0.4 0.45 0.55 rg")
    cmds.append(f"BT /F1 8 Tf {margin_x} 24 Td (CampusCare Analytics & Operations Report - End of Report) Tj ET")
    pages_streams.append("\n".join(cmds))

    # Assemble PDF object graph
    objects: List[bytes] = []

    def add_obj(content: bytes) -> int:
        objects.append(content)
        return len(objects)

    # 1: Catalog, 2: Pages, 3: F1 Helvetica, 4: F2 Helvetica-Bold
    add_obj(b"")  # placeholder 1
    add_obj(b"")  # placeholder 2
    f1_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    f2_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids = []
    for stream_text in pages_streams:
        stream_bytes = stream_text.encode("latin-1", errors="replace")
        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_w} {page_h}] "
            f"/Resources << /Font << /F1 {f1_id} 0 R /F2 {f2_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(page_id)

    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_ids)} >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj_bytes in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(obj_bytes)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(out)
