# NTech: AI labs section

## Goal

One place to follow what AI companies announce themselves. Press and community coverage stay
out of it. In the 22 December issue only about 4 of 94 links came from the companies: the
daily selection drowns them.

## Page

`labs.html`, titled «المختبرات», is the second tab after «الرئيسية».

- A text timeline of the last 30 days, newest first, grouped by day in the site's timezone.
  No pictures.
- Each entry: company, kind, Arabic title, Arabic summary when translated, the original
  English title, and a link to the source.
- Filters by company and by kind (أخبار، أبحاث، هندسة), and a search box over titles and
  summaries in both languages.
- A «جديد» mark on entries published since the reader's previous visit, kept in
  `localStorage`.
- Without JavaScript the whole timeline is readable and the controls are hidden.
- Companies with nothing in the window do not appear in the filter.
- The front page gets a «من المختبرات» strip with the five newest entries that are not
  already on that page.

The timeline is not bound by `issue.*` caps, `filters.min_score` or the local AI filter.
`filters.blocklist` and `spam_patterns` still apply. It is not part of the PDF.

## Configuration

A `labs` block replaces the company entries of `feeds`; no feed is listed twice.

```yaml
labs:
  window_days: 30
  companies:
    - name: Anthropic
      slug: anthropic
      feeds:
        - {name: Anthropic News, url: "rsshub:/anthropic/news", tier: a, kind: news}
```

`kind` is `news`, `research` or `engineering`, and comes from the feed, never from the
title. Slugs are unique. Invalid values stop the build with exit code 2. The code's default
configuration carries the same companies.

| Company | Feeds |
|---|---|
| OpenAI | blog, research |
| Anthropic | news, research, engineering |
| Google | DeepMind, Google Research, Google AI blog |
| Hugging Face | blog |
| NVIDIA | `blogs.nvidia.com/blog/category/generative-ai/feed/` |
| Cohere | `rsshub:/cohere/blog` |
| Allen AI | `allenai.org/rss.xml` |
| Apple | `machinelearning.apple.com/rss.xml` |
| Amazon | `amazon.science/index.rss` |
| Mistral | `rsshub:/mistral/news` |
| Microsoft Research | `microsoft.com/en-us/research/feed/` |
| DeepSeek | `rsshub:/deepseek/news` |

xAI has no working feed, Meta AI's and Qwen's stopped updating, and Perplexity's answered
503, so none of them is listed. `Hugging Face Papers` is community work and stays in `feeds`.

## Collection and storage

Each lab feed is downloaded once, keeping every entry of the last `window_days`. The daily
issue receives from it what it receives today: the first `limit_per_feed` entries within the
tier's maximum age. Newly listed companies therefore also reach the daily issue.

`labs.py` merges the entries into `data/labs.json`, keyed by URL:

- An entry keeps its stored fields when a later build sees it again, except title and
  summary that were untranslated and now are.
- Entries older than the window, or of a company no longer configured, are dropped.
- An entry without a publish date is skipped and counted in the build output; dating it at
  first sight would present old posts as new.

Titles and summaries go through the existing translation cache. Source-derived text is
escaped by Jinja2 and never marked safe.

## Failures

A broken feed or a stopped RSSHub leaves the stored entries in place, and the build prints
the failing feed. Nothing in this section aborts a build. A missing or unreadable
`data/labs.json` starts empty. With no entries, the page, the tab and the strip are left
out.

`--offline` renders the stored `data/labs.json` and fetches nothing.

## Testing

Without network: merge, deduplication and pruning; late translation; undated entries;
the daily subset matching today's behaviour; configuration validation; rendering of the page,
the strip without repeated stories, and the absence of all three when empty.

## Known limit

Some feeds expose only their last ten posts. The first weeks can be incomplete, and builds
days apart can miss posts. Scheduling the local build is the follow-up that closes this.
