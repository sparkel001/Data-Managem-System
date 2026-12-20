"""Validate a complete batch before opening its write transaction."""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def text(value):
    return isinstance(value, str) and bool(value.strip()) and '\x00' not in value


def source_id(value):
    return isinstance(value, str) and re.fullmatch(r'[1-9][0-9]*', value)


def source_url(value):
    if not text(value):
        return False
    url = urlsplit(value)
    return (url.scheme == 'https' and url.netloc in
            {'movie.douban.com', 'www.douban.com', 'm.douban.com'} and bool(url.path.strip('/')))


def timestamp(value):
    require(text(value), 'expected timestamp with timezone')
    require(datetime.fromisoformat(value).utcoffset() is not None, 'timezone required')


def validate_batch(rows, *, historical=False):
    require(isinstance(rows, list) and rows, 'expected a non-empty array of movies')
    films, reviews, names = set(), set(), {}
    for i, row in enumerate(rows, 1):
        try:
            validate_movie(row, films, reviews, names, historical)
        except (ValueError, KeyError, TypeError, InvalidOperation) as exc:
            raise ValueError(f'record {i}: {exc}') from exc


def validate_movie(r, films, reviews, names, historical=False):
    require(isinstance(r, dict), 'expected movie object')
    require(not r.get('rejection_reasons'), 'unresolved rejection_reasons')
    require(not set(r).intersection({'ratings','reviews','user_id','review_likes','user_movie_status'}),
            'local user data not accepted')
    sid = r['source_id']
    require(source_id(sid) and sid not in films, 'invalid or duplicate movie ID')
    films.add(sid)
    require(r['source_url'] in {f'https://movie.douban.com/subject/{sid}/',
                                f'https://movie.douban.com/subject/{sid}'}, 'URL/ID mismatch')
    require(text(r['title']) and text(r['synopsis']), 'title and synopsis required')
    require(type(r['release_year']) is int and 1 <= r['release_year'] <= 9999, 'invalid release year')
    if r.get('release_date') is not None:
        require(date.fromisoformat(r['release_date']).year == r['release_year'], 'date/year mismatch')
    date.fromisoformat(r['verified_on'])
    required = {'source_id','title','release_year','synopsis','people','tags'}
    if r.get('release_date') is not None:
        required.add('release_date')
    require(isinstance(r['people'], list) and isinstance(r['tags'], list), 'expected people and tag arrays')
    require(r['tags'] and all(text(t) and t == t.strip() for t in r['tags']), 'invalid or missing tag')
    require(len(set(r['tags'])) == len(r['tags']), 'duplicate tag')
    credits = set()
    for p in r['people']:
        pid, role = p['source_person_id'], p['credit_role']
        if historical and pid is None:
            require(text(p['name']), 'empty historical credit')
            pid = (sid, role, p['name'].strip())
        require((isinstance(pid, tuple) and historical or source_id(pid)) and text(p['name']), 'missing person identity')
        require(role in ('director','actor') and (pid,role) not in credits, 'invalid or duplicate credit')
        require(names.setdefault(pid,p['name']) == p['name'], 'conflicting name for person ID')
        credits.add((pid,role))
        order = p.get('billing_order')
        require(order is None or (type(order) is int and 1 <= order <= 2147483647), 'invalid billing order')
    require(any(role == 'director' for _,role in credits), 'verified director required')
    score, votes = r.get('source_score'), r.get('vote_count')
    if score is not None or votes is not None or any(r.get(k) is not None for k in
            ('captured_at','capture_precision','capture_year','capture_date','capture_end')):
        require(type(votes) is int and 0 <= votes < 2**63, 'vote count required for snapshot')
        precision = r.get('capture_precision','instant')
        expected = {'instant':{'captured_at'},'date':{'capture_date'},'year':{'capture_year'},
                    'range':{'capture_date','capture_end'},'unknown':set()}
        supplied = {k for k in ('captured_at','capture_date','capture_end','capture_year') if r.get(k) is not None}
        require(expected.get(precision)==supplied, 'invalid capture precision')
        if precision == 'instant':
            timestamp(r['captured_at'])
        if precision == 'year':
            require(type(r['capture_year']) is int and 1<=r['capture_year']<=9999,'invalid capture year')
        if 'capture_date' in supplied:
            start=date.fromisoformat(r['capture_date'])
            require(start.isoformat()==r['capture_date'],'expected ISO date')
            if 'capture_end' in supplied:
                end=date.fromisoformat(r['capture_end'])
                require(end.isoformat()==r['capture_end'] and end>start,'invalid capture range')
        required.add('vote_count')
        if score is not None:
            value = Decimal(str(score))
            require(value.is_finite() and 0 <= value <= 10 and value == value.quantize(Decimal('.01'))
                    and votes > 0, 'invalid Douban score')
            required.add('source_score')
    require(isinstance(r['external_reviews'], list), 'expected external_reviews array')
    for review in r['external_reviews']:
        rid = review['source_review_id']
        if historical and rid is None:
            rid = (sid, review.get('author_name'), review.get('published_raw'), review['content'].strip())
        require((isinstance(rid, tuple) and historical or source_id(rid)) and rid not in reviews and text(review['content']), 'invalid or duplicate external review')
        reviews.add(rid)
        require('user_id' not in review and 'stars' not in review, 'external reviews cannot identify a local user or vote')
        if review.get('source_url') is not None:
            require(source_url(review['source_url']), 'invalid external review URL')
        if review.get('published_at') is not None:
            timestamp(review['published_at'])
        required.add('external_reviews')
    sources = r['field_sources']
    require(isinstance(sources, dict), 'field_sources object required')
    for field in sorted(required):
        require(source_url(sources.get(field)), f'missing public field source: {field}')
