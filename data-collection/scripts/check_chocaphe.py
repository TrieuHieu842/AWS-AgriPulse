
import requests
from bs4 import BeautifulSoup

URL = "https://chocaphe.vn/gia-ca-phe-dak-lak.cfx"

response = requests.get(URL, timeout=30)
print("HTTP status:", response.status_code)

response.raise_for_status()

soup = BeautifulSoup(response.text, "html.parser")

print("Title:", soup.title.get_text(strip=True))

tables = soup.find_all("table")

print("Total tables:", len(tables))

for index, table in enumerate(tables, start=1):
    print(f"\n=== TABLE {index} ===")

    for row in table.find_all("tr")[:8]:
        cells = row.find_all(["th", "td"])

        print([
            cell.get_text(strip=True)
            for cell in cells
        ])

print("\n=== FINISHED ===")
