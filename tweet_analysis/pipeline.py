import argparse
import html
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path

from textblob import TextBlob

TOPICS = {
    "education": frozenset({"classroom", "school", "teacher", "students"}),
    "parks": frozenset({"garden", "park", "playground", "trail"}),
    "transport": frozenset({"bus", "commute", "train", "transit"}),
}
ANALYSIS_VERSION = "textblob-pattern+topic-keywords-v1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS tweets (
    tweet_id TEXT PRIMARY KEY,
    clean_text TEXT NOT NULL,
    sentiment TEXT NOT NULL,
    polarity REAL NOT NULL,
    topic TEXT NOT NULL,
    topic_evidence TEXT NOT NULL,
    analysis_version TEXT NOT NULL
)
"""
UPSERT = """
INSERT INTO tweets VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(tweet_id) DO UPDATE SET
    clean_text = excluded.clean_text, sentiment = excluded.sentiment,
    polarity = excluded.polarity, topic = excluded.topic,
    topic_evidence = excluded.topic_evidence, analysis_version = excluded.analysis_version
"""


def analyze(record):
    """Validate one v1-style tweet and return a traceable analysis row, or skip non-English text."""
    if not isinstance(record, dict):
        raise TypeError("Expected a JSON object")
    identifier = record.get("id_str", record.get("id"))
    if (
        isinstance(identifier, bool)
        or not isinstance(identifier, (str, int))
        or not str(identifier).strip()
    ):
        raise ValueError("A non-empty id_str or numeric id is required")
    source = record.get("full_text", record.get("text"))
    language = record.get("lang")
    if (
        not isinstance(source, str)
        or not source.strip()
        or not isinstance(language, str)
        or not language.strip()
    ):
        raise ValueError("A non-empty text and lang are required")
    if language.casefold() != "en":
        return None
    clean = re.sub(r"^RT\s+@[\w]+:\s*", "", html.unescape(source), flags=re.IGNORECASE)
    clean = re.sub(r"https?://\S+|(?<!\w)@[\w]+", " ", clean)
    clean = " ".join(clean.split())
    if not clean:
        return None
    polarity = TextBlob(clean).sentiment.polarity
    sentiment = (
        "positive" if polarity > 0 else "negative" if polarity < 0 else "neutral"
    )
    words = set(re.findall(r"[a-z]+", clean.casefold()))
    matches = {topic: sorted(words & keywords) for topic, keywords in TOPICS.items()}
    topic, evidence = min(matches.items(), key=lambda item: (-len(item[1]), item[0]))
    return (
        str(identifier).strip(),
        clean,
        sentiment,
        polarity,
        topic if evidence else "other",
        ", ".join(evidence),
        ANALYSIS_VERSION,
    )


@contextmanager
def batch_transaction(connection: sqlite3.Connection):
    connection.execute("SAVEPOINT tweet_batch")
    try:
        yield
    except BaseException:
        connection.execute("ROLLBACK TO SAVEPOINT tweet_batch")
        raise
    finally:
        connection.execute("RELEASE SAVEPOINT tweet_batch")


def load(connection: sqlite3.Connection, source: Path) -> int:
    """Load a UTF-8 JSONL batch atomically. Return the number of distinct analyzed IDs."""
    count = set()
    with source.open(encoding="utf-8-sig") as stream, batch_transaction(connection):
        connection.execute(SCHEMA)
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = analyze(json.loads(line))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid input at line {number}: {exc}") from exc
            if row is not None:
                connection.execute(UPSERT, row)
                count.add(row[0])
    return len(count)


def render(connection: sqlite3.Connection) -> str:
    """Return a self-contained HTML report derived from persisted analytical fields."""
    rows = connection.execute(
        "SELECT tweet_id, sentiment, polarity, topic, topic_evidence, clean_text, analysis_version "
        "FROM tweets ORDER BY tweet_id"
    ).fetchall()
    sentiments = Counter(row[1] for row in rows)
    topics = Counter(row[3] for row in rows)

    def counts(counter):
        return "".join(
            f"<li><span>{html.escape(label)}</span>"
            f"<i aria-hidden='true'><b style='width:{100 * count / len(rows):.3f}%'></b></i>"
            f"<strong>{count}</strong></li>"
            for label, count in sorted(counter.items())
        )

    def details(row):
        identifier, sentiment, polarity, topic, evidence, clean, version = row
        values = (
            identifier,
            sentiment,
            f"{polarity:+.3f}",
            topic,
            evidence or "-",
            clean,
            version,
        )
        return (
            "<tr>"
            + "".join(f"<td>{html.escape(str(item))}</td>" for item in values)
            + "</tr>"
        )

    return (
        "<!doctype html><html lang='en'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Tweet analysis report</title>"
        """<style>
        body{font:16px/1.5 system-ui;margin:3rem auto;max-width:74rem;padding:0 5vw;color:#162f36;background:#f9f9f5}
        h1{font:normal clamp(2.2rem,5vw,4.5rem)/1 Georgia;letter-spacing:-.04em;margin:0}
        h2{font-size:1.15rem;margin:1.4rem 0 1rem}
        p{color:#536668;margin:.8rem 0 2rem}
        main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,19rem),1fr));gap:0 4rem}
        main,section{border-block:1px solid #9aabaa}
        ul{padding:0;margin:0 0 2rem}
        li{display:grid;grid-template-columns:6rem 1fr 2rem;align-items:center;margin:.7rem 0;text-transform:capitalize}
        i,b{display:block;height:.75rem;background:#e4eae7}
        b{background:#167569}
        article+article b{background:#496593}
        strong{text-align:right;font-variant-numeric:tabular-nums}
        table{font-size:.9rem;border-collapse:collapse;text-align:left;width:100%;min-width:58rem}
        td,th{padding:.9rem;border-bottom:1px solid #d4ddda}
        td:first-child,td:last-child{font:13px monospace}
        td:first-child{white-space:nowrap}
        td:last-child{max-width:12rem}
        td{overflow-wrap:anywhere}
        th{background:#e4eae7}
        section{overflow:auto}tbody tr:hover{background:#eef2ef}
        </style>"""
        f"<h1>Tweet analysis report</h1><p>{len(rows)} analyzed English-language records</p>"
        f"<main><article><h2>Sentiment</h2><ul>{counts(sentiments)}</ul></article><article><h2>Topics</h2><ul>{counts(topics)}</ul></article></main>"
        "<h2>Record evidence</h2><section tabindex='0' aria-label='Record evidence'><table><thead><tr><th>ID</th><th>Sentiment</th>"
        "<th>Polarity</th><th>Topic</th><th>Matched words</th><th>Clean text</th><th>Version</th>"
        "</tr></thead><tbody>"
        + "".join(map(details, rows))
        + "</tbody></table></section></html>"
    )


def main():
    parser = argparse.ArgumentParser(
        description="Load tweet JSONL and produce an offline analytics report."
    )
    parser.add_argument("source", type=Path)
    parser.add_argument("--database", type=Path, default=Path("build/tweets.sqlite"))
    parser.add_argument("--report", type=Path, default=Path("build/tweet-report.html"))
    args = parser.parse_args()
    if len({path.resolve() for path in (args.source, args.database, args.report)}) != 3:
        parser.error("Source, database, and report paths must differ")
    for path in (args.database, args.report):
        path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with closing(sqlite3.connect(args.database)) as connection:
            processed = load(connection, args.source)
            report = render(connection)
        args.report.write_text(report, encoding="utf-8")
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Unable to generate report: {exc}\n")
    print(f"Processed {processed} distinct English-language IDs. Report: {args.report}")


if __name__ == "__main__":
    main()
