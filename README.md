# TaxPrep 2026 — Local Windows 11 Desktop Application

100% offline Windows 11 desktop application for preparing **2026 U.S. Individual Federal Tax Returns** based on official 2026 IRS forms and draft instructions.

## Features
- **100% Local & Private**: No cloud uploads or external network calls. All profiles, vaulted documents, and exported PDFs stay on your Windows 11 PC under `user_data/`.
- **2026 IRS Calculation Engine**:
  - **Form 1040 (2026)**: Exact 2026 Tax Table (`$0–$100,000`), Tax Computation Worksheet (`$100,000+`), Qualified Dividends & Capital Gain Worksheet, Social Security Benefits Worksheet, Standard Deduction (`$16,100` Single/MFS, `$32,200` MFJ/QSS, `$24,150` HOH + `$1,650/$2,050` age 65+/blind), Line 12f non-itemizer cash charity (`$1,000`/`$2,000`), CTC (`$2,200` / `$1,700` refundable ACTC), ODC (`$500`), QBI (`Line 13b`), and 2026 EIC Table (`$12,200` investment cap).
  - **Schedule 1 (2026)**: Additional income, Self-Employment Tax & 50% deduction (`$184,500` SS wage base), Traditional IRA & Student Loan Interest 2026 worksheets, Medicaid waiver exclusion (`Line 8s`).
  - **Schedule 1-A (2026)**: Part I MAGI, Part II No Tax on Tips (`$25,000`), Part III No Tax on Overtime (`$12,500`/`$25,000`), Part IV No Tax on Car Loan Interest (`$10,000` with Form 1098-VLI & VIN checks), and Part V Enhanced Deduction for Seniors (`$6,000`/`$12,000`).
  - **Schedule 2 & Schedule 3 (2026)**: SE Tax, Additional Medicare Tax (Form 8959), NIIT (Form 8960), 10% early retirement tax, Foreign Tax Credit, and Excess Social Security withheld (`>$11,439` across multiple employers).
  - **Form W-4 & Form 1040-ES (2026)**: Complete Multiple Jobs Tables, Step 4(b) Deductions Worksheet, and 2026 Quarterly Estimated Tax Worksheet & Vouchers 1–4.
- **Official Filled PDF Export**: Generates filled official 2026 IRS PDFs (`Form 1040`, `Schedule 1`, `Schedule 1-A`, `Schedule 2`, `Schedule 3`, `Form W-4`, `Form 1040-ES`, or Combined Return Packet in IRS Attachment Sequence order).
- **Document Vault & Offline Extraction**: Attach `W-2`, `1099-INT`, `1099-DIV`, `1099-R`, `1099-NEC`, `1099-MISC`, `1099-K`, `SSA-1099`, and `1098-VLI` files (PDF or scanned image with Windows 11 local WinRT OCR fallback) and apply extracted values directly into your return.
- **Bilingual Interface**: English by default with instant **EN / ES** language toggle.

## How to Run
Double-click `launch.bat` or run:
```powershell
.\.venv\Scripts\python.exe run_app.py
```

## Run Automated Tests
```powershell
.\.venv\Scripts\pytest.exe tests/ -v
```
