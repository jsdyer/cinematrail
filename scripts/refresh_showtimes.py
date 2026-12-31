#!/usr/bin/env python3
"""Collect openly licensed past screenings and an explicitly permitted live pilot.
Never log the token or publish full upstream responses. All dates are cinema-local.
"""
import argparse, csv, gzip, hashlib, io, json, os, time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'web' / 'showtimes'
CONFIG = ROOT / 'showtimes-config.json'
ARCHIVE = 'https://api.showtimes-api.com/archive/showtimes/ca/'
API = 'https://api.showtimes-api.com/v5/'
PAGE_SIZE = 50  # Free plan maximum, also the maximum IDs per cinema_id filter.
RESERVE = 2
WEEKLY_LIMIT = 200
MAX_CAPTURE_REQUESTS = 85  # Two full captures leave 30 calls for rolling-week overlap.
OTTAWA = ZoneInfo('America/Toronto')

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    contents = json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True) + '\n'
    tmp = path.with_suffix('.tmp'); tmp.write_text(contents, encoding='utf8'); tmp.replace(path)

def archive_summary(raw, day):
    rows = list(csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf-8-sig'))))
    if not rows: raise ValueError('Empty archive')
    shows, films, venues, hours = {}, {}, {}, Counter()
    for r in rows:
        stamp = r['showing_at']
        if r['country'].lower() != 'ca' or stamp[:10] != day or stamp[10:11] != 'T':
            raise ValueError('Unexpected country/date')
        s, f, v = r['showtime_id'], r['film_id'], r['cinema_id']
        if not all((s,f,v,r['film_title'],r['cinema_name'])): raise ValueError('Incomplete archive row')
        venues.setdefault(v, {'id':v,'name':r['cinema_name'],'chain':r['chain'],'count':0})
        films.setdefault(f, {'id':f,'title':r['film_title'],'year':r['release_year'],'count':0})
        venue, start, billing = shows.setdefault(s, (v, stamp, {}))
        if (venue, start) != (v, stamp):
            raise ValueError('Conflicting venue or time for one screening')
        position = int(r.get('billing_position') or 0)
        if billing.setdefault(f, position) != position:
            raise ValueError('Conflicting film billing position')

    # A double bill has multiple film rows but one start. Two screens at the
    # same theatre may share a start time, so only deduplicate by showtime ID.
    groups = defaultdict(list)
    for v, stamp, billing in shows.values():
        local = datetime.fromisoformat(stamp).strftime('%H:%M')
        line_up = tuple(sorted(billing, key=billing.get))
        groups[v, line_up].append(local)
        hours[local[:2]] += 1
        venues[v]['count'] += 1
        for f in line_up:
            films[f]['count'] += 1
    programmes = [[v, list(ids), sorted(times)] for (v, ids), times in sorted(groups.items())]
    return {'date':day,'rows':len(rows),'screenings':len(shows),'filmScreenings':sum(f['count'] for f in films.values()),
            'cinemas':len(venues),'films':len(films),'programmes':programmes,
            'hourCounts':dict(hours),'venues':sorted(venues.values(),key=lambda x:(-x['count'],x['name'])),
            'titles':sorted(films.values(),key=lambda x:(-x['count'],x['title'])), 'sha256':hashlib.sha256(raw).hexdigest(), 'source':ARCHIVE+day+'.csv.gz'}

def download_day(day):
    dest = OUT / 'archive' / f'{day}.json'
    previous = json.loads(dest.read_text(encoding='utf8')) if dest.exists() else None
    if previous and previous.get('programmes'): return
    try:
        with urlopen(Request(ARCHIVE+day+'.csv.gz',headers={'User-Agent':'CoolCode Cinema Trail research'}),timeout=30) as response: raw=response.read(20_000_001)
        if len(raw)>20_000_000: raise ValueError('Archive file too large')
        summary = archive_summary(raw,day)
        if previous and previous['sha256'] != summary['sha256']:
            raise ValueError('Source archive changed during backfill; review before replacing')
        write(dest, summary); print('archive',day)
    except HTTPError as e:
        if e.code == 404: print('archive not available',day); return
        raise

def archive_refresh(start, end):
    days=[]; d=date.fromisoformat(start)
    while d <= end: days.append(d.isoformat()); d+=timedelta(days=1)
    with ThreadPoolExecutor(max_workers=3) as pool: list(pool.map(download_day,days))
    index=[]
    for p in sorted((OUT/'archive').glob('*.json')):
        x=json.loads(p.read_text()); index.append({k:x[k] for k in ('date','rows','screenings','filmScreenings','cinemas','films','sha256','source')})
    if not index: raise ValueError('No archive days available')
    write(OUT/'archive-index.json',{'source':'Showtimes API','license':'CC BY 4.0','days':index,'latest_date':index[-1]['date'],'checked_at':datetime.now(timezone.utc).isoformat()})

class WeeklyAllowance(ValueError):
    """Pause live work and keep the last complete Ottawa capture."""
    def __init__(self, message, *, evidence=None, retry_at=None,
                 state="insufficient_weekly_allowance"):
        super().__init__(message)
        self.evidence = evidence or {}
        self.retry_at = retry_at
        self.state = state


def count_header(headers, key):
    value = headers.get(key, '')
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 8:
        return int(value)
    return None


class Client:
    def __init__(self, token, limit):
        if type(limit) is not int or not 1 <= limit <= MAX_CAPTURE_REQUESTS:
            raise ValueError(f'Pilot budget must be between 1 and {MAX_CAPTURE_REQUESTS} requests')
        self.token=token
        self.limit=limit
        self.calls=0
        self.by_endpoint=Counter()
        self.remaining=None
        self.credit_at=None

    def allowance(self, headers, observed_at, *, throttled=False):
        # A per-second counter must never be mistaken for a weekly balance.
        self.remaining = self.credit_at = None
        if headers.get('X-RateLimit-Limit') != str(WEEKLY_LIMIT):
            return
        left = count_header(headers, 'X-RateLimit-Remaining')
        if left is None or left > WEEKLY_LIMIT:
            if throttled:
                return  # Preserve Retry-After even if the weekly count is unavailable.
            raise ValueError('Invalid weekly allowance. Keep previous complete capture.')
        self.remaining = left
        # Showtimes v5 gives seconds to one credit, not a full weekly reset.
        delay = count_header(headers, 'X-RateLimit-Reset')
        if delay is not None:
            self.credit_at = observed_at + timedelta(seconds=delay)

    def evidence(self):
        result = dict(requests=self.calls, by_endpoint=dict(self.by_endpoint),
                      weekly_limit=WEEKLY_LIMIT)
        if self.remaining is not None:
            result['weekly_remaining'] = self.remaining
        if self.credit_at:
            result['next_credit_at'] = self.credit_at.isoformat()
        return result

    def pause(self, message, retry_at=None):
        evidence = self.evidence()
        short = self.remaining is not None and self.remaining < self.limit-self.calls+RESERVE
        if short:
            evidence['required_remaining'] = self.limit - self.calls + RESERVE
            message += f" Weekly remaining {self.remaining}, needed {evidence['required_remaining']}."
        defer = [at for at in (retry_at, self.credit_at) if at is not None]
        raise WeeklyAllowance(message, evidence=evidence,
                              retry_at=max(defer) if defer else None,
                              state='insufficient_weekly_allowance' if short
                              else 'provider_rate_limited') from None

    def get(self, endpoint, params):
        if self.calls>=self.limit or (self.remaining is not None and self.remaining<=RESERVE): raise ValueError('Pilot request budget reached; keep previous complete capture')
        if self.calls: time.sleep(1.1)
        self.calls+=1
        self.by_endpoint[endpoint.split('/')[0]]+=1
        req=Request(API+endpoint+'?'+urlencode(params),headers={'Authorization':'Bearer '+self.token,'Accept':'application/json','User-Agent':'CoolCode Cinema Trail'})
        try:
            with urlopen(req,timeout=35) as response:
                # Use the first real page as the quota check. Do not spend most
                # of the remaining week on a capture that might never finish.
                self.allowance(response.headers, datetime.now(timezone.utc))
                if self.remaining is not None and self.remaining < self.limit-self.calls+RESERVE:
                    self.pause('Insufficient weekly allowance for a full pilot run. Keep previous complete capture.')
                return json.load(response)
        except HTTPError as e:
            if e.code == 429:
                at = datetime.now(timezone.utc)
                headers = e.headers or {}
                self.allowance(headers, at, throttled=True)
                delay = count_header(headers, 'Retry-After')
                self.pause('API returned HTTP 429. Keep previous complete capture.',
                           at + timedelta(seconds=delay) if delay is not None else None)
            raise ValueError(f'API returned HTTP {e.code}; keep previous complete capture') from None

    def pages(self, endpoint, params, *, required_ids=None):
        cursor = None
        seen, rows = set(), []
        expected = None
        missing = set(required_ids or ())
        while True:
            query = dict(params, per_page=PAGE_SIZE)
            if cursor:
                query['cursor'] = cursor
            body = self.get(endpoint, query)
            batch, meta = body.get('data'), body.get('meta')
            if not isinstance(batch, list) or not isinstance(meta, dict) or 'next_cursor' not in meta:
                raise ValueError('Incomplete page. Keep previous complete capture.')
            rows.extend(batch)
            total = meta.get('total_count')
            if total is not None:
                if type(total) is not int or total < 0 or (expected is not None and total != expected):
                    raise ValueError('Invalid or changed pagination total')
                expected = total
            # Cinema lookup may end once every venue used by the listings is known.
            # Both the screening list and the current film catalogue run to the end.
            if missing and endpoint == 'cinemas':
                missing.difference_update(str(row['id']) for row in batch
                                          if row.get('title') or row.get('name'))
                if not missing:
                    return rows
            cursor = meta['next_cursor']
            if cursor is None:
                if expected is not None and len({str(row['id']) for row in rows}) != expected:
                    raise ValueError('Incomplete result set. Keep previous complete capture.')
                return rows
            if not batch or not isinstance(cursor, str) or not cursor:
                raise ValueError('Invalid cursor or empty intermediate page')
            if cursor in seen:
                raise ValueError('Repeated cursor')
            seen.add(cursor)


def pilot_metadata(client, geo, shows):
    venue_ids = sorted({str(show['cinema_id']) for show in shows})
    cinema = {str(x['id']): x for x in client.pages('cinemas', geo, required_ids=venue_ids)}
    if not set(venue_ids).issubset(cinema):
        raise ValueError('Missing pilot cinema; keep previous complete capture')
    # Archived names are historical. Even known film IDs can receive corrections.
    film = {}
    for i in range(0, len(venue_ids), PAGE_SIZE):
        params = {'country': geo['country'], 'cinema_id': ','.join(venue_ids[i:i+PAGE_SIZE])}
        for row in client.pages('films', params):
            film[str(row['id'])] = row.get('title') or row.get('name')
    return cinema, film


def safe_url(s):
    if not isinstance(s,str):return None
    u=urlsplit(s)
    return s if u.scheme=='https' and u.hostname and not u.username and not u.password else None

def live_refresh(config):
    token=os.environ.get('SHOWTIMES_API_TOKEN')
    if not token: raise ValueError('SHOWTIMES_API_TOKEN is missing')
    client=Client(token, config['max_requests_per_refresh'])
    pilot=config['pilot']; tz=OTTAWA; today=datetime.now(tz).date(); until=today+timedelta(days=config['days_ahead']-1)
    start=datetime.combine(today,datetime.min.time(),tzinfo=tz); end=datetime.combine(until+timedelta(days=1),datetime.min.time(),tzinfo=tz)
    geo={'country':'CA','latitude':pilot['latitude'],'longitude':pilot['longitude'],'radius_km':pilot['radius_km']}
    shows=client.pages('showtimes',dict(geo,**{'from':start.isoformat(),'to':end.isoformat()}))
    # Discard boundary rows before they trigger otherwise unnecessary lookups.
    if any(x.get('country','').upper() != 'CA' for x in shows):
        raise ValueError('Out-of-scope showtime')
    shows = [x for x in shows if start <= datetime.fromisoformat(x['starts_at']).astimezone(tz) < end]
    if not shows:raise ValueError('No pilot showtimes returned; no replacement')
    cinema,film=pilot_metadata(client,geo,shows)
    result=[]; seen=set()
    for x in shows:
        sid=str(x['id']); vid=str(x['cinema_id']); starts=x['starts_at']; ids=[str(f) for f in x['film_ids']]
        starts=datetime.fromisoformat(starts).astimezone(tz).isoformat()
        if sid in seen:continue
        seen.add(sid)
        if vid not in cinema or not ids:raise ValueError('Missing cinema or film identifiers')
        for fid in ids:
            if not film.get(fid):
                if not fid.isdecimal():raise ValueError('Invalid film identifier')
                # Resolve an omitted film only by its exact ID. A retired ID
                # returns 404: abort instead of guessing a replacement title.
                response=client.get('films/'+fid,{})
                v=response.get('data',response)
                if str(v.get('id'))!=fid:raise ValueError('Incorrect film ID')
                film[fid]=v.get('title') or v.get('name')
            if not film.get(fid):raise ValueError('No title for film')
        c=cinema[vid]; title=c.get('name') or c.get('title')
        if not title:raise ValueError('Missing cinema name')
        result.append({'id':sid,'cinemaId':vid,'cinema':title,'filmIds':ids,'titles':[film[f] for f in ids],'startsAt':starts,
             'booking':safe_url(x.get('booking_link')) or safe_url(x.get('listing_page_link')) or safe_url(c.get('website')),
             'lastSeen':x.get('last_seen_at'),'audio':x.get('audio_languages') or [],'subtitles':x.get('subtitle_languages') or []})
    if not result:raise ValueError('No in-scope showtimes; no replacement')
    write(OUT/'live.json',{'source':'Showtimes API','pilot':pilot,'captured_at':datetime.now(timezone.utc).isoformat(),'from':today.isoformat(),'through':until.isoformat(),'requests':client.calls,'showtimes':sorted(result,key=lambda x:(x['startsAt'],x['cinema'],x['id']))})
    print('Live capture:',len(result),'screenings;',client.calls,'requests',dict(client.by_endpoint))
    return client.evidence()

def active_pause(now):
    """Read the earliest allowed retry without contacting the provider."""
    status = OUT / 'pilot-status.json'
    if status.exists():
        retry = json.loads(status.read_text()).get('retry_after')
        if retry:
            until = datetime.fromisoformat(retry)
            if now < until:
                return until
    return None


def live_due(now, captured):
    """Recover missed Wednesday/Sunday runs without repeating a successful slot."""
    if not captured:
        return True
    last = datetime.fromisoformat(captured)
    local = now.astimezone(OTTAWA)
    # The daily 18:41 UTC job lands at 13:41 or 14:41 in Ottawa.
    slot = local.replace(hour=13, minute=0, second=0, microsecond=0)
    while slot.weekday() not in (2, 6) or slot > local:
        slot -= timedelta(days=1)
    return last < slot and now - last >= timedelta(hours=48)


def refresh_if_due(config, now, force=False):
    """Prevent watchdog retries spending the first page every six hours."""
    status=OUT/'pilot-status.json'
    pause = active_pause(now)
    if pause:
        raise WeeklyAllowance(f'Pilot paused until {pause.isoformat()}. No live requests made.')
    saved=json.loads((OUT/'live.json').read_text()) if (OUT/'live.json').exists() else {}
    if not force and not live_due(now, saved.get('captured_at')):
        return
    try:
        evidence = live_refresh(config)
    except WeeklyAllowance as error:
        retry = now + timedelta(hours=24)
        if error.retry_at:
            retry = max(retry, error.retry_at + timedelta(seconds=5))
        write(status,dict(state=error.state,attempted_at=now.isoformat(),
                          retry_after=retry.isoformat(), **error.evidence))
        print('Earliest Ottawa pilot retry', retry.isoformat())
        raise
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        # A film merger or incomplete page may have already consumed most of
        # one run. Avoid repeating the entire query on every watchdog check.
        write(status, dict(state='incomplete_capture', attempted_at=now.isoformat(),
                           retry_after=(now + timedelta(hours=24)).isoformat()))
        raise
    write(status,dict(state='complete',attempted_at=now.isoformat(), **evidence))


def main():
    p=argparse.ArgumentParser(); p.add_argument('--live',action='store_true'); p.add_argument('--archive-only',action='store_true'); p.add_argument('--live-only',action='store_true'); p.add_argument('--scheduled-live',action='store_true'); args=p.parse_args(); config=json.loads(CONFIG.read_text())
    if args.scheduled_live:
        return refresh_if_due(config,datetime.now(timezone.utc),os.getenv('MANUAL_LIVE')=='true')
    if not args.live_only:archive_refresh(config['archive_start'],datetime.now(timezone.utc).date()-timedelta(days=1))
    if args.live or args.live_only:
        refresh_if_due(config,datetime.now(timezone.utc),force=True)
if __name__=='__main__':main()
