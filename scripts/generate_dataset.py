"""Generate the synthetic procurement corpus MANDI runs against.

Everything here is fabricated. Vendor names, brands, prices and terms are
invented for demonstration; they are modelled on the shape of real Indian
D2C sourcing paperwork, not copied from it.

The corpus deliberately contains the failure modes that make cross-brand
sourcing hard:

  * the same physical input described five different ways
  * one vendor quoting per-1000-pieces against another quoting per-piece
  * quantities in metric tons against prices per kg
  * a GST-inclusive quote sitting next to GST-exclusive ones
  * volumes written in lakh
  * a WhatsApp negotiation where the headline price is superseded mid-thread
  * a lead time that has quietly doubled since the last quote
  * an MOQ that three brands individually cannot clear but jointly can

Run:  python scripts/generate_dataset.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"


# ---------------------------------------------------------------------------
# PDF rendering
# ---------------------------------------------------------------------------


def render_quote_pdf(path: Path, header: dict, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    y = height - 25 * mm

    c.setFont("Helvetica-Bold", 14)
    c.drawString(20 * mm, y, header["vendor"])
    y -= 6 * mm
    c.setFont("Helvetica", 9)
    for meta in header["address"]:
        c.drawString(20 * mm, y, meta)
        y -= 4.5 * mm

    y -= 4 * mm
    c.setFont("Helvetica-Bold", 12)
    c.drawString(20 * mm, y, "QUOTATION")
    y -= 5 * mm
    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, y, f"Ref: {header['ref']}    Date: {header['date']}")
    y -= 5 * mm
    c.drawString(20 * mm, y, f"To: {header['to']}")
    y -= 8 * mm

    c.setFont("Helvetica", 10)
    for line in lines:
        if y < 25 * mm:
            c.showPage()
            y = height - 25 * mm
            c.setFont("Helvetica", 10)
        if line.startswith("##"):
            c.setFont("Helvetica-Bold", 10)
            c.drawString(20 * mm, y, line[2:].strip())
            c.setFont("Helvetica", 10)
        else:
            c.drawString(20 * mm, y, line)
        y -= 5 * mm

    c.showPage()
    c.save()


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------


def write_pdfs() -> None:
    # 1. Vardhman — amber PET bottles. Priced PER 1000 PIECES.
    render_quote_pdf(
        RAW / "quotes" / "VP-Q-2411-Aurea-bottles.pdf",
        {
            "vendor": "Vardhman Polymers Pvt Ltd",
            "address": [
                "Plot 41/B, Kadaiya Industrial Estate, Nani Daman 396210",
                "GSTIN: 25AABCV1234K1ZQ   |   sales@vardhmanpoly.example",
            ],
            "ref": "VP/QT/2411/0087",
            "date": "04-11-2026",
            "to": "Aurea Personal Care Pvt Ltd, Bengaluru",
        },
        [
            "##Item: PET Bottle Amber 200 ml, 24/410 neck finish",
            "Material: Virgin PET, amber masterbatch. Neck: 24-410.",
            "Weight: 18.5 g +/- 0.5 g. Food grade, migration tested.",
            "",
            "##Commercial terms",
            "All prices are PER 1000 PCS, ex-works Daman, exclusive of GST @18%.",
            "",
            "   Quantity slab (pcs)        Rate (INR per 1000 pcs)",
            "   50,000 and above                     9,600.00",
            "   1,00,000 and above                   9,100.00",
            "   2,50,000 and above                   8,550.00",
            "   5,00,000 and above                   7,900.00",
            "",
            "Minimum order quantity: 50,000 pcs",
            "Lead time: 21 days from receipt of confirmed PO and artwork",
            "Payment terms: 30 days from date of invoice",
            "Freight: Ex-works. Buyer to arrange transport.",
            "Monthly production capacity for this item: 75,000 pcs",
            "This quotation is valid for 45 days from the date above.",
        ],
    )

    # 2. Shakti — same bottle, priced per piece.
    render_quote_pdf(
        RAW / "quotes" / "SP-Q-2411-Curio-bottles.pdf",
        {
            "vendor": "Shakti Plastopack LLP",
            "address": [
                "Survey 218, GIDC Por-Ramangamdi, Vadodara 391243",
                "GSTIN: 24AAKFS8899P1Z8   |   quotes@shaktiplasto.example",
            ],
            "ref": "SPL/2026-27/QT/311",
            "date": "07-11-2026",
            "to": "Curio Haircare Pvt Ltd, Mumbai",
        },
        [
            "##Item: 200ml Amber PET Bottle (24-410)",
            "Amber PET, 24-410 neck, 19 g. Suitable for serum and oil fills.",
            "",
            "##Rate structure - per piece, ex-works Vadodara, GST extra at 18%",
            "",
            "   Above 50,000 pcs        Rs. 8.95 per pc",
            "   Above 1,00,000 pcs      Rs. 8.40 per pc",
            "   Above 2,50,000 pcs      Rs. 8.10 per pc",
            "   Above 5,00,000 pcs      Rs. 7.45 per pc",
            "",
            "MOQ: 50,000 pcs per despatch",
            "Delivery: 25 days ex-works",
            "Payment: 45 days PDC",
            "Capacity: we can commit up to 1,20,000 pcs per month for this SKU",
            "Validity: 30 days",
        ],
    )

    # 3. Shakti — disc-top caps.
    render_quote_pdf(
        RAW / "quotes" / "SP-Q-2411-caps.pdf",
        {
            "vendor": "Shakti Plastopack LLP",
            "address": [
                "Survey 218, GIDC Por-Ramangamdi, Vadodara 391243",
                "GSTIN: 24AAKFS8899P1Z8",
            ],
            "ref": "SPL/2026-27/QT/318",
            "date": "08-11-2026",
            "to": "Curio Haircare Pvt Ltd, Mumbai",
        },
        [
            "##Item: Disc Top Cap 24-410, White PP",
            "Polypropylene, white, matte finish. 24/410 thread.",
            "",
            "##Rate - per piece, ex-works, GST extra",
            "",
            "   50,000 pcs and above        Rs. 2.40",
            "   1,00,000 pcs and above      Rs. 2.28",
            "   2,50,000 pcs and above      Rs. 2.12",
            "   5,00,000 pcs and above      Rs. 2.02",
            "",
            "MOQ: 50,000 pcs",
            "Lead time: 20 days",
            "Payment: 45 days PDC",
            "Capacity: 75,000 pcs per month",
            "Validity: 30 days",
        ],
    )

    # 4. Nutra Herbals — ashwagandha extract.
    render_quote_pdf(
        RAW / "quotes" / "NH-Q-2410-ashwagandha.pdf",
        {
            "vendor": "Nutra Herbals India Pvt Ltd",
            "address": [
                "Plot 12, Sector C, Sanwer Road Industrial Area, Indore 452015",
                "GSTIN: 23AACCN4455L1ZP   |   exports@nutraherbals.example",
            ],
            "ref": "NHI/QTN/2026/1142",
            "date": "29-10-2026",
            "to": "Bramha Ayurveda Pvt Ltd, Jaipur",
        },
        [
            "##Item: Ashwagandha Root Extract 5% Withanolides (HPLC)",
            "Botanical: Withania somnifera. Part used: root.",
            "Assay: 5% withanolides by HPLC. Carrier: maltodextrin.",
            "Heavy metals and pesticide residue within IP limits. COA per batch.",
            "",
            "##Price - INR per kg, ex-works Indore, GST 18% extra",
            "",
            "   500 kg and above           Rs. 2,450 per kg",
            "   2,000 kg and above         Rs. 2,290 per kg",
            "   5,000 kg and above         Rs. 2,140 per kg",
            "",
            "MOQ: 500 kg",
            "Lead time: 30 days",
            "Payment terms: 50% advance, balance against documents",
            "Freight: Ex-works Indore",
            "Capacity: 1,000 kg per month",
            "Validity: 60 days",
        ],
    )

    # 5. Prakash Printers — monocartons. GST-INCLUSIVE pricing.
    render_quote_pdf(
        RAW / "quotes" / "PP-Q-2411-monocarton.pdf",
        {
            "vendor": "Prakash Printers & Packaging",
            "address": [
                "18/4 Meenakshi Nagar, Sivakasi 626123, Tamil Nadu",
                "GSTIN: 33AAFFP2211M1ZR   |   prakashppkg@example.in",
            ],
            "ref": "PPP/QT/26-27/0455",
            "date": "11-11-2026",
            "to": "Bramha Ayurveda Pvt Ltd, Jaipur",
        },
        [
            "##Item: Monocarton 300 GSM FBB, 4 colour offset + matt lamination",
            "Board: 300 GSM FBB. Print: 4 colour offset. Finish: matt lamination.",
            "Die: existing die on record. Reverse printing not included.",
            "",
            "##Rate per carton - RATES ARE INCLUSIVE OF GST @ 18%",
            "",
            "   1,00,000 cartons and above       Rs. 5.75",
            "   5,00,000 cartons and above       Rs. 5.10",
            "   10,00,000 cartons and above      Rs. 4.72",
            "",
            "MOQ: 1,00,000 cartons",
            "Lead time: 18 days",
            "Payment: 30 days",
            "Freight: FOR destination",
            "Capacity: 20,00,000 cartons per month",
            "Validity: 30 days",
            "",
            "Note: rates revised upward this cycle on account of board cost.",
        ],
    )

    # 6. Zenith Fine Chem — niacinamide. MOQ trap lives here.
    render_quote_pdf(
        RAW / "quotes" / "ZF-Q-2411-niacinamide.pdf",
        {
            "vendor": "Zenith Fine Chem Pvt Ltd",
            "address": [
                "Plot 806/B, GIDC Estate, Ankleshwar 393002",
                "GSTIN: 24AADCZ7788N1ZK   |   sales@zenithfinechem.example",
            ],
            "ref": "ZFC/QT/2026/0921",
            "date": "10-11-2026",
            "to": "Halo Cosmetics Pvt Ltd, Gurugram",
        },
        [
            "##Item: Niacinamide USP, assay 99.0% min",
            "Vitamin B3. USP grade. White crystalline powder.",
            "Packing: 25 kg HDPE drum with LDPE liner.",
            "",
            "##Price - INR per kg, ex-works Ankleshwar, GST extra",
            "",
            "   500 kg and above           Rs. 1,095 per kg",
            "   1,000 kg and above         Rs. 1,020 per kg",
            "   2,500 kg and above         Rs.   965 per kg",
            "",
            "MOQ: 500 kg per order. We are unable to break drum quantities below this.",
            "Lead time: 35 days",
            "Payment: 100% advance for first order",
            "Capacity: 750 kg per month",
            "Validity: 30 days",
        ],
    )


def write_chats() -> None:
    chats = RAW / "chats"
    chats.mkdir(parents=True, exist_ok=True)

    # Sanjeevani — ashwagandha. Quantities in MT, prices per kg.
    (chats / "whatsapp_sanjeevani_ashwagandha.txt").write_text(
        """[06/11/2026, 10:14:22] Rohit Mehra (Dhara): Good morning Sanjeevani ji. Need your best
