import datetime as dt
import html
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine as e  # noqa: E402
import finder as f  # noqa: E402
import readers as r  # noqa: E402

DAY = dt.date(2027, 1, 10)


class Page:
    def __init__(self, url, text="", code=200): self.url, self.text, self.status_code = url, text, code


@pytest.fixture()
def web(monkeypatch):
    """An invented internet: {address: text or number}. asked = every page that was really opened."""
    pages, asked = {}, []

    class Session:
        headers = {}
        def get(self, u, **k):
            asked.append(u); x = pages.get(u, 404)
            return Page(u, "", x) if isinstance(x, int) else Page(u, x)
    import requests
    monkeypatch.setattr(requests, "Session", Session); monkeypatch.setattr(f, "PAUSE", 0)
    return pages, asked


JOB = lambda t, c="IN", **k: "<script type='application/ld+json'>" + json.dumps({"@context": "https://schema.org", "@type": "JobPosting", "title": t, "datePosted": "2027-01-02", "jobLocation": {"@type": "Place", "address": {"addressLocality": "Pune", "addressCountry": c}}, "description": "<p>Excel. 0-1 years of experience</p>", **k}) + "</script>"


def test_robots_first_and_a_no_is_final(web):
    pages, asked = web
    pages.update({"https://www.a.com/robots.txt": "User-agent: *\nDisallow: /", "https://www.a.com/": "never"})
    x = f.visit("a.com")
    assert x["state"] == "robots.txt says no" and asked == ["https://www.a.com/robots.txt"]
    assert not f.chosen({"a.com": dict(state=x["state"], on="2020-01-01")}, {"a.com": "A"}, DAY, 9)


def test_our_own_name_is_obeyed_too(web):
    pages, asked = web
    pages.update({"https://www.a.com/robots.txt": "User-agent: SkillToJob\nDisallow: /\n\nUser-agent: *\nAllow: /", "https://www.a.com/": "x"})
    assert f.visit("a.com")["state"] == "robots.txt says no" and len(asked) == 1


def test_careers_forbidden(web):
    pages, asked = web
    pages.update({"https://www.a.com/robots.txt": "User-agent: *\nDisallow: /careers", "https://www.a.com/": "<a href='/careers'>Careers</a>", "https://www.a.com/careers": "x"})
    assert f.visit("a.com")["state"] == "robots.txt says no" and "https://www.a.com/careers" not in asked


def test_terms_that_forbid(web):
    pages, asked = web
    pages.update({"https://www.a.com/": "<a href='/terms'>Terms of use</a><a href='/careers'>Careers</a>", "https://www.a.com/terms": "<p>Be nice. You may not use any robot, spider or other automated means to access the site. Thanks.</p>"})
    assert f.visit("a.com")["state"] == "the terms say no" and "https://www.a.com/careers" not in asked
    pages["https://www.a.com/terms"] = "We use automated systems to answer you. You may not copy our logo."
    assert f.visit("a.com")["state"] != "the terms say no"


def test_closed_door_and_broken_robots(web):
    pages, asked = web
    pages.update({"https://www.a.com/": 403}); assert f.visit("a.com")["state"] == "the door is closed"
    pages.update({"https://www.b.com/robots.txt": 503, "https://b.com/robots.txt": 503, "https://www.b.com/": "x", "https://b.com/": "x"}); asked.clear()
    assert f.visit("b.com")["state"] == "no answer" and "https://www.b.com/" not in asked


def test_finds_the_openings_within_seven_pages(web):
    pages, asked = web
    pages.update({"https://www.a.com/": "<a href='/about'>About</a><a href='/careers'>Careers</a>", "https://www.a.com/careers": "<a href='https://boards.greenhouse.io/acme/jobs/12'>Apply</a>" + "".join(f"<a href='/job/{i}'>View job {i}</a>" for i in range(30))})
    x = f.visit("a.com")
    assert x["state"] == "open board" and x["open"] == {"greenhouse": "acme"} and len(asked) <= 7
    pages["https://www.a.com/careers"] = "<a href='https://acme.zohorecruit.in/jobs/Careers'>Openings</a>"
    assert f.visit("a.com")["open"] == {"zoho": "acme.zohorecruit.in"}
    pages["https://www.a.com/careers"] = "<a href='/jobs/1'>View job</a>"; pages["https://www.a.com/jobs/1"] = JOB("Store Associate")
    x = f.visit("a.com"); assert x["state"] == "job notes in the page" and x["list"] == "https://www.a.com/careers" and x["india"] == 1
    assert f.test_found("a.com", x, DAY) == ("jobposting", "https://www.a.com/careers", 1)


