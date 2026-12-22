"""Print an HTML page to PDF with a headless Chromium browser."""

import shutil
import subprocess
import sys
from pathlib import Path

BROWSERS = ("google-chrome", "google-chrome-stable", "chromium")
TIMEOUT_SECONDS = 120


def make_pdf(html_path: Path, pdf_path: Path) -> bool:
    """Render html_path to pdf_path; False (with a warning) when no browser or on failure."""
    browser = None
    for name in BROWSERS:
        browser = shutil.which(name)
        if browser:
            break
    if browser is None:
        print("تحذير: لا يوجد متصفح لإنتاج PDF؛ لن يظهر زر التحميل.", file=sys.stderr)
        return False
    command = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        # Lets the remote photographs arrive before the page is printed.
        "--virtual-time-budget=20000",
        f"--print-to-pdf={pdf_path}",
        html_path.resolve().as_uri(),
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        print(f"تحذير: انتهت مهلة إنتاج {pdf_path}.", file=sys.stderr)
        return False
    if result.returncode != 0:
        print(f"تحذير: فشل إنتاج {pdf_path} (رمز الخروج {result.returncode}).", file=sys.stderr)
        return False
    return True