[06/11/2026, 10:14:39] Rohit Mehra (Dhara): Ashwagandha root ext 5% withanolides, HPLC
[06/11/2026, 10:31:05] Sanjeevani Botanicals: Good morning sir. Sending rates
[06/11/2026, 10:33:47] Sanjeevani Botanicals: Ashwagandha Root Extract 5% withanolides (HPLC), maltodextrin carrier
[06/11/2026, 10:33:52] Sanjeevani Botanicals: Rates ex-works Neemuch, GST extra:
[06/11/2026, 10:34:10] Sanjeevani Botanicals: 1 MT and above - Rs 2380 per kg
[06/11/2026, 10:34:18] Sanjeevani Botanicals: 3 MT and above - Rs 2260 per kg
[06/11/2026, 10:34:29] Sanjeevani Botanicals: 6 MT and above - Rs 2095 per kg
[06/11/2026, 10:35:02] Sanjeevani Botanicals: MOQ 1 MT. Delivery 21 days. Payment 30 days.
[06/11/2026, 10:36:44] Rohit Mehra (Dhara): Validity?
[06/11/2026, 10:37:12] Sanjeevani Botanicals: 45 days sir
[06/11/2026, 10:38:30] Rohit Mehra (Dhara): And your monthly capacity on this grade?
[06/11/2026, 10:41:55] Sanjeevani Botanicals: Currently 400 kg per month sir. Expansion line
[06/11/2026, 10:42:01] Sanjeevani Botanicals: commissioning next FY, then we can go to 900
""",
        encoding="utf-8",
    )

    # Vardhman — disc caps. Volumes in lakh.
    (chats / "whatsapp_vardhman_caps.txt").write_text(
        """[09/11/2026, 16:02:11] Sunil Kadam (Vardhman): Sir as discussed, disc top cap 24-410 white PP
