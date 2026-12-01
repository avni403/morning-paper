"""
The Morning Edition - builds a daily newspaper PDF (and a weekly "Ideas" PDF).

Usage:
    python paper.py daily      # real daily edition (needs GEMINI_API_KEY)
    python paper.py weekly     # real weekly Ideas edition
    python paper.py demo       # sample edition, no API key or internet needed
"""
import datetime as dt
import html as htmllib
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import feedparser
import requests
from jinja2 import Environment, FileSystemLoader, select_autoescape

import config

ROOT = Path(__file__).parent
MEMORY = ROOT / "memory" / "stories.json"
ARCHIVE = ROOT / "memory" / "archive.json"
OUT = ROOT / "output"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
UA = "Mozilla/5.0 (compatible; MorningEditionBot/1.0)"


# ----------------------------------------------------------------- helpers
def now():
    return dt.datetime.now(IST)


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def save_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False))


def strip_html(s):
    return htmllib.unescape(re.sub(r"<[^>]+>", " ", s or ""))


def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def tokens(title):
    return set(re.findall(r"[a-z0-9]{3,}", title.lower()))


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def slug(text):
    return "s_" + re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def long_date(d):
    return f"{d.strftime('%A')}, {d.day} {d.strftime('%B %Y')}"


# ----------------------------------------------------------------- fetching
def entry_time(e):
    t = e.get("published_parsed") or e.get("updated_parsed")
    if not t:
        return None
    return dt.datetime(*t[:6], tzinfo=dt.timezone.utc)


def fetch_candidates(feeds, hours, per_feed=10, total_cap=260):
    cutoff = now() - dt.timedelta(hours=hours)
    items, failed = [], []
    for hint, name, url in feeds:
        try:
            r = requests.get(url, timeout=20, headers={"User-Agent": UA})
            r.raise_for_status()
            parsed = feedparser.parse(r.content)
            if not parsed.entries:
                failed.append(f"{name} (empty)")
                continue
        except Exception as ex:
            failed.append(f"{name} ({type(ex).__name__})")
            continue
        taken = 0
        for e in parsed.entries:
            when = entry_time(e)
            if when and when < cutoff:
                continue
            title = clean(strip_html(e.get("title", "")))
            link = e.get("link", "")
            if not title or not link:
                continue
            snippet = clean(strip_html(e.get("summary", "")))[:300]
            items.append({"hint": hint, "source": name, "title": title,
                          "url": link, "snippet": snippet})
            taken += 1
            if taken >= per_feed:
                break
    # drop near-duplicate headlines (same story from several outlets keeps the first)
    kept, seen = [], []
    for it in items:
        tk = tokens(it["title"])
        if any(jaccard(tk, s) > 0.7 for s in seen):
            continue
        seen.append(tk)
        kept.append(it)
    kept = kept[:total_cap]
    for i, it in enumerate(kept):
        it["id"] = i
    return kept, failed


def fetch_text(url, limit):
    """Full article text where possible; empty string if blocked or paywalled."""
    try:
        import trafilatura
        r = requests.get(url, timeout=20, headers={"User-Agent": UA})
        r.raise_for_status()
        text = trafilatura.extract(r.text, include_comments=False, include_tables=False) or ""
        return clean(text)[:limit]
    except Exception:
        return ""


