#!/usr/bin/env python3
"""Reads the public preview of a Telegram channel (t.me/s/<channel>) and writes the
last 7 days of vacancy posts to docs/vacancies.json. No API keys, no AI, no cost."""
import json, re, sys, time
from datetime import datetime, timedelta, timezone
import requests
from bs4 import BeautifulSoup

CHANNEL = "edustaffs"
DAYS = 7
OUT = "docs/vacancies.json"
SKIP_USERS = {"entrepreneur_j", "edustaffs", "edulink_ads", "eduuz", "cyberpolice_iiv"}
KEYWORDS = ["vakansiya", "вакансия", "ish beruvchi", "ishga taklif", "ish haqi", "maosh", "maoş",
            "kerak", "требуется", "требуются", "приглашаем", "murojaat", "для связи"]
EXCLUDE = ["addlist", "so'rovnoma", "#reklama"]          # ads, surveys, channel promos
Q = r"['‘’ʻ`]?"
CITIES = {
    "Toshkent": r"to[sş]hkent|ташкент|tashkent", "Samarqand": r"samarqand|самарканд",
    "Buxoro": r"buxoro|бухар", "Farg'ona": rf"farg{Q}ona|фергана|qo{Q}qon|rishton|dang{Q}ara",
    "Andijon": r"andijon|андижан", "Namangan": r"namangan|наманган",
    "Qashqadaryo": r"qashqadaryo|qarshi|shahrisabz", "Surxondaryo": r"surxondaryo|termiz",
    "Jizzax": r"jizzax", "Sirdaryo": r"sirdaryo|guliston", "Navoiy": r"navoiy",
    "Xorazm": r"xorazm|urganch|xiva", "Qoraqalpog'iston": r"qoraqalpo|nukus",
    "Online": r"\bonline\b|masofaviy|удал[её]нн",
}
PHONE = re.compile(r"(?<!\d)(?:\+?998[\s\-]?)?\(?(\d{2})\)?[\s\-]?(\d{3})[\s\-]?(\d{2})[\s\-]?(\d{2})(?!\d)")
CODES = {"20","33","50","55","61","62","65","66","67","69","70","71","72","73","74","75","76","77",
         "78","79","88","90","91","93","94","95","97","98","99"}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MENTION = re.compile(r"(?<![\w.])@([A-Za-z][A-Za-z0-9_]{3,31})")
TME = re.compile(r"https?://t\.me/([A-Za-z0-9_]{4,})(/\d+)?(\?.*)?$")


def clean(s):
    return re.sub(r"\s+", " ", s).strip(" \t*-–—:|")


def field(text, names):
    m = re.search(r"(?im)^[^\w\n]*(?:%s)[^\w\n]*[:：]\s*(.+)$" % names, text)
    return clean(m.group(1)) if m else None


def title_of(text):
    for line in text.splitlines():
        s = re.sub(r"[^\w\s'’‘ʻ`|/.,()+&-]", "", line).strip()
        s = re.sub(r"^(vakansiya|вакансия|vakansiyalar)\W*", "", s, flags=re.I).strip(" |-:!")
        if len(s) >= 6 and not s.startswith("#"):
            return s[:110] + ("…" if len(s) > 110 else "")
    return "Vakansiya"


def phones_of(text):
    out = []
    for m in PHONE.finditer(text):
        if m.group(1) in CODES:
            p = "+998" + "".join(m.groups())
            if p not in out:
                out.append(p)
    return out


def parse(msg, pid, dt):
    box = msg.select_one(".tgme_widget_message_text")
    if not box:
        return None
    for br in box.find_all("br"):
        br.replace_with("\n")
    text = box.get_text().strip()
    tg, links, seen = [], [], set()
    for a in box.find_all("a", href=True):
        h = a["href"]
        m = TME.match(h)
        if m:
            u = m.group(1)
            if m.group(2) or u.lower() in SKIP_USERS or u.lower() in seen:
                continue
            seen.add(u.lower()); tg.append({"user": u, "url": h})
        elif h.startswith("http") and "t.me" not in h and h not in links:
            links.append(h)
    for u in MENTION.findall(text):
        if u.lower() not in SKIP_USERS and u.lower() not in seen:
            seen.add(u.lower()); tg.append({"user": u, "url": f"https://t.me/{u}"})
    phones, emails = phones_of(text), sorted(set(EMAIL.findall(text)))
    low = re.sub(r"[‘’ʻ`]", "'", text.lower())
    if any(x in low for x in EXCLUDE) or not any(k in low for k in KEYWORDS):
        return None
    if not (phones or tg or emails or links):
        return None
    addr = field(text, r"manzil|адрес|ish joyi|lokatsiya|локация")
    city = next((n for src in (addr or "", text) for n, rx in CITIES.items()
                 if re.search(rx, src, re.I)), None)
    return {
        "id": pid, "date": dt.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "url": f"https://t.me/{CHANNEL}/{pid}", "title": title_of(text),
        "employer": field(text, r"ish beruvchi|работодатель"),
        "salary": field(text, r"oylik ma[oö][sş]h?|ma[oö][sş]h?|[iı][sş]\s*haqi|oylik|зарплата|заработная плата"),
        "hours": field(text, r"ish vaqti|ish grafigi|grafik|график работы|график"),
        "address": addr, "city": city, "phones": phones, "telegram": tg,
        "emails": emails, "links": links[:4], "text": text[:4000],
    }


def fetch(before=None):
    url = f"https://t.me/s/{CHANNEL}" + (f"?before={before}" if before else "")
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def main():
    cutoff = datetime.now(timezone.utc) - timedelta(days=DAYS)
    print("Cutoff (UTC):", cutoff.isoformat(timespec="seconds"))
    items, before = {}, None
    for page in range(1, 41):                 # at most 40 pages (~20 posts each)
        msgs = fetch(before).select("div.tgme_widget_message[data-post]")
        print(f"Page {page} (before={before}): {len(msgs)} posts")
        if not msgs:
            break
        ids, oldest = [], None
        for m in msgs:
            pid = int(m["data-post"].split("/")[1]); ids.append(pid)
            t = m.select_one("time[datetime]")
            if not t:
                continue
            dt = datetime.fromisoformat(t["datetime"])
            oldest = dt if oldest is None else min(oldest, dt)
            if dt >= cutoff and (item := parse(m, pid, dt)):
                items[pid] = item
        print(f"  oldest post on page: {oldest}, vacancies kept so far: {len(items)}")
        if oldest and oldest < cutoff:
            break
        before = min(ids); time.sleep(1)
    if not items:
        sys.exit("No vacancies found - keeping the previous file.")
    data = sorted(items.values(), key=lambda v: v["date"], reverse=True)
    out = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "channel": CHANNEL, "days": DAYS, "count": len(data), "items": data}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"Saved {len(data)} vacancies")


if __name__ == "__main__":
    main()
