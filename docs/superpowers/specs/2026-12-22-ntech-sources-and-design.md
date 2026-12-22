# NTech: sources and design

## Sources

Measured over 31 issues, the weak point was the reader, not only the list: most stories had no
picture and several outlets no summary, because Trend Radar's RSS reader truncates raw markup
and ignores media elements. Android Authority and 9to5Mac supplied a fifth of all stories.

- The magazine reads its feeds itself (`feeds.py`); Trend Radar still supplies the platforms.
- Sources without a feed are read through a self-hosted RSSHub.
- Feeds carry a quality tier: `a` primary and specialist, `b` general press, `c` high volume.
  A feed entry scores `50 × tier weight × (1 − 0.1 × position in its feed)`, since feeds
  carry no engagement numbers.
- Tier `a` publishes weekly, so its entries stay eligible for 7 days; past the normal
  72 hours their score is multiplied by 0.6.
- Reddit (refuses the requests) and the duplicate Hacker News feed are gone.

## Design

- One accent, the red of manuscript rubrics (`#b7301c`), and a night blue for video and the
  PDF's covers. The twelve section colours are gone, so the pages read as one publication.
- IBM Plex Sans Arabic for headlines and interface, Noto Naskh Arabic for standfirsts and
  prose. No letter-spacing on Arabic.
- The front page is composed like a magazine (`layout.py`): a cover with three cover lines,
  four pictured stories, short items from the developer communities beside the rising list,
  departments alternating between a feature with a list and three pictured stories, the most
  watched videos, thin sections gathered together, and notable repositories. A story appears
  once; only the rising list may rank it again.
- No placeholders: a story without a picture is set in type alone, and an untranslated summary
  is left out. GitHub's generated name cards are not pictures.
- The PDF is a magazine rather than a printout of the site: photographic cover, contents, a
  highlights page, departments in columns, back cover.

## Link previews

`previews.py` reads each selected story's page for its Open Graph picture and description.
It runs only online and when `build.previews` is true.

- Only `https` pictures at least 600px wide and between 1.2:1 and 2.6:1 are used; logos,
  avatars and a picture shared by two stories are dropped.
- Addresses that do not resolve to public hosts are never requested, including after redirects.
- Results are cached in `data/previews.json`; a page that could not be read is tried again.
