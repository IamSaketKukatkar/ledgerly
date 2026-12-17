# Setup

This guide takes you from a fresh clone to a running UI, the demo data, the CLI, and the optional LLM fallback.

## Requirements

- Python 3.11, 3.12 or 3.13
- Git
- About 150 MB of disk for the virtual environment
- No GPU, no API keys and no model downloads for the default setup
- Text-based PDF invoices (scanned images need OCR first)

## 1. Clone

```bash
git clone https://github.com/IamSaketKukatkar/ledgerly.git
cd ledgerly
```

## 2. Create a virtual environment and install

### macOS and Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

### Windows (PowerShell)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

If PowerShell refuses to run the activation script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or use `.venv\Scripts\activate.bat` from `cmd.exe`.

The `dev` extra adds pytest, ruff, httpx and fpdf2 (used to regenerate the sample invoices). For a runtime-only install use `pip install -e .`.

## 3. Run the web UI

```bash
python -m ledgerly serve --port 8108
```

Open <http://127.0.0.1:8108>. Use `--host` to listen elsewhere (it binds to `127.0.0.1` by default, so nothing is exposed to your network).

Without `--demo` the register starts empty. Upload PDFs with **Upload** (or drag them onto the window), or use **Paste text** for an invoice that arrived as an e-mail body. Invoices, corrections and the uploaded PDFs are saved in `./.ledgerly/` relative to where you start the server; set `LEDGERLY_HOME` to keep them elsewhere.

## 4. Demo mode

```bash
python -m ledgerly serve --port 8108 --demo
```

Loads the 30 synthetic invoices from `ledgerly/data/samples/` into memory (nothing is written to disk, and a restart resets your edits). A short tour:

1. **Register** lists all 30. Seven are *Failed* and one needs *Review*; the Issues column says why. Press `/` to search, arrow keys to move, `Enter` to open.
2. Open **Bluejay Studio Lighting Co · BJ/1104**. The issue panel reads "Invoice total is ₹14,027.20 but taxable ₹11,040.00 + tax ₹1,987.20 = ₹13,027.20". Hover the *Invoice total* row to see where it was read on the PDF.
3. Change the total to `13027.20` and press `Ctrl+S` (or **Save & re-check**). The invoice turns *Passed* and the field is marked *Edited*.
4. Press `J` and `K` to step through the others: the bad GSTIN check character (Narmada), CGST + SGST charged by a Rajasthan vendor (Saffronfield), the re-sent Godavari invoice flagged as a duplicate.
5. **Monthly summary** (`3`) shows November 2026 by vendor and by GST rate, ITC eligible, and the credit held back with reasons.
6. **Export** downloads the workbook, the GSTR B2B rows or the summary for the month you are viewing.

## 5. CLI

| Command | What it does |
| --- | --- |
| `python -m ledgerly serve [--port 8108] [--host 127.0.0.1] [--demo]` | Start the web UI. |
| `python -m ledgerly extract FILE [FILE ...]` | Extract and validate PDFs or `.txt` files; prints fields with confidence, line items, tax lines and every check. Files are checked against each other for duplicates. |
| `python -m ledgerly extract ... --json` | Same, as JSON. |
| `python -m ledgerly extract ... --strict` | Exit with status 1 if any invoice fails a check (handy in scripts). |
| `python -m ledgerly extract ... --llm auto\|never\|always` | Control the optional LLM fallback (default `auto`). |
| `python -m ledgerly evaluate [--set samples\|holdout\|all]` | Field-level accuracy and check detection against the ground truth. `--markdown` prints the README table, `--json` everything. Rules only unless you pass `--llm auto`. |
| `python -m ledgerly export FILE ... --out x.xlsx [--month 2026-11]` | Write the Excel workbook. With `--out x.csv` it writes GSTR B2B rows; add `--summary` for the monthly summary CSV. |
| `python -m ledgerly samples [--out DIR]` | Regenerate the sample and held-out invoices and their ground truth (needs `fpdf2`). |