[09/11/2026, 16:02:40] Sunil Kadam (Vardhman): Rate ex-works Daman, GST extra
[09/11/2026, 16:03:05] Sunil Kadam (Vardhman): 50k+ = 2.42, 1 lakh+ = 2.35, 3 lakh+ = 2.15, 6 lakh+ = 1.98
[09/11/2026, 16:03:33] Sunil Kadam (Vardhman): all per piece. MOQ 50000 pcs
[09/11/2026, 16:04:02] Sunil Kadam (Vardhman): lead time 18 days, payment 30 days
[09/11/2026, 16:05:19] Sunil Kadam (Vardhman): capacity 1 lakh pcs per month, can stretch to 1.2 lakh
[09/11/2026, 16:06:40] Priya Nair (Aurea): Validity on this?
[09/11/2026, 16:07:02] Sunil Kadam (Vardhman): 30 days ma'am
""",
        encoding="utf-8",
    )

    # The hard one: a superseded price mid-negotiation.
    # Any parser that grabs "the first number that looks like a price" gets this wrong.
    (chats / "whatsapp_vardhman_bottles_revised.txt").write_text(
        """[12/11/2026, 11:20:44] Priya Nair (Aurea): Sunil ji, Shakti has come back sharper on the amber 200ml
[12/11/2026, 11:21:30] Sunil Kadam (Vardhman): Ma'am our quote VP/QT/2411/0087 stands, 9100 per 1000 at 1 lakh
[12/11/2026, 11:23:10] Priya Nair (Aurea): That is not workable. We are looking at 2.5 lakh+ across brands
[12/11/2026, 11:41:02] Sunil Kadam (Vardhman): Let me check with factory
[12/11/2026, 12:55:18] Sunil Kadam (Vardhman): Ma'am I can do 8.95 per pc at 2.5 lakh
[12/11/2026, 12:58:40] Priya Nair (Aurea): Still above the other offer on landed basis
[12/11/2026, 14:12:07] Sunil Kadam (Vardhman): Ok ma'am, final from our side
[12/11/2026, 14:12:31] Sunil Kadam (Vardhman): 8.75 per pc for 2.5 lakh and above, this is our best
[12/11/2026, 14:12:58] Sunil Kadam (Vardhman): please ignore the 8.95 I sent earlier, that was without the
[12/11/2026, 14:13:04] Sunil Kadam (Vardhman): masterbatch revision. 8.75 is final. Validity 15 days
[12/11/2026, 14:20:11] Priya Nair (Aurea): Noted, will revert
""",
        encoding="utf-8",
    )


def write_emails() -> None:
    emails = RAW / "emails"
    emails.mkdir(parents=True, exist_ok=True)

    (emails / "sanjeevani_leadtime_revision.txt").write_text(
        """From: exports@sanjeevanibotanicals.example