# ----------------------------------------------------------------- Gemini
def gemini(prompt, system):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        sys.exit("GEMINI_API_KEY is missing. Add it under Settings > Secrets and variables > Actions.")
    models = [os.environ.get("GEMINI_MODEL") or config.MODEL] + config.FALLBACK_MODELS
    last_error = ""
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
        }
        for attempt in range(4):
            try:
                r = requests.post(url, json=body, timeout=240,
                                  headers={"x-goog-api-key": key})
            except requests.RequestException as ex:
                last_error = str(ex)
                time.sleep(15)
                continue
            if r.status_code in (429, 500, 503):
                last_error = f"{model}: HTTP {r.status_code}"
                time.sleep(25 * (attempt + 1))
                continue
            if r.status_code == 404:
                last_error = f"{model}: not found"
                break  # try next model
            if r.status_code != 200:
                sys.exit(f"Gemini error {r.status_code}: {r.text[:400]}")
            try:
                parts = r.json()["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts)
                text = re.sub(r"^```(?:json)?|```$", "", text.strip()).strip()
                return json.loads(text)
            except Exception as ex:
                last_error = f"{model}: unreadable reply ({ex})"
                time.sleep(5)
        print(f"  model {model} failed ({last_error}), trying next...")
    sys.exit(f"All Gemini models failed. Last error: {last_error}")


SYSTEM = (
    "You are the meticulous editor of a daily newspaper for one reader. You are factual, neutral and concise. "
    "You never invent facts: every claim must come from the text you are given. Attribute contested claims "
    "('officials said', 'the company said'). Reply with JSON only."
)


# ----------------------------------------------------------------- daily edition
def stage1_select(cands, mem, today):
    active = [{"story_id": sid, "name": s["name"], "state": s["summary"], "last_update": s["last_update"]}
              for sid, s in mem["stories"].items()]
    sections = {k: f"{v[0]} (max {v[1]})" for k, v in config.SECTIONS.items()}
    lines = [f"[{c['id']}] ({c['source']}) {c['title']} - {c['snippet'][:200]}" for c in cands]
    prompt = f"""Today is {long_date(today)}.

{config.RULES}

SECTIONS (use these keys): {json.dumps(sections)}
Overall maximum: {config.MAX_TOTAL_STORIES} stories, plus at most {config.MAX_REPORTS} report brief.

ACTIVE STORIES THE READER IS FOLLOWING:
{json.dumps(active, ensure_ascii=False) if active else "(none yet)"}

CANDIDATE ARTICLES:
{chr(10).join(lines)}

Pick the stories for today's paper. Return JSON:
{{"selected": [{{"id": <candidate id>, "section": "<key>", "importance": <1-5, 5 = front page>,
  "track": <true/false>, "story_id": "<active story id or null>", "new_story_name": "<short name if track and new, else null>"}}],
 "reports": [<candidate ids of major reports worth a 6-7 point brief, usually 0>]}}"""
    return gemini(prompt, SYSTEM)


def validate_selection(sel, cands):
    by_id = {c["id"]: c for c in cands}
    seen, chosen = set(), []
    for s in sel.get("selected", []):
        cid = s.get("id")
        if cid not in by_id or cid in seen or s.get("section") not in config.SECTIONS:
            continue
        seen.add(cid)
        chosen.append(s)
    # enforce per-section caps, then overall cap, keeping the most important
    chosen.sort(key=lambda s: -int(s.get("importance", 1) or 1))
    per, final = {}, []
    for s in chosen:
        if per.get(s["section"], 0) >= config.SECTIONS[s["section"]][1]:
            continue
        per[s["section"]] = per.get(s["section"], 0) + 1
        final.append(s)
    final = final[:config.MAX_TOTAL_STORIES]
    reports = [r for r in sel.get("reports", []) if r in by_id and r not in seen][:config.MAX_REPORTS]
    return final, reports


def stage2_write(selected, reports, cands, mem, today):
    by_id = {c["id"]: c for c in cands}
    blocks = []
    for s in selected:
        c = by_id[s["id"]]
        text = fetch_text(c["url"], 3500) or c["snippet"]
        prior = mem["stories"].get(s.get("story_id") or "")
        prior_txt = (f"\nEARLIER IN THIS STORY (as of {prior['last_update']}): {prior['summary']}"
                     if prior else "")
        blocks.append(f"### STORY id={c['id']} section={s['section']} importance={s.get('importance')}\n"
                      f"Source: {c['source']}\nHeadline: {c['title']}{prior_txt}\nArticle text:\n{text}")
    for rid in reports:
        c = by_id[rid]
        text = fetch_text(c["url"], 9000) or c["snippet"]
        blocks.append(f"### REPORT id={c['id']}\nSource: {c['source']}\nHeadline: {c['title']}\nArticle text:\n{text}")
    prompt = f"""Today is {long_date(today)}. Write the paper from the material below, using ONLY facts in it.

For each STORY write:
- headline: clear, specific, neutral, under 14 words (no clickbait)
- body: 160-220 words for importance 5, otherwise 80-140 words. Plain paragraphs, lead with what happened,
  then who / numbers / why it matters. Separate paragraphs with a blank line.
- previously: ONLY if "EARLIER IN THIS STORY" is given, one sentence recalling it and what is new now; else "".
- memory_summary: one sentence (max 35 words) on the current state of play, for tomorrow's editor.

For each REPORT write: headline, what_it_is (one sentence: who published it and why it matters),
takeaways (6 to 7 items, each 1-2 sentences, specific numbers where the text has them), so_what (one sentence for an investor).

Return JSON: {{"stories": [{{"id":0,"headline":"","body":"","previously":"","memory_summary":""}}],
 "reports": [{{"id":0,"headline":"","what_it_is":"","takeaways":[""],"so_what":""}}]}}

MATERIAL:
{chr(10).join(blocks)}"""
    return gemini(prompt, SYSTEM)


def related_links(item, cands, n):
    tk = tokens(item["title"])
    scored = [(jaccard(tk, tokens(c["title"])), c) for c in cands if c["url"] != item["url"]]
    scored = [x for x in sorted(scored, key=lambda x: -x[0]) if x[0] >= 0.25][:n]
    return [{"source": c["source"], "url": c["url"], "title": c["title"]} for _, c in scored]


def assemble_daily(selected, reports, written, cands, mem, today, failed, demo=False):
    by_id = {c["id"]: c for c in cands}
    sel_by_id = {s["id"]: s for s in selected}
    stories = []
    for w in written.get("stories", []):
        s, c = sel_by_id.get(w.get("id")), by_id.get(w.get("id"))
        if not s or not c or not clean(w.get("body", "")):
            continue
        stories.append({
            "id": c["id"], "section": s["section"], "importance": int(s.get("importance", 1) or 1),
            "headline": clean(w.get("headline")) or c["title"], "body": w["body"].strip(),
            "previously": clean(w.get("previously")), "source": c["source"], "url": c["url"],
            "developing": bool(s.get("story_id") and s["story_id"] in mem["stories"]),
            "related": related_links(c, cands, 2),
            "memory_summary": clean(w.get("memory_summary")), "track": bool(s.get("track")),
            "story_id": s.get("story_id"), "new_story_name": s.get("new_story_name"),
        })
    rep_out = []
    for w in written.get("reports", []):
        c = by_id.get(w.get("id"))
        if not c or not w.get("takeaways"):
            continue
        rep_out.append({"headline": clean(w.get("headline")) or c["title"], "what_it_is": clean(w.get("what_it_is")),
                        "takeaways": [clean(t) for t in w["takeaways"]][:7], "so_what": clean(w.get("so_what")),
                        "source": c["source"], "url": c["url"], "related": related_links(c, cands, 3)})
    if not stories:
        sys.exit("The editor returned no usable stories. Check the run log above.")
    stories.sort(key=lambda s: -s["importance"])
    lead, rest = stories[0], stories[1:]
    sections = []
    for key, (title, _) in config.SECTIONS.items():
        group = [s for s in rest if s["section"] == key]
        if group:
            sections.append({"key": key, "title": title, "stories": group})
    words = sum(len(s["body"].split()) + len(s["headline"].split()) for s in stories)
    words += sum(len(" ".join(r["takeaways"]).split()) + 25 for r in rep_out)
    following = [{"name": v["name"], "summary": v["summary"]} for v in mem["stories"].values()]
    return {
        "paper_name": config.PAPER_NAME, "date_long": long_date(today),
        "edition": mem.get("edition", 0) + (0 if demo else 1), "lead": lead, "sections": sections,
        "reports": rep_out, "following": following, "minutes": max(1, round(words / config.READ_WPM)),
        "n_stories": len(stories), "demo": demo, "failed_feeds": failed,
    }


def update_memory(ctx, mem, today):
    iso = today.date().isoformat()
    all_stories = [ctx["lead"]] + [s for sec in ctx["sections"] for s in sec["stories"]]
    for s in all_stories:
        if not s["track"] or not s["memory_summary"]:
            continue
        sid = s["story_id"] if s["story_id"] in mem["stories"] else slug(s["new_story_name"] or s["headline"])
        old = mem["stories"].get(sid, {})
        mem["stories"][sid] = {"name": old.get("name") or s["new_story_name"] or s["headline"],
                               "summary": s["memory_summary"], "last_update": iso,
                               "first_seen": old.get("first_seen", iso)}
    cutoff = (today - dt.timedelta(days=21)).date().isoformat()
    mem["stories"] = {k: v for k, v in mem["stories"].items() if v["last_update"] >= cutoff}
    mem["edition"] = ctx["edition"]
    mem["last_built"] = iso
    save_json(MEMORY, mem)
    arch = load_json(ARCHIVE, [])
    arch += [{"date": iso, "section": s["section"], "headline": s["headline"], "url": s["url"]} for s in all_stories]
    arch = [a for a in arch if a["date"] >= cutoff]
    save_json(ARCHIVE, arch)


# ----------------------------------------------------------------- weekly Ideas edition
def run_weekly(today):
    mem = load_json(MEMORY, {"edition": 0, "stories": {}})
    arch = load_json(ARCHIVE, [])
    week_cut = (today - dt.timedelta(days=7)).date().isoformat()
    week = [a for a in arch if a["date"] >= week_cut]
    cands, failed = fetch_candidates(config.OPINION_FEEDS, 24 * 7, per_feed=12, total_cap=140)
    print(f"Fetched {len(cands)} opinion/long-form pieces. Failed feeds: {failed or 'none'}")
    if len(cands) < 8:
        sys.exit("Too few opinion pieces fetched - check your internet or the feed list.")
    lines = [f"[{c['id']}] ({c['source']}) {c['title']} - {c['snippet'][:160]}" for c in cands]
    week_lines = [f"- ({a['section']}) {a['headline']}" for a in week]
    active = [f"- {v['name']}: {v['summary']}" for v in mem["stories"].values()]
    prompt1 = f"""Today is {long_date(today)}. You edit the weekly IDEAS edition: the reader's deeper-reading companion to a factual
daily paper. Build it around what the reader actually saw this week.

STORIES IN THIS WEEK'S DAILY PAPERS:
{chr(10).join(week_lines) or '(none)'}

ONGOING STORIES:
{chr(10).join(active) or '(none)'}

OPINION / LONG-FORM CANDIDATES (all from this week):
{chr(10).join(lines)}

Choose:
- debates: 2 genuinely contested questions connected to this week's news (politics, economics, AI, geopolitics). For each, pick 2-3 candidate
  pieces that argue DIFFERENT sides. Never pick a debate where only one side is represented in the candidates.
- reads: up to 6 other excellent long-form or analytical pieces worth the reader's time (ids).
- explainer_topics: 3 topics from the week's news that the reader needs background on to truly understand it
  (e.g. how a mechanism works). 
- concepts: 2 fundamental ideas from science, finance or economics that connect to this week's news.

Return JSON: {{"debates":[{{"question":"","ids":[0,1]}}],"reads":[0],"explainer_topics":[{{"title":"","why":""}}],
"concepts":[{{"term":"","domain":""}}]}}"""
    sel = gemini(prompt1, SYSTEM)
    by_id = {c["id"]: c for c in cands}
    debates_in = []
    for d in sel.get("debates", [])[:2]:
        ids = [i for i in d.get("ids", []) if i in by_id][:3]
        if len(ids) >= 2:
            debates_in.append({"question": d.get("question", ""), "ids": ids})
    blocks = []
    for n, d in enumerate(debates_in):
        for i in d["ids"]:
            c = by_id[i]
            blocks.append(f"### DEBATE {n} piece id={i} ({c['source']}): {c['title']}\n{fetch_text(c['url'], 4500) or c['snippet']}")
    prompt2 = f"""Today is {long_date(today)}. Write the weekly Ideas edition.

THIS WEEK'S DAILY STORIES (context only):
{chr(10).join(week_lines) or '(none)'}

EXPLAINER TOPICS: {json.dumps(sel.get('explainer_topics', []), ensure_ascii=False)}
CONCEPTS: {json.dumps(sel.get('concepts', []), ensure_ascii=False)}

DEBATE SOURCE PIECES:
{chr(10).join(blocks)}

Write:
- explainers: for each topic, 320-420 words, clear and accurate background a smart non-specialist needs. Use well-established knowledge;
  avoid precise figures unless certain; where something is uncertain say so. No opinion.
- concepts: for each, 110-150 words explaining the idea and why it matters. Include one concrete example.
- debates: for each debate: context (50-70 words, neutral), positions (one per source piece, in that piece's author's own logic:
  label = short name of the position, argument = 90-140 words fairly representing the strongest version of it, source_id = the piece id),
  common_ground (1-2 sentences on what both sides accept), what_would_change_minds (1-2 sentences). Be scrupulously even-handed;
  do not say which side is right.

Return JSON: {{"explainers":[{{"title":"","body":""}}],"concepts":[{{"term":"","body":""}}],
"debates":[{{"question":"","context":"","positions":[{{"label":"","argument":"","source_id":0}}],"common_ground":"","what_would_change_minds":""}}]}}"""
    written = gemini(prompt2, SYSTEM)
    for d in written.get("debates", []):
        for p in d.get("positions", []):
            c = by_id.get(p.get("source_id"))
            p["source"], p["url"], p["piece"] = (c["source"], c["url"], c["title"]) if c else ("", "", "")
    reads = [{"source": by_id[i]["source"], "title": by_id[i]["title"], "url": by_id[i]["url"],
              "note": by_id[i]["snippet"][:180]} for i in sel.get("reads", []) if i in by_id][:6]
    words = sum(len((e.get("body") or "").split()) for e in written.get("explainers", []) + written.get("concepts", []))
    words += sum(len(p.get("argument", "").split()) for d in written.get("debates", []) for p in d.get("positions", []))
    ctx = {"paper_name": config.PAPER_NAME, "date_long": long_date(today), "explainers": written.get("explainers", []),
           "concepts": written.get("concepts", []), "debates": written.get("debates", []), "reads": reads,
           "minutes": max(1, round(words / config.READ_WPM)), "demo": False, "failed_feeds": failed}
    return ctx


# ----------------------------------------------------------------- rendering
def render(template, ctx, out_path):
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))
    env.filters["paras"] = lambda s: [p.strip() for p in re.split(r"\n\s*\n", s or "") if p.strip()]
    env.filters["domain"] = lambda u: urlparse(u).netloc.replace("www.", "")
    page = env.get_template(template).render(**ctx)
    from weasyprint import HTML
    OUT.mkdir(exist_ok=True)
    HTML(string=page, base_url=str(ROOT)).write_pdf(str(out_path))
    out_path.with_suffix(".html").write_text(page)
    print(f"Saved {out_path}")


