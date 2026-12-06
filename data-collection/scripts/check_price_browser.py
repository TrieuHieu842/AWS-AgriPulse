
from pathlib import Path
from playwright.sync_api import sync_playwright

URL = "https://giacaphe.com/gia-ca-phe-noi-dia/"

output = Path("fixtures/price")
output.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)

    try:
        page = browser.new_page(
            viewport={"width": 1440, "height": 1000}
        )

        response = page.goto(
            URL,
            wait_until="domcontentloaded",
            timeout=60000
        )

        print("HTTP status:", response.status)

        if response.status != 200:
            raise RuntimeError("Unexpected HTTP status")

        page.wait_for_timeout(8000)

        page.screenshot(
            path=str(output / "browser.png"),
            full_page=False
        )

        print("Screenshot saved")

    finally:
        browser.close()
