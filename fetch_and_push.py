import os
import json
import time
import hashlib
import feedparser
import requests
import re

FEEDS = {
    # 彭博社官方源（8 个，扩大覆盖窗口）
    "Bloomberg All News": "https://feeds.bloomberg.com/news.rss",
    "Bloomberg Markets": "https://feeds.bloomberg.com/markets/news.rss",
    "Bloomberg Economics": "https://feeds.bloomberg.com/economics/news.rss",
    "Bloomberg Technology": "https://feeds.bloomberg.com/technology/news.rss",
    "Bloomberg Politics": "https://feeds.bloomberg.com/politics/news.rss",
    "Bloomberg Industries": "https://feeds.bloomberg.com/industries/news.rss",
    "Bloomberg Wealth": "https://feeds.bloomberg.com/wealth/news.rss",
    "Bloomberg Business": "https://feeds.bloomberg.com/business/news.rss",

    # 第三方聚合源（每 10 分钟更新，中文标题）
    "Bloomberg Aggregated (CN)": "https://raw.githubusercontent.com/980wl/bloomberg-rss/main/bloomberg.xml",

    # 路透社（Google News 代理，现状无法改变）
    "Reuters (via Google News)": (
        "https://news.google.com/rss/search?"
        "q=when:12h+site:reuters.com&ceid=US:en&hl=en-US&gl=US"
    ),
}

SEEN_FILE = "seen.json"
MAX_SEEN = 500
BATCH_SIZE = 15


def load_seen():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()


def save_seen(seen):
    recent = list(seen)[-MAX_SEEN:]
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(recent, f, ensure_ascii=False)


def normalize_title(title):
    title = title.lower().strip()
    title = re.sub(r"[^\w\u4e00-\u9fff]+", "", title)
    return title


def entry_id(source, entry):
    raw = normalize_title(entry.get("title", ""))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def fetch_new_items(seen):
    new_items = []
    for source, url in FEEDS.items():
        try:
            parsed = feedparser.parse(url)
            for entry in parsed.entries[:20]:
                eid = entry_id(source, entry)
                if eid in seen:
                    continue
                seen.add(eid)
                new_items.append({
                    "source": source,
                    "title": entry.get("title", "(无标题)").strip(),
                    "link": entry.get("link", ""),
                    "published": entry.get("published", ""),
                })
        except Exception as e:
            print(f"[WARN] 抓取失败 {source}: {e}")
    return new_items


def push_feishu(items):
    webhook = os.environ.get("FEISHU_WEBHOOK_URL")
    if not webhook or not items:
        return

    for i in range(0, len(items), BATCH_SIZE):
        batch = items[i:i + BATCH_SIZE]
        lines = []
        for it in batch:
            pub = it.get("published", "")
            if pub:
                # 把 GMT 时间转成北京时间显示
                try:
                    from email.utils import parsedate_to_datetime
                    from datetime import timedelta, timezone
                    dt = parsedate_to_datetime(pub)
                    dt_bj = dt.astimezone(timezone(timedelta(hours=8)))
                    pub_short = dt_bj.strftime("%m-%d %H:%M")
                except Exception:
                    pub_short = pub
                lines.append(f"【{it['source']}】{it['title']}  [{pub_short}]")
            else:
                lines.append(f"【{it['source']}】{it['title']}")

        payload = {
            "msg_type": "text",
            "content": {"text": "快讯\n\n" + "\n\n".join(lines)},
        }

        try:
            r = requests.post(webhook, json=payload, timeout=15)
            print(f"[INFO] 飞书推送第 {i // BATCH_SIZE + 1} 批: {r.status_code} {r.text[:200]}")
        except Exception as e:
            print(f"[ERROR] 飞书推送失败: {e}")

        if i + BATCH_SIZE < len(items):
            time.sleep(1)


def main():
    seen = load_seen()
    items = fetch_new_items(seen)
    print(f"[INFO] 新增 {len(items)} 条")
    if items:
        push_feishu(items)
    else:
        print("[INFO] 无新内容，跳过推送")
    save_seen(seen)


if __name__ == "__main__":
    main()
