"""Upload the episode MP3 to S3 and rewrite the private RSS feed.

Everything lives under s3://<bucket>/<token>/ where <token> is a long random secret, so the
feed URL is unguessable. The feed is marked <itunes:block>yes</itunes:block> so directories
never list it.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime
from email.utils import format_datetime
from xml.sax.saxutils import escape

import boto3

from podcast.config import Config


def feed_xml(title: str, base_url: str, episodes: list[sqlite3.Row]) -> str:
    items = []
    for e in episodes:
        url = f"{base_url}/episodes/{e['run_date']}.mp3"
        pub = format_datetime(datetime.fromisoformat(e["published_at"]))
        items.append(
            "<item>"
            f"<title>{escape(e['title'] or e['run_date'])}</title>"
            f"<description>{escape(e['notes'] or '')}</description>"
            f'<enclosure url="{escape(url)}" length="{e["bytes"]}" type="audio/mpeg"/>'
            f'<guid isPermaLink="false">{e["run_date"]}</guid>'
            f"<pubDate>{pub}</pubDate>"
            "</item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">'
        "<channel>"
        f"<title>{escape(title)}</title><link>{escape(base_url)}</link>"
        "<language>ja</language><description>Private daily briefing</description>"
        "<itunes:block>yes</itunes:block><itunes:explicit>false</itunes:explicit>"
        + "".join(items)
        + "</channel></rss>\n"
    )


def episode_title(label: str, day: date, episode: str, default: str) -> str:
    """2026年12月7日のエコノミスト, plus （2） for an extra episode (2026-12-07-2)."""
    return f"{day:%Y年%-m月%-d日}の{label}" + (
        f"（{episode.rsplit('-', 1)[1]}）" if episode != default else ""
    )


def show_notes(sources: list[dict]) -> str:
    """One line per source article: "title — url"; just the title for mail: pseudo-urls."""
    return "\n".join(
        f"{s['title']} — {s['url']}" if s["url"].startswith("http") else s["title"]
        for s in sources
    )


def publish(
    cfg: Config,
    conn: sqlite3.Connection,
    run_date: str,
    mp3: bytes,
    title: str,
    notes: str,
    token: str,
) -> str:
    bucket = cfg.publish.bucket
    if not bucket:
        raise RuntimeError("no S3 bucket: set PODCAST_BUCKET or publish.bucket in config")
    s3 = boto3.client("s3", region_name=cfg.aws.region)
    s3.put_object(
        Bucket=bucket, Key=f"{token}/episodes/{run_date}.mp3", Body=mp3, ContentType="audio/mpeg"
    )
    conn.execute(
        """INSERT INTO episodes (run_date, title, notes, bytes, published_at)
           VALUES (?,?,?,?,?)
           ON CONFLICT(run_date) DO UPDATE SET title=excluded.title, notes=excluded.notes,
             bytes=excluded.bytes, published_at=excluded.published_at""",
        (run_date, title, notes, len(mp3), datetime.now(UTC).isoformat()),
    )
    conn.commit()

    keep = conn.execute(
        "SELECT * FROM episodes ORDER BY run_date DESC LIMIT ?", (cfg.publish.keep_episodes,)
    ).fetchall()
    for old in conn.execute(
        "SELECT run_date FROM episodes ORDER BY run_date DESC LIMIT -1 OFFSET ?",
        (cfg.publish.keep_episodes,),
    ).fetchall():
        s3.delete_object(Bucket=bucket, Key=f"{token}/episodes/{old['run_date']}.mp3")
    base = f"{cfg.publish.base_url.rstrip('/')}/{token}"
    s3.put_object(
        Bucket=bucket,
        Key=f"{token}/feed.xml",
        Body=feed_xml(cfg.publish.title, base, keep).encode(),
        ContentType="application/rss+xml",
        CacheControl="max-age=300",
    )
    return f"{base}/feed.xml"
