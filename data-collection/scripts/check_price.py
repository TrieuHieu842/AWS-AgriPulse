from pathlib import Path
from bs4 import BeautifulSoup

path = Path(__file__).resolve().parent.parent
html = (path / "fixtures/price/source.html").read_text(
    encoding="utf-8-sig"
)

soup = BeautifulSoup(html, "html.parser")

print("Title:", soup.title.get_text() if soup.title else None)
print("Total tables:", len(soup.find_all("table")))

for i, table in enumerate(soup.find_all("table"), 1):
    print(f"\nTABLE {i}")
    print("Class:", table.get("class"))
    print("ID:", table.get("id"))
    print("Content:", table.get_text(" ", strip=True)[:500])