def test_closed_systems_are_not_followed(web):
    pages, asked = web
    pages.update({"https://www.a.com/": "<a href='https://careers.smartrecruiters.com/acme'>Careers</a><a href='https://www.linkedin.com/company/a/jobs'>Jobs</a>"})
    assert f.visit("a.com")["state"] == "no careers page" and not [u for u in asked if "smartrecruiters" in u or "linkedin" in u]


def test_jobposting_reader(web):
    pages, asked = web
    b = "https://www.a.com"
    pages.update({b + "/careers": "".join(f"<a href='/careers/{i}'>job {i}</a>" for i in range(1, 5)), b + "/careers/1": JOB("Store Associate"), b + "/careers/2": JOB("Sales Intern", c="US"), b + "/careers/3": JOB("Cashier", validThrough="2027-01-05"), b + "/careers/4": JOB("Chef")})
    rows = r.jobposting(b + "/careers", {b + "/careers/4": dict(u=b + "/careers/4", t="Chef")}, DAY)
    assert [x["t"] for x in rows] == ["Store Associate", "Chef"] and rows[0]["l"] == 0 and rows[0]["c"] == ["Pune"] and b + "/careers/4" not in asked
    pages[b + "/robots.txt"] = "User-agent: *\nDisallow: /careers"; assert r.jobposting(b + "/careers", {}, DAY) is None


def test_zoho_reader(web):
    pages, _ = web
    jobs = [dict(id="77", Posting_Title="Front Office Trainee", City="Pune", Country="India", Date_Opened="2027-01-03", Work_Experience="Fresher", Job_Description="<b>Excel</b>", Publish=True), dict(id="78", Posting_Title="Chef", City="Dubai", Country="UAE", Publish=True), dict(id="79", Posting_Title="Hidden", City="Pune", Country="India", Publish=False)]
    pages["https://acme.zohorecruit.in/jobs/Careers"] = f"<input type='hidden' id='jobs' value='{html.escape(json.dumps(jobs))}'>"
    rows = r.zoho("acme.zohorecruit.in", {}, DAY)
    assert len(rows) == 1 and rows[0]["l"] == 0 and rows[0]["u"].startswith("https://acme.zohorecruit.in/jobs/Careers/77/Front-Office-Trainee")


def test_found_boards_join_the_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(e, "HERE", tmp_path); monkeypatch.setattr(e, "NAMES", {})
    (tmp_path / "found.json").write_text(json.dumps({"lever": {"a": "Acme", "old": "Old"}, "zoho": {"b.zohorecruit.in": "Bee"}}))
    assert e.with_found({"lever": ["old"]}) == {"lever": ["old", "a"], "zoho": ["b.zohorecruit.in"]} and e.NAMES["zoho:b.zohorecruit.in"] == "Bee"


def test_careers_on_its_own_address(web):
    pages, asked = web
    pages.update({"https://www.a.com/": "<a href='/cookie-policy'>Legal cookie policy</a><p>built by script</p>", "https://careers.a.com/": "Open jobs <a href='https://jobs.lever.co/acme'>see openings</a>"})
    x = f.visit("a.com")
    assert x["open"] == {"lever": "acme"} and "terms" not in x and len(asked) <= 7


def test_no_answer_is_asked_again_after_a_week_then_rarely():
    s = lambda days, tries: {"a": dict(state="no answer", on=(DAY - dt.timedelta(days)).isoformat(), tries=tries)}
    assert [bool(f.chosen(s(d, t), {"a": "A"}, DAY, 1)) for d, t in ((3, 1), (8, 1), (8, 2), (91, 2))] == [False, True, False, True]


def test_oracle_sites_go_to_the_engine_only_when_robots_allow(web, monkeypatch):
    pages, _ = web
    x = dict(state="other system", later={"oracle": "abc.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1"})
    monkeypatch.setattr(e, "get", lambda u: {"items": [{"TotalJobsCount": 40, "requisitionList": [{"PrimaryLocationCountry": "IN"}]}]})
    assert f.test_found("a.com", x, DAY) == ("oracle", "abc.fa.ocs.oraclecloud.com/CX_1", 40)
    pages["https://abc.fa.ocs.oraclecloud.com/robots.txt"] = "User-agent: *\nDisallow: /"
    assert f.test_found("a.com", x, DAY) is None


def test_which_page_has_the_terms():
    for x in ("/terms-of-use", "/term-condition", "Terms and Conditions", "/legal/", "Disclaimer", "/terms.html"): assert f.TERMS.match(x), x
    for x in ("/funds/long-term-value-fund", "/cookie-policy/legal", "Returns", "determined"): assert not f.TERMS.match(x), x
