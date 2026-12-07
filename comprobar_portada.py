import time
from descubrimiento import page_entries, discover_web
from hub_rss import make_session, fetch, extract_page

session = make_session()
body, base = fetch(session, 'https://news.mit.edu/')
# Exercise HTML discovery directly, without using or requiring any advertised RSS.
entries = discover_web(session, body, base, fetch, days=30, deadline=time.monotonic())
assert entries, 'No editorial links were recognized in the public page'
examples = []
for entry in entries[:3]:
    try:
        page, resolved = fetch(session, entry['link'])
        extracted = extract_page(page, resolved)
        if len(extracted['content']) > 1000:
            examples.append({'url': resolved, 'language': extracted['language'], 'body_characters': len(extracted['content'])})
    except Exception:
        continue
assert examples, 'No complete article body could be extracted from the public page'
print({'discovered_from_html': len(entries), 'verified_articles': examples})