After `pip install -e .` the same commands are available as `ledgerly ...`.

## 6. Optional LLM fallback

Ledgerly can ask any server that implements the OpenAI-compatible `/chat/completions` API to read invoices the rules struggle with. Nothing is sent anywhere unless you set the variables below.

With `--llm auto` (the default for `extract` and uploads) the model is called only when the rules miss a required field, are unsure of one, or find no line items. Rule values the extractor is confident about are never overwritten. Whatever the model returns is validated by the same checks as rule output, so a misread GSTIN or a total that does not add up is still flagged. In the UI, **Re-extract with LLM** appears on the review screen once an endpoint is configured.

### Hosted provider example

```bash
export LEDGERLY_LLM_BASE_URL="https://api.openai.com/v1"
export LEDGERLY_LLM_API_KEY="your-api-key"
export LEDGERLY_LLM_MODEL="gpt-4o-mini"
```

Any other OpenAI-compatible provider works the same way: set its base URL (ending in `/v1` or whatever prefix it documents), key and model name. Invoice text is sent to that provider, so check its data policy before using real invoices.

### Local example with Ollama

```bash
ollama pull llama3.1:8b

export LEDGERLY_LLM_BASE_URL="http://localhost:11434/v1"
export LEDGERLY_LLM_MODEL="llama3.1:8b"
```

No API key is needed for Ollama, and invoices never leave your machine. On Windows PowerShell use `$env:LEDGERLY_LLM_MODEL = "llama3.1:8b"` instead of `export`.

Then, for example:

```bash
python -m ledgerly extract messy-invoice.pdf --llm auto
python -m ledgerly evaluate --llm auto      # measure the fallback on the held-out set
```

### Environment variables

| Variable | Default | Used for |
| --- | --- | --- |
| `LEDGERLY_LLM_BASE_URL` | unset | Base URL of an OpenAI-compatible chat API. Required for the optional LLM. |
| `LEDGERLY_LLM_API_KEY` | unset | Bearer token for that API. Leave unset for local servers. |
| `LEDGERLY_LLM_MODEL` | unset | Model name. Required for the optional LLM. |
| `LEDGERLY_HOME` | `./.ledgerly` | Where invoices (`invoices.json`) and uploaded PDFs (`files/`) are stored when not in demo mode. |

The status bar in the UI says whether the optional LLM is on; values are never shown.

## 7. Tests and lint

```bash
pytest            # runs offline in a few seconds; HTTP to the LLM is mocked
ruff check .
ruff format --check .
```

CI runs the same commands on Python 3.11, 3.12 and 3.13 (`.github/workflows/ci.yml`).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Address already in use` on start | Another process holds port 8108. Use `--port 8110`, or stop the other process (`lsof -i :8108` on macOS/Linux). |
| `ModuleNotFoundError: No module named 'ledgerly'` | Activate the virtual environment and run `pip install -e .` from the repository root. |
| "The PDF has no text layer" | The PDF is a scan or photo. Run OCR (for example `ocrmypdf in.pdf out.pdf`) and upload the result. |
| Most fields missing on a vendor's invoices | Their layout uses labels the rules do not know. Correct the fields in the review screen, or configure the optional LLM and use **Re-extract with LLM**. |
| "Optional LLM is not configured" | Set `LEDGERLY_LLM_BASE_URL` and `LEDGERLY_LLM_MODEL`, then restart the server. |
| "Optional LLM request failed" | Check that the base URL includes the API prefix (for example `/v1`) and that `curl $LEDGERLY_LLM_BASE_URL/models` responds. |
| A correct invoice is flagged as a duplicate | Another invoice from the same vendor GSTIN has the same number (ignoring spaces and punctuation). Delete whichever copy is wrong; the flag clears automatically. |
| Edits disappeared after restart | Demo mode keeps everything in memory. Start without `--demo` to persist to `LEDGERLY_HOME`. |
| Want a clean slate | Stop the server and delete the `.ledgerly` folder (or your `LEDGERLY_HOME`). |
