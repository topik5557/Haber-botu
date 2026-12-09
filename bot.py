"""
Kripto & hisse haber botu -> Telegram
Her calistiginda RSS/Atom kaynaklarini tarar, izleme listesindeki
varliklar + onemli anahtar kelimeler gecen YENI haberleri Telegram'a gonderir.
Sadece halka acik kaynaklari kullanir.
"""
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

# ---------------- AYARLAR (istedigin gibi degistir) ----------------

# Takip ettigin varliklar: gorunen ad -> haberde aranacak kelimeler
WATCHLIST = {
    "NEAR": ["near protocol", "$near", "near intents", "illia polosukhin"],
    "BTC": ["bitcoin", "$btc"],
    "ETH": ["ethereum", "$eth"],
    "SOL": ["solana", "$sol"],
    "ENA": ["ethena", "$ena"],
    "NET": ["cloudflare"],
}

# Fiyati oynatabilecek kelimeler (en az biri gecmeli)
CATALYSTS = [
    "partnership", "partners with", "invest", "acquire", "acquisition",
    "listing", "lists", "will list", "delist", "etf", "approval", "approves",
    "hack", "hacked", "breach", "exploit", "outage", "vulnerab",
    "sec ", "lawsuit", "charges", "settlement", "ban",
    "tether", "blackrock", "fidelity", "binance", "coinbase",
    "quantum", "fed ", "rate cut", "rate hike", "fomc",
    "8-k", "guidance", "earnings", "unlock",
]

# Kac saatten eski haberler yok sayilsin
MAX_AGE_HOURS = 3

# ---------------- KAYNAKLAR ----------------

def google_news(query):
    q = urllib.parse.quote(query + " when:1d")
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"

FEEDS = [
    # Genel kripto haber siteleri
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("The Block", "https://www.theblock.co/rss.xml"),
    ("Decrypt", "https://decrypt.co/feed"),
    # Google News aramalari (resmi basin bultenlerini de yakalar)
    ("GNews NEAR", google_news('"NEAR Protocol"')),
    ("GNews Cloudflare", google_news("Cloudflare")),
    ("GNews Ethena", google_news("Ethena ENA")),
    ("GNews listing", google_news("Binance OR Coinbase will list")),
    # SEC: Cloudflare 8-K resmi aciklamalari (CIK 0001477333)
    ("SEC Cloudflare 8-K",
     "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany"
     "&CIK=0001477333&type=8-K&dateb=&owner=include&count=10&output=atom"),
]

# ---------------- KOD (degistirmene gerek yok) ----------------

SEEN_FILE = "seen.json"
UA = "haber-botu/1.0 (kisisel kullanim; iletisim: telegram)"

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()

def parse_date(text):
    if not text:
        return None
    try:
        return parsedate_to_datetime(text)
    except Exception:
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except Exception:
        return None

def parse_feed(xml_bytes):
    """RSS ve Atom icin (baslik, link, tarih) listesi dondurur."""
    items = []
    root = ET.fromstring(xml_bytes)
    # RSS
    for it in root.iter("item"):
        items.append((
            (it.findtext("title") or "").strip(),
            (it.findtext("link") or "").strip(),
            parse_date(it.findtext("pubDate")),
        ))
    # Atom
    ns = "{http://www.w3.org/2005/Atom}"
    for e in root.iter(ns + "entry"):
        link_el = e.find(ns + "link")
        items.append((
            (e.findtext(ns + "title") or "").strip(),
            link_el.get("href", "") if link_el is not None else "",
            parse_date(e.findtext(ns + "updated") or e.findtext(ns + "published")),
        ))
    return items

def match(title, source):
    t = title.lower()
    assets = [name for name, words in WATCHLIST.items()
              if any(w in t for w in words)]
    if source.startswith("SEC"):
        return assets or ["NET"], ["SEC 8-K"]
    cats = [c.strip() for c in CATALYSTS if c in t]
    if assets and cats:
        return assets, cats
    return None, None

def send_telegram(text):
    token = os.environ["TELEGRAM_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode()
    urllib.request.urlopen(
        f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=20)

def main():
    try:
        with open(SEEN_FILE) as f:
            seen = set(json.load(f))
    except Exception:
        seen = set()
    first_run = not seen

    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    alerts = []
    for source, url in FEEDS:
        try:
            items = parse_feed(fetch(url))
        except Exception as e:
            print(f"[hata] {source}: {e}")
            continue
        for title, link, date in items:
            key = re.sub(r"\W+", "", title.lower())[:120]
            if not title or key in seen:
                continue
            seen.add(key)
            if date and date.tzinfo and date < cutoff:
                continue
            assets, cats = match(title, source)
            if assets:
                alerts.append(
                    f"🚨 {', '.join(assets)} | {', '.join(cats)}\n"
                    f"{title}\n"
                    f"Kaynak: {source}\n{link}"
                )

    # Ilk calismada eski haberlerle seni bogmamak icin sadece kaydeder
    if first_run:
        send_telegram("✅ Haber botu calisiyor. Yeni haberler buraya gelecek.")
    else:
        for msg in alerts[:15]:
            try:
                send_telegram(msg)
            except Exception as e:
                print(f"[telegram hata] {e}")
    print(f"{len(alerts)} uyari, {len(seen)} kayitli haber")

    with open(SEEN_FILE, "w") as f:
        json.dump(sorted(seen)[-5000:], f)

if __name__ == "__main__":
    main()