To: rohit.mehra@dharawellness.example; sourcing@think9.example
Date: 14 Nov 2026 09:48
Subject: Revision in delivery schedule - Ashwagandha 5% - Sanjeevani Botanicals

Dear Rohit ji,

Further to our WhatsApp exchange of 6th November, we need to revise the delivery
commitment shared for Ashwagandha Root Extract 5% Withanolides.

Owing to a shortfall in root procurement this season in the Neemuch belt and a
scheduled shutdown of our extraction line for statutory maintenance, the lead
time for this grade stands revised from 21 days to 45 days with immediate effect.

Our committed monthly despatch capability for this grade remains 400 kg per
month until the new line is commissioned. We would request you to place a rolling
schedule rather than spot orders so that we can plan the campaign.

Prices as quoted remain unchanged and valid.

Regards,
Mahesh Vyas
Sanjeevani Botanicals Pvt Ltd, Neemuch
""",
        encoding="utf-8",
    )

    (emails / "prakash_price_revision_notice.txt").write_text(
        """From: prakashppkg@example.in
To: sourcing@think9.example
Date: 11 Nov 2026 18:02
Subject: Price revision notice - monocartons - effective Q4

Dear Sir/Madam,

Please note that FBB board prices from our mill have moved up sharply over the
last two quarters. Accordingly our monocarton rates stand revised as per the
attached quotation PPP/QT/26-27/0455 dated 11-11-2026.

