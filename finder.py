#!/usr/bin/env python3
"""The finder: looks every night at some new company websites and notes where their openings stand.

    python3 finder.py [60]        visits that many sites, writes data/sites.json and found.json
Rules: robots.txt is asked first, at most 7 pages of a company, 2 seconds between two pages, our own name in every request.
Terms that forbid programs, or a closed door (401, 403, 429), are a final no: never asked again. No personal data, no job text is kept."""
import collections
import concurrent.futures as cf
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.parse as up
import urllib.robotparser as rp
from pathlib import Path

import engine

HERE = Path(__file__).resolve().parent
SITES, FOUND = HERE / "data/sites.json", HERE / "found.json"
MAX, PAUSE, AGAIN = 7, 2, 90                                       # pages of a company, seconds, days until a site without a careers page is looked at again
FINAL = ("robots.txt says no", "the door is closed", "the terms say no")
LINK = re.compile(r"career|\bjobs?\b|join.?us|work.?with.?us|opening|vacanc|we.?re.?hiring", re.I)
TERMS = re.compile(r"(?!.*(cookie|privacy|faq|return|refund|shipping))(.*(\bterms\b|_terms|\bterms?[-_ ]?(cond|of|and|use)|disclaimer|legal))", re.I)
NO = re.compile(r"(?=.*(robot|spider|scrap|crawl|data.?min|harvest|automat(ed|ic) (means|quer|tool|process|access|system|device|program)))(?=.*(not |prohibit|without|forbid|restrict|refrain))", re.I)
OPEN = {"greenhouse": r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([a-z0-9_-]+)", "lever": r"jobs\.lever\.co/([\w-]+)", "ashby": r"jobs\.ashbyhq\.com/([\w.%-]+)", "zoho": r"([\w-]+\.zohorecruit\.(?:in|com))"}
LATER = {"workday": r"[\w-]+\.wd\d+\.myworkdayjobs\.com/[\w/-]*", "oracle": r"[\w.-]+oraclecloud\.com/hcmUI/CandidateExperience/\w+/sites/[\w-]+", "successfactors": r"career\d*\.(?:successfactors|sapsf)\.\w+|rmkcdn|jobs2web", "darwinbox": r"[\w.-]+\.darwinbox\.\w+", "ripplehire": r"[\w-]+\.ripplehire\.com", "peoplestrong": r"[\w-]+\.peoplestrong\.com", "keka": r"[\w-]+\.keka\.com", "turbohire": r"[\w-]*\.?turbohire\.co", "mynexthire": r"[\w-]+\.mynexthire\.com", "phenom": r"phenompeople"}
CLOSED = re.compile(r"smartrecruiters|naukri|linkedin|indeed\.|facebook|instagram|youtube|twitter|x\.com", re.I)
host = lambda u: up.urlparse(u).netloc.lower().removeprefix("www.")
words = lambda t: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", t or "", flags=re.S | re.I)))).strip()


def postings(page):
    """All JobPosting notes (schema.org) of a page."""
    out = []

    def walk(x):
        if isinstance(x, list):
            for y in x: walk(y)
        elif isinstance(x, dict):
            if "JobPosting" in (x.get("@type") if isinstance(x.get("@type"), list) else [x.get("@type")]): out.append(x)
            else:
                for y in x.values():
                    if isinstance(y, (list, dict)): walk(y)
    for m in re.finditer(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", page or "", re.I | re.S):
        try: walk(json.loads(re.sub(r"[\x00-\x1f]+", " ", m[1]).strip().rstrip(";")))
        except ValueError: pass
    return out


class Site:
    """One company website. Counts its pages and keeps to its robots.txt."""
    def __init__(self, pages=MAX):
        import requests
        self.s, self.n, self.max, self.rules = requests.Session(), 0, pages, {}
        self.s.headers.update(engine.UA)

    def page(self, u):
        if self.n >= self.max: return None
        if self.n: time.sleep(PAUSE)
        self.n += 1
        try: return self.s.get(u, timeout=(10, 25))
        except Exception: return None

    def may(self, u):
        """robots.txt of this address: asked once for every host. No answer (a server error) means no."""
        p = up.urlparse(u); k = p.netloc
        if k not in self.rules:
            x = self.page(f"{p.scheme}://{k}/robots.txt"); r = rp.RobotFileParser()
            if x is None or x.status_code >= 500 or x.status_code in (401, 403, 429): r.disallow_all, r.said = True, x.status_code if x is not None else 0
            else: r.parse(x.text.splitlines() if x.status_code == 200 and "<html" not in x.text[:500].lower() else []); r.modified()
            self.rules[k] = r
        return self.rules[k].can_fetch("SkillToJob", u)


def links(p):
    out = []
    for m in re.finditer(r"<a\b[^>]*?href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", p.text, re.I | re.S):
        u = up.urljoin(p.url, html.unescape(m[1].strip()))
        if u.startswith("http"): out.append((u, words(m[2])))
    return out


def visit(h):
    """What we found at one company: the state, its careers page, and where the openings stand."""
    s, out = Site(), dict(state="", on=dt.datetime.now(engine.IST).date().isoformat())

    def end(state): out.update(state=state, pages=s.n); return out
    base, why = None, []
    for u in (f"https://www.{h}/", f"https://{h}/"):
        if not s.may(u):
            if s.rules[up.urlparse(u).netloc].disallow_all: why.append(s.rules[up.urlparse(u).netloc].said); continue
            return end("robots.txt says no")
        x = s.page(u)
        if x is not None and x.status_code in (401, 403, 406, 429, 451): return end("the door is closed")
        if x is not None and x.status_code == 200: base = x; break
        why.append(x.status_code if x is not None else 0)
    if base is None:
        out["why"] = why
        return end("the door is closed" if set(why) & {401, 403, 429} else "no answer")
    L = links(base)
    t = sorted((u for u, w in L if (TERMS.match(w) or TERMS.match(up.urlparse(u).path)) and host(u) == host(base.url)), key=lambda u: not re.search("term", u, re.I))
    if t and s.may(t[0]):
        x = s.page(t[0])
        bad = [q for q in re.split(r"(?<=[.;])\s", words(x.text)) if NO.search(q)] if x is not None and x.status_code == 200 else []
        out["terms"] = t[0]
        if bad: return end("the terms say no")
    C = sorted({u for u, w in L if LINK.search(w) or LINK.search(up.urlparse(u).path)}, key=lambda u: (bool(CLOSED.search(u)), not re.search(r"career|job", u, re.I), len(u)))
    C = [u for u in C if not CLOSED.search(u)]
    if not C:                                                             # many have it on an address of its own
        for u in (f"https://careers.{h}/", up.urljoin(base.url, "/careers")):
            if not s.may(u): continue
            x = s.page(u)
            if x is not None and x.status_code == 200 and LINK.search(words(x.text)[:5000]) and x.url.rstrip("/") != base.url.rstrip("/"): C = [x.url]; break
    if not C: return end("no careers page")
    todo, seen, deep = [C[0]], [], ""

    def look(t):
        for k, v in OPEN.items():
            for m in re.finditer(v, t, re.I):
                if m[1].lower() not in ("embed", "www", "static", "jobs"): out.setdefault("open", {})[k] = m[1] if k != "zoho" else m[1].lower()
        for k, v in LATER.items():
            m = re.search(v, t, re.I)
            if m: out.setdefault("later", {})[k] = m[0][:120]
    look(base.text)
    while todo and len(seen) < 3 and s.n < MAX:
        u = todo.pop(0)
        if u in seen or CLOSED.search(u): continue
        look(u); seen.append(u)
        if not s.may(u):
            if len(seen) == 1: return end("robots.txt says no")
            continue
        p = s.page(u)
        if p is None or p.status_code != 200: continue
        out.setdefault("careers", p.url); look(p.text + " " + p.url)
        j = postings(p.text)
        if j:
            import readers
            out["india"] = out.get("india", 0) + sum(bool(readers.note(x, p.url, dt.date.fromisoformat(out["on"]))) for x in j)
        if j: out["ld"] = out.get("ld", 0) + len(j); out.setdefault("list", seen[-2] if len(j) == 1 and len(seen) > 1 else u)
        more = [u2 for u2, w in links(p) if u2 not in seen and re.search(r"opening|search|current|vacanc|\bjobs?\b|apply|view|detail", u2 + " " + w, re.I) and host(u2).split(".")[-2:] == host(base.url).split(".")[-2:]]
        todo = sorted(dict.fromkeys(more), key=lambda z: (not re.search(r"job|opening|vacanc", z, re.I), len(z)))[:4] + todo
    if "careers" not in out: return end("careers page does not open")
    return end("open board" if out.get("open") else "job notes in the page" if out.get("ld") else "other system" if out.get("later") else "a card with a link")


def chosen(sites, seeds, today, n):
    """First the sectors with many beginner jobs (the order of seeds.json), then the rest. A final no is never asked again."""
    def due(h):
        x = sites.get(h)
        return not x or (x["state"] not in FINAL and x["state"] in ("no answer", "no careers page", "careers page does not open") and (today - dt.date.fromisoformat(x["on"])).days >= (7 if x.get("tries", 1) < 2 else AGAIN))
    return [h for h in seeds if due(h)][:n]                               # no answer: once more after a week, then every 90 days


def test_found(h, x, today):
    """An address may enter the nightly engine only when it answers now and has an opening in India."""
    import readers
    for k, v in (x.get("open") or {}).items():
        got = readers.zoho(v, {}, today) if k == "zoho" else engine.board(k, v)
        rows = [r for r in (j if isinstance(j, dict) else engine.row(j, today) for j in got or []) if r]
        print("    try", h, k, v, None if got is None else len(got), "India", len(rows), flush=True)
        if rows: return k, v, len(rows)
    m = re.match(r"([\w.-]+)/hcmUI/CandidateExperience/\w+/sites/([\w-]+)", (x.get("later") or {}).get("oracle", ""))
    if m:                                                                 # a career site made with Oracle: the engine has a reader for it
        a = f"https://{m[1]}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
        may = Site().may(a) and Site().may(f"https://{m[1]}/hcmUI/CandidateExperience/en/sites/{m[2]}/jobs")
        d = engine.get(a + f"?onlyData=true&expand=requisitionList&finder=findReqs;siteNumber={m[2]},limit=25,offset=0") if may else None
        L = ((d or {}).get("items") or [{}])[0]; ours = sum(j.get("PrimaryLocationCountry") == "IN" for j in L.get("requisitionList") or [])
        print("    try", h, "oracle", m[1], m[2], "robots", may, "openings", L.get("TotalJobsCount"), "India in the first 25:", ours, flush=True)
        if ours: return "oracle", f"{m[1]}/{m[2]}", L.get("TotalJobsCount")
    if x.get("india"): return "jobposting", x["list"], x["india"]          # seen in the visit itself: no more pages of this company tonight
    return None


def main(n=60):
    today = dt.datetime.now(engine.IST).date()
    load = lambda f, d: json.loads(f.read_text(encoding="utf-8")) if f.exists() else d
    sites, seeds, found = load(SITES, {}), load(HERE / "seeds.json", {}), load(FOUND, {})
    if "--seeds" in sys.argv or "wikidata" not in seeds: seeds = wikidata(seeds); (HERE / "seeds.json").write_text(json.dumps(seeds, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    names = {h: n for g in seeds.values() for h, n in g.items()}
    only = [a for a in sys.argv[1:] if "." in a]                          # python3 finder.py groww.in: look at this one again
    todo = only or chosen(sites, names, today, n); known = {(k, v) for k, l in load(HERE / "boards.json", {}).items() for v in l} | {(k, v) for k, l in found.items() for v in l}
    with cf.ThreadPoolExecutor(12) as x:
        for h, r in zip(todo, x.map(lambda h: _safe(h), todo)): sites[h] = dict(n=names[h], tries=sites.get(h, {}).get("tries", 0) + 1, **r)
    new = []
    for h in todo + [h for h, x in sites.items() if "oracle" in (x.get("later") or {}) and not x.get("live") and not x.get("tried") and x["state"] not in FINAL and h not in todo]:
        r = sites[h]; print(f"  {h:28} {r['state']:26} {r.get('pages')} pages", r.get("open") or r.get("later") or "", flush=True)
        t = test_found(h, r, today) if r["state"] in ("open board", "job notes in the page") or "oracle" in (r.get("later") or {}) and r["state"] not in FINAL else None
        if "oracle" in (r.get("later") or {}): r["tried"] = today.isoformat()
        if t and t[0] in ("oracle", "jobposting") and not r.get("terms"): print("    waits: no page with terms found, so a person looks first", h); r["waits"] = "terms not found"; t = None
        if t and t[:2] not in known: found.setdefault(t[0], {})[t[1]] = names[h]; r["live"] = t[0]; new.append((names[h], t[0], t[2])); known.add(t[:2])
    SITES.parent.mkdir(exist_ok=True)
    SITES.write_text("{\n" + ",\n".join(f"{json.dumps(k)}:{json.dumps(v, ensure_ascii=False)}" for k, v in sorted(sites.items())) + "\n}\n", encoding="utf-8")
    FOUND.write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(todo), "sites:", dict(collections.Counter(sites[h]["state"] for h in todo)), "| new in the engine:", new, "| still to visit:", len(chosen(sites, names, today, 10 ** 6)))


def wikidata(seeds):
    """More companies from Wikidata (free, CC0): organisations in India with a website. Hospitals, hotels and shops first, because they have many beginner jobs."""
    import requests
    have, out = {h for g in seeds.values() for h in g}, {}
    for t in "Q16917 Q27686 Q1631129 Q507619 Q18043413 Q22687 Q2143354 Q4830453 Q6881511 Q783794 Q891723 Q161726 Q658255 Q1058914 Q18388277 Q4287745 Q210167 Q786820 Q936518 Q46970 Q249556 Q1194970 Q740752 Q270791 Q2085381 Q1110794".split():
        q = "SELECT DISTINCT ?w ?n WHERE { ?c wdt:P31 wd:%s; wdt:P17 wd:Q668; wdt:P856 ?w. FILTER NOT EXISTS { ?c wdt:P576 ?e } OPTIONAL { ?c rdfs:label ?n FILTER(LANG(?n)='en') } }" % t
        try: d = requests.get("https://query.wikidata.org/sparql", params=dict(query=q, format="json"), headers=engine.UA, timeout=80).json()["results"]["bindings"]
        except Exception as e: print("wikidata", t, type(e).__name__); continue
        for b in d:
            h = host(b["w"]["value"]).split(":")[0]
            if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", h) and h not in have and not CLOSED.search(h) and not re.search(r"\.(gov|nic|edu|ac)\.in$|wikipedia|blogspot|wordpress", h): out.setdefault(h, b.get("n", {}).get("value", h))
        time.sleep(2)
    print("wikidata:", len(out), "more websites")
    return dict(seeds, wikidata=out) if out else seeds


def _safe(h):
    try: return visit(h)
    except Exception as e: return dict(state="no answer", why=type(e).__name__, on=dt.datetime.now(engine.IST).date().isoformat(), pages=0)


if __name__ == "__main__": main(*(int(a) for a in sys.argv[1:] if a.isdigit()))
