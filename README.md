# web-capture

Capture authenticated web pages as PNG, JPEG, or PDF files.

## Setup

```powershell
py -3.9 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
```

## Save a login session

```powershell
python save_login.py "https://example.com/login" -o auth.json
```

A visible browser opens. Complete login, including any MFA or CAPTCHA, then press Enter in the terminal.

Keep the generated auth file private. It contains credentials and session cookies.

## Capture a page

```powershell
python fullpage_capture.py "https://example.com/dashboard" --auth auth.json
python fullpage_capture.py "https://example.com/report" --auth auth.json -f pdf -o report.pdf
```

Use `--width`, `--height`, `--timeout`, or `--debug` to tune captures.

## License

MIT License. See [LICENSE](LICENSE).