# ----------------------------------------------------------------- demo
def demo_daily(today):
    filler = ("This is placeholder text that shows how a real story will look in your paper. The editor will replace it "
              "with a short, factual account of what happened, who was involved, the key numbers, and why it matters. ")
    cands, selected, written = [], [], {"stories": [], "reports": []}
    plan = [("world", 5, "Sample: a major diplomatic summit ends with a surprise agreement", 2),
            ("world", 3, "Sample: foreign election results reshape the governing coalition", 1),
            ("world", 3, "Sample: sanctions package announced after weeks of talks", 1),
            ("india", 4, "Sample: Supreme Court rules on a landmark regulatory question", 1),
            ("india", 3, "Sample: Parliament passes a new bill on data governance", 1),
            ("ai", 4, "Sample: a leading lab releases its newest model", 1),
            ("ai", 3, "Sample: regulators publish draft rules for advanced AI", 1),
            ("business", 3, "Sample: a late-stage startup raises a very large funding round", 1),
            ("markets", 4, "Sample: IPO opens with strong subscription on day one", 1),
            ("markets", 3, "Sample: the central bank holds rates and signals caution", 1),
            ("science", 3, "Sample: researchers report a fundamental advance in materials", 1),
            ("sports", 3, "Sample: tennis final goes to a deciding set", 1),
            ("sports", 3, "Sample: cricket series level going into the final Test", 1),
            ("sports", 2, "Sample: chess tournament leader holds the lead after round 7", 1)]
    for i, (sec, imp, title, reps) in enumerate(plan):
        cands.append({"id": i, "hint": sec, "source": "Sample Source", "title": title, "snippet": "",
                      "url": f"https://example.com/story-{i}"})
        selected.append({"id": i, "section": sec, "importance": imp, "track": i in (0, 5), "story_id": None,
                         "new_story_name": title[8:40] if i in (0, 5) else None})
        body = "\n\n".join([filler * 2] * (reps + (1 if imp == 5 else 0)))
        written["stories"].append({"id": i, "headline": title, "body": body,
                                   "previously": "Earlier this week: placeholder recap of how the story began." if i == 1 else "",
                                   "memory_summary": "placeholder"})
    cands.append({"id": 99, "hint": "markets", "source": "Sample Institute", "title": "Sample: annual economic outlook report",
                  "snippet": "", "url": "https://example.com/report"})
    written["reports"].append({"id": 99, "headline": "Sample: Annual economic outlook report released",
                               "what_it_is": "A placeholder showing where the 6-7 point report brief will appear.",
                               "takeaways": [f"Placeholder takeaway number {n}, with the specific number or finding from the report." for n in range(1, 8)],
                               "so_what": "Placeholder: what this means for an investor."})
    mem = {"edition": 0, "stories": {"s_demo": {"name": "Sample ongoing story", "summary": "Placeholder state of play.",
                                                "last_update": today.date().isoformat()}}}
    selected[1]["story_id"] = "s_demo"
    return assemble_daily(selected, [99], written, cands, mem, today, [], demo=True)