We are aware this is a material increase over the rates we have been billing you
at through this year. We have absorbed part of the increase. Kindly note that we
remain the only approved vendor on your die record for this carton and we would
be glad to support a phased implementation if that helps your planning.

Regards,
K. Prakash
Prakash Printers & Packaging
""",
        encoding="utf-8",
    )


def write_tabular() -> None:
    RAW.mkdir(parents=True, exist_ok=True)

    demand_rows = [
        # brand, sku_id, annual_qty, incumbent_vendor, incumbent_unit_price (ex-works, ex-GST)
        ("Aurea", "PKG-PET-AMBER-200", 180_000, "Vardhman Polymers", 9.10),
        ("Curio", "PKG-PET-AMBER-200", 240_000, "Shakti Plastopack", 8.40),
        ("Flora", "PKG-PET-AMBER-200", 120_000, "Vardhman Polymers", 9.60),
        ("Ember", "PKG-PET-AMBER-200", 96_000, "Shakti Plastopack", 8.95),
        ("Aurea", "PKG-CAP-DISC-24", 180_000, "Vardhman Polymers", 2.35),
        ("Curio", "PKG-CAP-DISC-24", 240_000, "Shakti Plastopack", 2.28),
        ("Flora", "PKG-CAP-DISC-24", 120_000, "Vardhman Polymers", 2.42),
        ("Ember", "PKG-CAP-DISC-24", 96_000, "Vardhman Polymers", 2.35),
        ("Bramha", "ING-ASHW-KSM-5", 4_200, "Nutra Herbals India", 2_290.0),
        ("Dhara", "ING-ASHW-KSM-5", 1_800, "Sanjeevani Botanicals", 2_380.0),
        ("Gully", "ING-ASHW-KSM-5", 900, "Nutra Herbals India", 2_450.0),
        ("Halo", "ING-NIAC-99", 220, "Zenith Fine Chem", 1_180.0),
        ("Aurea", "ING-NIAC-99", 380, "Zenith Fine Chem", 1_150.0),
        ("Bramha", "PKG-MONO-CTN-300", 400_000, "Prakash Printers", 4.10),
        ("Dhara", "PKG-MONO-CTN-300", 250_000, "Prakash Printers", 4.10),
        ("Gully", "PKG-MONO-CTN-300", 150_000, "Prakash Printers", 4.35),
    ]
    with (RAW / "demand_plan.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["brand", "sku_id", "annual_qty", "incumbent_vendor", "incumbent_unit_price"])
        w.writerows(demand_rows)

    # Trailing-12-month observed prices, ex-GST, ex-works, per canonical unit.
    # The risk sentinel compares fresh quotes against the median of these.
    history_rows = [
        ("PKG-PET-AMBER-200", "Vardhman Polymers", "2026-02-10", 9.05),
        ("PKG-PET-AMBER-200", "Vardhman Polymers", "2026-05-18", 9.10),
        ("PKG-PET-AMBER-200", "Vardhman Polymers", "2026-08-22", 9.15),
        ("PKG-PET-AMBER-200", "Shakti Plastopack", "2026-03-02", 8.55),
        ("PKG-PET-AMBER-200", "Shakti Plastopack", "2026-07-14", 8.40),
        ("PKG-CAP-DISC-24", "Vardhman Polymers", "2026-04-09", 2.38),
        ("PKG-CAP-DISC-24", "Vardhman Polymers", "2026-09-01", 2.35),
        ("PKG-CAP-DISC-24", "Shakti Plastopack", "2026-06-11", 2.30),
        ("ING-ASHW-KSM-5", "Nutra Herbals India", "2026-01-20", 2_310.0),
        ("ING-ASHW-KSM-5", "Nutra Herbals India", "2026-06-05", 2_290.0),
        ("ING-ASHW-KSM-5", "Sanjeevani Botanicals", "2026-05-30", 2_355.0),
        ("ING-NIAC-99", "Zenith Fine Chem", "2026-03-15", 1_140.0),
        ("ING-NIAC-99", "Zenith Fine Chem", "2026-08-08", 1_120.0),
        ("PKG-MONO-CTN-300", "Prakash Printers", "2026-01-11", 4.05),
        ("PKG-MONO-CTN-300", "Prakash Printers", "2026-04-19", 4.10),
        ("PKG-MONO-CTN-300", "Prakash Printers", "2026-07-27", 4.12),
        ("PKG-MONO-CTN-300", "Prakash Printers", "2026-09-30", 4.08),
    ]
    with (RAW / "price_history.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["sku_id", "vendor", "observed_on", "unit_price_ex_gst"])
        w.writerows(history_rows)

    # What the vendor told us last time, so drift is measurable.
    prior_rows = [
        ("Vardhman Polymers", "PKG-PET-AMBER-200", 21, "2026-08-22"),
        ("Shakti Plastopack", "PKG-PET-AMBER-200", 25, "2026-07-14"),
        ("Vardhman Polymers", "PKG-CAP-DISC-24", 18, "2026-09-01"),
        ("Shakti Plastopack", "PKG-CAP-DISC-24", 20, "2026-06-11"),
        ("Nutra Herbals India", "ING-ASHW-KSM-5", 30, "2026-06-05"),
        ("Sanjeevani Botanicals", "ING-ASHW-KSM-5", 21, "2026-05-30"),
        ("Zenith Fine Chem", "ING-NIAC-99", 35, "2026-08-08"),
        ("Prakash Printers", "PKG-MONO-CTN-300", 18, "2026-09-30"),
    ]
    with (RAW / "vendor_history.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["vendor", "sku_id", "prior_lead_time_days", "as_of"])
        w.writerows(prior_rows)


def main() -> int:
    write_pdfs()
    write_chats()
    write_emails()
    write_tabular()
    n = sum(1 for _ in RAW.rglob("*") if _.is_file())
    print(f"Wrote {n} files under {RAW}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
