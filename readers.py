"""Two more readers for the engine: career pages with JobPosting notes (schema.org, made for programs that list jobs), and public Zoho Recruit career sites.
Both ask robots.txt first, read every opening page once, and keep only facts and the link."""
import datetime as dt
import html
import json
import re
import urllib.parse as up

import engine
import finder

PER_NIGHT = 40


def place(j):
    out = []
    for l in (j.get("jobLocation") if isinstance(j.get("jobLocation"), list) else [j.get("jobLocation")]):
        a = (l or {}).get("address") if isinstance(l, dict) else l
        if isinstance(a, dict):
            c = a.get("addressCountry"); c = c.get("name") if isinstance(c, dict) else c
            ours = str(c or "").strip().upper() in ("IN", "IND", "INDIA")
            if c and not ours: continue                                # a city of the same name in another country
            out += [str(a.get("addressLocality") or ""), str(a.get("addressRegion") or ""), "India" if ours else ""]
        elif a: out.append(str(a))
    if j.get("jobLocationType") == "TELECOMMUTE": out.append("remote")
    return " ".join(out)


def note(j, url, today):
    """One JobPosting as a row of the engine. None when it has ended or is not in India."""
    end = str(j.get("validThrough") or "")[:10]
    if re.match(r"20\d\d-\d\d-\d\d$", end) and end < today.isoformat(): return None
    u = j.get("url") if isinstance(j.get("url"), str) and finder.host(j["url"]) == finder.host(url) else url
    text = " ".join(str(j.get(k) or "") for k in ("description", "qualifications", "responsibilities", "skills", "experienceRequirements"))
    return engine.row((str(j.get("title") or ""), place(j), str(j.get("datePosted") or ""), u, text, None), today) if j.get("title") else None


def jobposting(start, old, today, per_night=PER_NIGHT):
    """The list page, then every opening that it links to. An opening that is not linked any more is gone."""
    s = finder.Site(per_night + 6)
    if not s.may(start): return None
    p = s.page(start)
    if p is None or p.status_code != 200: return None
    rows = [r for j in finder.postings(p.text) if (r := note(j, p.url, today))]
    h = finder.host(p.url); base = up.urlparse(p.url).path.rstrip("/")
    L = [u.split("#")[0] for u, _ in finder.links(p) if finder.host(u) == h and re.search(r"job|career|opening|vacanc|position", u, re.I) and up.urlparse(u).path.rstrip("/") not in (base, "") and len(up.urlparse(u).path) > len(base)]
    empty = 0
    for u in dict.fromkeys(L):
        if u in old: rows.append(old[u]); continue
        if s.n >= s.max or empty > 5: break
        if not s.may(u): continue
        x = s.page(u); N = finder.postings(x.text) if x is not None and x.status_code == 200 else []
        empty = 0 if N else empty + 1
        rows += [dict(r, u=u) for j in N[:1] if (r := note(j, u, today))]
    return list({r["u"] + r["t"]: r for r in rows}.values())


def zoho(h, old, today):
    """A public career site of Zoho Recruit: the page carries its own list of openings."""
    s = finder.Site(6); start = f"https://{h}/jobs/Careers"
    if not s.may(start): return None
    p = s.page(start)
    if p is None or p.status_code != 200: return None
    m = re.search(r"<input[^>]*id=[\"']jobs[\"'][^>]*value=[\"']([^\"']*)[\"']|value=[\"']([^\"']*)[\"'][^>]*id=[\"']jobs[\"']", p.text)
    if not m:
        print("    zoho: another form of page", h, len(p.text), re.findall(r'id="([\w-]+)"', p.text)[:20]); return None
    out = []
    for j in json.loads(html.unescape(m[1] or m[2])):
        if j.get("Publish") is False: continue
        title = j.get("Posting_Title") or j.get("Job_Opening_Name") or ""
        where = " ".join(str(j.get(k) or "") for k in ("City", "State", "Country")) + (" remote" if j.get("Remote_Job") else "")
        slug = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-")
        text = " ".join(str(j.get(k) or "") for k in ("Job_Description", "Work_Experience", "Required_Skills"))
        r = engine.row((title, where, str(j.get("Date_Opened") or ""), f"https://{h}/jobs/Careers/{j.get('id')}/{slug}?source=CareerSite", text, None), today)
        if r: out.append(r)
    return out
