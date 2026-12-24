"""Only reviewed public terms enter SearXNG. Page content cannot issue queries."""

import ipaddress
import re
import socket
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

import httpx

from .decision import DANGER
from .knowledge import PRIVATE
from .materials import public_role
from .services import Text

ENDPOINT = "http://127.0.0.1:8787/search"
TOPICS = (
    (
        "面试与练习方向",
        "interview experience",
        "interview process preparation",
        ("coding", "system design", "behavioral", "interview", "面试", "算法"),
    ),
    (
        "业务、团队与技术栈",
        "engineering team technology stack",
        "engineering blog architecture product",
        (
            "python",
            "java",
            "react",
            "go",
            "kubernetes",
            "rust",
            "aws",
            "product",
            "engineering",
            "team",
            "团队",
        ),
    ),
    (
        "薪资、职级与福利",
        "salary levels compensation",
        "benefits equity pay range",
        (
            "salary",
            "benefits",
            "compensation",
            "equity",
            "level",
            "base pay",
            "薪资",
            "福利",
        ),
    ),
)
BOARDS = ("job-boards.greenhouse.io", "boards.greenhouse.io", "jobs.ashbyhq.com")


def public_term(value):
    value = " ".join(value.split())
    if (
        not re.fullmatch(r"[A-Za-z一-鿿][A-Za-z一-鿿 +#&'-]{1,70}", value)
        or DANGER.search(value)
        or re.search(
            r"\b(token|secret|private|password|bearer|key|resume|phone|email|http|www)\b|隐私|简历|令牌|邮箱",
            value,
            re.IGNORECASE,
        )
        or re.search(r"[A-Za-z]{25}", value)
    ):
        raise ValueError("请仅填写公开名称或通用关键词，不含网址、数字、编号或联系方式")
    return value


def search(query, period=None):
    params = {"q": query, "format": "json", "categories": "general"}
    if period:
        params["time_range"] = period
    with httpx.Client(trust_env=False, timeout=12) as client:
        data = client.get(ENDPOINT, params=params).raise_for_status().json()
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("results"), list)
        or (not data["results"] and data.get("unresponsive_engines"))
    ):
        raise ValueError("搜索引擎不可用")
    return [r for r in data["results"][:25] if isinstance(r, dict)]


def public_url(url):
    if not isinstance(url, str) or not re.fullmatch(r"https://[a-zA-Z0-9.-]+/(?:[a-zA-Z0-9_/~.-]|%20){0,240}", url):
        return False
    host = urlsplit(url).hostname
    return bool(
        host
        and re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,24}", host)
        and not host.endswith((".internal", ".local", ".localhost", ".home", ".lan", ".onion"))
        and ".." not in url
        and not re.search(
            r"token|secret|sign[-_]?in|logout|/auth/|/private/|[a-z0-9]{32,}",
            url,
            re.IGNORECASE,
        )
    )


def fetch(url, kinds=("text/html",), limit=750000, hops=0):
    """Pin a public IPv4 address while verifying TLS for the original name.

    Returns b"" for anything unexpected. A redirect is followed only when hops allows
    it, and the new address passes the same checks.
    """
    if not public_url(url):
        return b""
    host = urlsplit(url).hostname
    addresses = [
        ipaddress.ip_address(r[4][0]) for r in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
    ]
    if not addresses or any(not ip.is_global or ip.is_multicast for ip in addresses):
        return b""
    target = None
    with (
        httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client,
        client.stream(
            "GET",
            httpx.URL(url).copy_with(host=str(addresses[0])),
            extensions={"sni_hostname": host},
            headers={
                "Host": host,
                "Accept-Encoding": "identity",
                "User-Agent": "job-page-reader/1.0",
            },
        ) as r,
    ):
        if hops and r.status_code in (301, 302, 303, 307, 308):
            target = urljoin(url, r.headers.get("location", "")).split("?")[0].split("#")[0]
        elif (
            r.status_code != 200
            or not any(k in r.headers.get("content-type", "").lower() for k in kinds)
            or r.headers.get("content-encoding", "identity") != "identity"
        ):
            return b""
        buf = bytearray()
        for block in r.iter_raw() if not target else ():
            buf.extend(block)
            if len(buf) > limit:
                return b""
    return fetch(target, kinds, limit, hops - 1) if target else bytes(buf)


def read_page(url):
    parser = Text()
    parser.feed(fetch(url).decode("utf8", errors="replace"))
    return " ".join("".join(parser.tokens).split())


def contains(text, term):
    return bool(re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text, re.IGNORECASE))


def clean(value):
    if not isinstance(value, str) or DANGER.search(value):
        return ""
    return " ".join(PRIVATE.sub("…", value).split())


def posting(url):
    if not isinstance(url, str):
        return
    path = url.split("?")[0].split("#")[0]
    if not public_url(path):
        return
    u = urlsplit(path)
    if u.hostname not in BOARDS:
        return
    ashby = u.hostname == BOARDS[-1]
    pattern = (
        r"/(\w(?:[\w.-]|%20)*)/([a-zA-Z0-9-]+)(?:/application)?/?"  # "protex%20ai"
        if ashby
        else r"/([\w-]+)/jobs/(\d+)/?"
    )
    match = re.fullmatch(pattern, u.path)
    if match:
        company, ref = match.groups()
        return (
            f"https://{BOARDS[-1]}/{company}/{ref}" if ashby else f"https://{BOARDS[0]}/{company}/jobs/{ref}",
            company.replace("%20", " "),
            ref,
        )


