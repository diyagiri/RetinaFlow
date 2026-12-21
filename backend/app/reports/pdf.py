"""One-page patient report: plain-language result, referral urgency, next screening date."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ..ai.engine import GRADE_NAMES, URGENCY_DAYS, URGENCY_LABEL
from ..models import Screening

PLAIN = {
    0: "No signs of diabetic eye disease were found.",
    1: "Very early, mild changes were found. These do not need treatment now.",
    2: "Changes were found that need a check by an eye specialist.",
    3: "Serious changes were found. You need to see an eye specialist soon.",
    4: "Advanced changes were found that can harm your sight. You need to see an eye specialist urgently.",
}
URGENCY_COLOUR = {"urgent": colors.HexColor("#b91c1c"), "1_month": colors.HexColor("#c2410c"),
                  "6_months": colors.HexColor("#a16207"), "12_months": colors.HexColor("#15803d")}


def plain_language(s: Screening) -> str:
    if s.final_ungradable:
        return ("The photos of your eyes were not clear enough to check. This often happens with cataract. "
                "Please see an eye specialist for a full examination.")
    worst = max(g for g in (s.final_grade_left, s.final_grade_right) if g is not None)
    text = PLAIN[worst]
    if s.final_dme:
        text += " There may be swelling at the centre of the retina (macular edema)."
    return text


def render_report(s: Screening, out: Path, site: str) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    p = s.patient
    c = canvas.Canvas(str(out), pagesize=A4)
    w, h = A4
    y = h - 20 * mm

    c.setFillColor(colors.HexColor("#0f766e"))
    c.rect(0, h - 14 * mm, w, 14 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(15 * mm, h - 9 * mm, "RetinaFlow  |  Diabetic eye screening report")
    c.setFont("Helvetica", 9)
    c.drawRightString(w - 15 * mm, h - 9 * mm, site)

    y -= 8 * mm
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(15 * mm, y, p.name)
    c.setFont("Helvetica", 10)
    c.drawString(15 * mm, y - 6 * mm, f"MRN {p.mrn}   Age {p.age}   Sex {p.sex}   "
                                      f"Diabetes {p.diabetes_type}, {p.diabetes_years} years")
    screened = (s.captured_at or s.created_at)
    c.drawString(15 * mm, y - 12 * mm, f"Screened {screened:%d %b %Y}   Report signed {s.signed_at:%d %b %Y %H:%M} "
                                       f"by {s.signed_by}")

    y -= 24 * mm
    urgency = s.referral_urgency or "12_months"
    c.setFillColor(URGENCY_COLOUR[urgency])
    c.roundRect(15 * mm, y - 14 * mm, w - 30 * mm, 16 * mm, 3 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(20 * mm, y - 8 * mm, f"Next step: {URGENCY_LABEL[urgency]}")

    y -= 26 * mm
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(15 * mm, y, "What we found")
    c.setFont("Helvetica", 11)
    text = c.beginText(15 * mm, y - 6 * mm)
    line = ""
    for word in plain_language(s).split():
        if c.stringWidth(line + " " + word, "Helvetica", 11) > w - 30 * mm:
            text.textLine(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    text.textLine(line)
    c.drawText(text)

    y -= 30 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(15 * mm, y, "Details for your doctor")
    c.setFont("Helvetica", 10)
    rows = [("Right eye", s.final_grade_right), ("Left eye", s.final_grade_left)]
    for i, (eye, g) in enumerate(rows):
        val = "Ungradable" if g is None else f"{GRADE_NAMES[g]} (ICDR {g})"
        c.drawString(20 * mm, y - (7 + 6 * i) * mm, f"{eye}: {val}")
    c.drawString(20 * mm, y - 19 * mm, f"Macular edema suspected: {'Yes' if s.final_dme else 'No'}")

    # thumbnails of the accepted photos
    imgs = {i.eye: i for i in s.accepted_images()}
    x = 15 * mm
    for eye in ("R", "L"):
        if eye in imgs and Path(imgs[eye].file_path).exists():
            c.drawImage(ImageReader(imgs[eye].file_path), x, y - 80 * mm, 55 * mm, 55 * mm)
            c.drawString(x, y - 84 * mm, "Right eye" if eye == "R" else "Left eye")
            x += 60 * mm

    y -= 96 * mm
    next_screen = (s.signed_at + timedelta(days=URGENCY_DAYS["12_months"])).strftime("%B %Y")
    c.setFont("Helvetica-Bold", 11)
    c.drawString(15 * mm, y, f"Next diabetic eye screening: {next_screen}")
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawString(15 * mm, y - 6 * mm, "Keep your blood sugar, blood pressure and cholesterol under control to protect your sight.")
    c.drawString(15 * mm, 15 * mm, "Graded with AI decision support and confirmed by an eye doctor. "
                                   "PORTFOLIO PROTOTYPE: synthetic patient, not a medical record.")
    c.showPage()
    c.save()
    return out
