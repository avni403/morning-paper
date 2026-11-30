"""
Everything you may want to tweak lives in this file.
Edit it right on GitHub (pencil icon) - no coding needed.
"""

PAPER_NAME = "The Morning Edition"

# Free Gemini models, tried in this order. If Google renames models later,
# you can override the first one with a GitHub variable called GEMINI_MODEL.
MODEL = "gemini-2.5-flash"
FALLBACK_MODELS = ["gemini-2.5-flash-lite", "gemini-flash-latest"]

LOOKBACK_HOURS = 30          # how far back the daily paper looks for news
READ_WPM = 230               # used for the "min read" estimate

# key -> (title in the paper, max stories per day)
SECTIONS = {
    "world":    ("World & Geopolitics",   4),
    "india":    ("India: Government & Policy", 3),
    "ai":       ("AI & Technology",       3),
    "business": ("Startups & Business",   2),
    "markets":  ("Markets & IPOs",        2),
    "science":  ("Science",               2),
    "sports":   ("Sports",                3),
}
MAX_TOTAL_STORIES = 16
MAX_REPORTS = 1

# (section hint, source name, RSS url). Dead feeds are skipped automatically,
# and the run log tells you which ones failed. Add or remove freely.
DAILY_FEEDS = [
    ("world", "BBC World", "http://feeds.bbci.co.uk/news/world/rss.xml"),
    ("world", "Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("world", "The Guardian World", "https://www.theguardian.com/world/rss"),
    ("world", "NYT World", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"),
    ("world", "The Hindu International", "https://www.thehindu.com/news/international/feeds/rss"),
    ("india", "The Hindu National", "https://www.thehindu.com/news/national/feeds/rss"),
    ("india", "Indian Express India", "https://indianexpress.com/section/india/feed/"),
    ("india", "Indian Express Explained", "https://indianexpress.com/section/explained/feed/"),
    ("ai", "TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("ai", "The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("ai", "Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
    ("ai", "MIT Technology Review", "https://www.technologyreview.com/feed/"),
    ("business", "TechCrunch", "https://techcrunch.com/feed/"),
    ("business", "Inc42", "https://inc42.com/feed/"),
    ("business", "Entrackr", "https://entrackr.com/feed"),
    ("business", "Guardian Business", "https://www.theguardian.com/business/rss"),
    ("business", "CNBC Business", "https://www.cnbc.com/id/10001147/device/rss/rss.html"),
    ("markets", "Economic Times Markets", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
    ("markets", "Mint Markets", "https://www.livemint.com/rss/markets"),
    ("markets", "Moneycontrol Business", "https://www.moneycontrol.com/rss/business.xml"),
    ("markets", "Business Standard Markets", "https://www.business-standard.com/rss/markets-106.rss"),
    ("markets", "The Hindu BusinessLine", "https://www.thehindubusinessline.com/feeder/default.rss"),
    ("science", "Nature", "https://www.nature.com/nature.rss"),
    ("science", "Quanta Magazine", "https://www.quantamagazine.org/feed/"),
    ("science", "ScienceDaily", "https://www.sciencedaily.com/rss/top/science.xml"),
    ("science", "New Scientist", "https://www.newscientist.com/feed/home/"),
    ("sports", "ESPNcricinfo", "https://www.espncricinfo.com/rss/content/story/feeds/0.xml"),
    ("sports", "BBC Football", "http://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("sports", "BBC Tennis", "http://feeds.bbci.co.uk/sport/tennis/rss.xml"),
    ("sports", "Chess.com News", "https://www.chess.com/rss/news"),
    ("sports", "The Hindu Sport", "https://www.thehindu.com/sport/feeds/rss"),
]

# Used only for the weekly Ideas edition: opinion and long-form sources.
OPINION_FEEDS = [
    ("opinion", "The Hindu Opinion", "https://www.thehindu.com/opinion/lead/feeds/rss"),
    ("opinion", "Indian Express Opinion", "https://indianexpress.com/section/opinion/feed/"),
    ("opinion", "Mint Opinion", "https://www.livemint.com/rss/opinion"),
    ("opinion", "The Guardian Opinion", "https://www.theguardian.com/commentisfree/rss"),
    ("opinion", "NYT Opinion", "https://rss.nytimes.com/services/xml/rss/nyt/Opinion.xml"),
    ("opinion", "Project Syndicate", "https://www.project-syndicate.org/rss"),
    ("opinion", "Foreign Policy", "https://foreignpolicy.com/feed/"),
    ("opinion", "The Conversation", "https://theconversation.com/global/articles.atom"),
    ("opinion", "Aeon", "https://aeon.co/feed.rss"),
    ("opinion", "Quanta Magazine", "https://www.quantamagazine.org/feed/"),
]

# ---------------------------------------------------------------------------
# The editor's rulebook. This is the part to tune after you read a few editions.
# ---------------------------------------------------------------------------
RULES = """
READER PROFILE: a finance professional in India. Wants to stay informed on current events,
not be told what to think. The paper is factual and neutral; opinion and ideology
belong in the separate weekly Ideas edition, never here.

INCLUDE
- world: wars, diplomacy, sanctions, summits, major international developments. Elections abroad:
  results, what the campaign was about, the mandate won, key policy platforms.
- india: government decisions, new laws and bills, Supreme Court / High Court rulings,
  policy and regulation, and elections (schedules, results, what the mandate means).
  EXCLUDE Indian party politics: rallies, defections, leaders trading barbs, alliance gossip,
  who-said-what, candidate lists, internal party feuds.
- ai: model releases, important research, regulation and policy, big company moves.
- business: major funding rounds, large M&A, strategic shifts of important companies, startups.
- markets: IPOs (price band, subscription, listing performance, upcoming pipeline), central bank
  decisions and signals (RBI, Fed, ECB), inflation / GDP / trade data, FII-DII flows,
  regulatory changes (SEBI, tax, capital controls), structural shifts in a sector.
  Earnings ONLY if a bellwether surprise that says something about a whole sector.
- science: fundamental or important discoveries and concepts, significant new technology.
  Skip gadget news and press-release-style "study finds" fluff.
- sports: only cricket, football, chess, tennis. Major events only: who is competing, results,
  standings. Skip transfer rumours and routine league games unless title-deciding.
- reports: major reports (RBI, IMF, World Bank, Economic Survey, OECD, big research houses).

EXCLUDE ALWAYS
- Routine quarterly results ("X net profit rose Y%"), daily index moves, target-price changes,
  stock tips, celebrity and lifestyle news, crime stories without policy significance,
  anything that is only opinion.

CONTINUITY
- You are given a list of ACTIVE STORIES the reader is already following. If a candidate is a
  meaningful new development in one of them, select it and set story_id. Do not select
  repeat coverage that adds nothing new.
- Set track=true only for a genuinely large, ongoing issue that deserves follow-up on future days
  (a war, an election, a major regulation fight, a big deal) - not one-off events.

QUALITY BAR
- Prefer the story that matters in a month over the story that trends today.
- If a quiet news day only yields a few good stories, return fewer. Never pad.
"""