def discover(config, now, query):
    region = public_term(config["region"])
    seen = {}
    for role in config["keywords"]:
        role = public_term(role)
        for site in (BOARDS[0], BOARDS[-1]):
            for hit in query(f'site:{site} "{role}" "{region}"', config["period"]):
                post = posting(hit.get("url"))
                title, desc = clean(hit.get("title")), clean(hit.get("content"))
                if not post or not title or not all(contains(title + " " + desc, t) for t in role.split()):
                    continue
                url, company, ref = post
                published = hit.get("publishedDate")
                if published:
                    try:
                        date = datetime.fromisoformat(published).astimezone(UTC)
                    except (TypeError, ValueError):
                        published = None
                    else:
                        age = (now.astimezone(UTC) - date).total_seconds()
                        if age < 0 or age > 86400 * (7 if config["period"] == "week" else 1):
                            continue
                seen[url] = {
                    "company": company,
                    "role": role,
                    "req_id": ref,
                    "title": title[:180],
                    "url": url,
                    "snippet": desc[:1200],
                    "description": "",
                    "published": published,
                    "found": now.isoformat(),
                }
    return list(seen.values())


def research(company, role, query, read, now):
    """First collect leads, then seek independent evidence with fixed follow-ups."""
    base = f'"{public_term(company)}" "{public_term(role)}"'
    report = {"date": now.isoformat(), "topics": [], "errors": 0}
    n = 0
    for title, first, follow, terms in TOPICS:
        docs = []
        domains = set()
        for suffix in (first, follow):
            # Only re-query for a term from the fixed, public topic vocabulary.
            if docs:
                term = next((t for t in terms if contains(docs[0]["excerpt"], t)), None)
                if term:
                    suffix += f' "{term}"'
            try:
                hits = query(f"{base} {suffix}")
            except (httpx.HTTPError, ValueError, OSError):
                report["errors"] += 1
                continue
            for hit in hits:
                url = hit.get("url")
                if not public_url(url):
                    continue
                host = urlsplit(url).hostname.removeprefix("www.")
                headline, snippet = clean(hit.get("title")), clean(hit.get("content"))
                text = headline + " " + snippet
                if (
                    host in domains
                    or not headline
                    or not contains(text, company)
                    or not any(contains(text, t) for t in terms)
                ):
                    continue
                try:
                    page = read(url)
                except (httpx.HTTPError, OSError, ValueError):
                    page = ""
                # Quote a relevant passage only. A login wall is not evidence.
                passage = ""
                if len(page) > 160 and contains(page, company):
                    for sentence in re.split(r"(?<=[.!?。])\s+", page):
                        if any(contains(sentence, t) for t in terms) and 35 <= len(sentence) <= 500:
                            passage = clean(sentence)
                            if passage:
                                break
                quote = passage or snippet[:450]
                if not quote:
                    continue
                n += 1
                domains.add(host)
                docs.append(
                    {
                        "id": f"R{n}",
                        "title": headline[:180],
                        "url": url,
                        "host": host,
                        "published": clean(hit.get("publishedDate"))[:10],
                        "excerpt": quote,
                        "kind": "全文摘录" if passage else "搜索摘要",
                        "role_match": contains(text, role) or contains(quote, role),
                        "personal": bool(
                            re.search(
                                r"\b(my interview|i interviewed|i was asked)\b|我的面试|本人面经",
                                quote,
                                re.IGNORECASE,
                            )
                        ),
                    }
                )
                break
        common = [t for t in terms if len(docs) > 1 and all(contains(d["excerpt"], t) for d in docs)]
        # Numerical claims require a separate check from general theme overlap.
        prices = [set(re.findall(r"\$[\d,]+(?:\.\d+)?[kK]?", d["excerpt"])) for d in docs]
        amounts = sorted(set.intersection(*prices)) if len(prices) == 2 else []
        report["topics"].append(
            {
                "title": title,
                "docs": docs,
                "common": common,
                "amounts": amounts,
                "different": len(prices) == 2 and all(prices) and prices[0] != prices[1],
            }
        )
    return report


def interview(q):
    if not public_role(q["role"]):
        return []
    terms = [
        public_term(q["company"]),
        q["role"],
        public_term(q["round"].replace("_", " ")),
    ]
    hits = search(" ".join(f'"{s}"' for s in terms) + " interview experience")
    docs = []
    for item in hits:
        title, excerpt = clean(item.get("title")), clean(item.get("content"))[:500]
        if (
            public_url(item.get("url"))
            and excerpt
            and title
            and all(contains(title + " " + excerpt, term) for term in terms)
        ):
            docs.append(
                dict(
                    q,
                    id=f"S{len(docs) + 1}",
                    kind="snippet",
                    title=title,
                    excerpt=excerpt,
                    url=item["url"],
                    published=None,
                    accessed=datetime.now(UTC).date().isoformat(),
                )
            )
    return docs