# ----------------------------------------------------------------- main
def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "daily"
    today = now()
    stamp = today.strftime("%Y-%m-%d")
    if mode == "demo":
        render("daily.html", demo_daily(today), OUT / f"demo-{stamp}.pdf")
        return
    scheduled = os.environ.get("GITHUB_EVENT_NAME") == "schedule"
    if mode == "weekly":
        if scheduled and load_json(MEMORY, {}).get("last_weekly") == stamp:
            print("Weekly edition was already built today. Skipping this backup run.")
            return
        ctx = run_weekly(today)
        render("weekly.html", ctx, OUT / f"ideas-{stamp}.pdf")
        mem = load_json(MEMORY, {"edition": 0, "stories": {}})
        mem["last_weekly"] = stamp
        save_json(MEMORY, mem)
        return
    mem = load_json(MEMORY, {"edition": 0, "stories": {}})
    if scheduled and mem.get("last_built") == stamp:
        print("Today's paper was already built. Skipping this backup run.")
        return
    cands, failed = fetch_candidates(config.DAILY_FEEDS, config.LOOKBACK_HOURS)
    print(f"Fetched {len(cands)} candidate articles. Failed feeds: {failed or 'none'}")
    if len(cands) < 15:
        sys.exit("Too few articles fetched - the news sites may be blocking this run. See the log above.")
    sel = stage1_select(cands, mem, today)
    selected, reports = validate_selection(sel, cands)
    print(f"Editor picked {len(selected)} stories and {len(reports)} report(s).")
    written = stage2_write(selected, reports, cands, mem, today)
    ctx = assemble_daily(selected, reports, written, cands, mem, today, failed)
    render("daily.html", ctx, OUT / f"morning-edition-{stamp}.pdf")
    update_memory(ctx, mem, today)
    print(f"Done: {ctx['n_stories']} stories, about {ctx['minutes']} min read.")


if __name__ == "__main__":
    main()
