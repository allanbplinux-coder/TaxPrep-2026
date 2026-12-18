# Third-Party Open-Source Licenses

TaxPrep Local (including its integrated TextoDocx module) is original software. It uses the following open-source libraries and dictionary assets under their respective licenses:

| Component | Purpose | License |
|---|---|---|
| **pywebview** | Desktop window host (WebView2 on Windows) | BSD-3-Clause |
| **ReportLab** | Local PDF generation (IRS Form 1040 overlays, Bilingual Waiver, Notes, TextoDocx US Letter PDF export) | BSD-3-Clause |
| **pypdfium2** (Google PDFium) | Local PDF page rendering & selectable text extraction | Apache-2.0 / BSD-3-Clause |
| **pypdf** | Local PDF overlay merging, packet assembly, widget flattening & AcroForm inspection | BSD-3-Clause |
| **Pillow** | Local image decoding, signature handling & icon generation | MIT-CMU (HPND) |
| **PyEnchant** (Enchant / Nuspell / Hunspell) | Local offline ES/EN spellchecking engine for TextoDocx | LGPL-2.1-or-later |
| **pyspellchecker** | Word frequency ranking & offline fallback | MIT |
| **RLA-ES Spanish Dictionary (`app/dictionaries/es_ES.*`)** | Offline Spanish spellcheck dictionary | MPL-1.1+ / LGPL-3.0+ / GPL-3.0+ (selected under MPL / LGPL; see `app/dictionaries/es_ES.license.txt`) |
| **SCOWL English Dictionary (`app/dictionaries/en_US.*`)** | Offline English spellcheck dictionary | Permissive SCOWL / BSD-MIT style (see `app/dictionaries/en_US.license.txt`) |
| **pytest** *(tests)* | Automated test runner | MIT |
