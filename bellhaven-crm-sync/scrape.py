"""Copy every home from the website. Follows links from the homepage AND the directory,
because one home (Findlay) is linked only from the homepage."""
import html
import re
import urllib.request

import config


def fetch(path):
    with urllib.request.urlopen(config.BASE_URL + path, timeout=30) as response:
        return response.read().decode("utf8")


def parse_home(path, page):
    page = re.sub(r"<(style|script).*?</\1>", "", page, flags=re.S)
    text = [t.strip() for t in html.unescape(re.sub(r"<[^>]+>", "\n", page)).split("\n") if t.strip()]
    i, j = text.index("Address"), text.index("Care Offerings")
    city, state, zip_code = re.fullmatch(r"(.+), ([A-Z]{2}) (\d{5})", text[i + 2]).groups()
    end = next(k for k in range(j + 1, len(text)) if text[k] in ("Administrator", "Phone") or text[k].startswith("←"))
    return {
        "url": path, "name": text[i - 1], "street": text[i + 1], "city": city, "state": state,
        "zip": zip_code, "care": text[j + 1:end],
        "phone": text[text.index("Phone") + 1] if "Phone" in text else "",
    }


def scrape():
    todo, seen, homes = ["/", "/communities"], set(), []
    while todo:
        path = todo.pop(0)
        if path in seen:
            continue
        seen.add(path)
        page = fetch(path)
        for link in re.findall(r'href="([^"#]+)"', page):
            link = html.unescape(link)
            if link.startswith("?"):
                link = "/communities" + link
            if link.startswith("/communities"):
                todo.append(link)
        if path.startswith("/communities/"):
            homes.append(parse_home(path, page))
    return homes
