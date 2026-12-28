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
    """The first actual page proved the full refresh budget unavailable."""


class Client:
    def __init__(self, token, limit):
        self.token=token
        self.limit=limit
        self.calls=0
        self.by_endpoint=Counter()
        self.remaining=None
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
                if response.headers.get('X-RateLimit-Limit')=='200':
                    self.remaining=int(response.headers['X-RateLimit-Remaining'])
                    if self.remaining < self.limit-self.calls+RESERVE:
                        raise WeeklyAllowance('Insufficient weekly allowance for a full pilot run. Keep previous complete capture.')
                return json.load(response)
        except HTTPError as e: raise ValueError(f'API returned HTTP {e.code}; keep previous complete capture') from None
    def pages(self, endpoint, params):
        cursor=None; seen=set(); rows=[]
        while True:
            body=self.get(endpoint,dict(params,per_page=PAGE_SIZE,**({'cursor':cursor} if cursor else {})))
            if not isinstance(body['data'],list): raise ValueError('Invalid page')
            rows.extend(body['data']); cursor=body.get('meta',{}).get('next_cursor')
            if not cursor:return rows
            if cursor in seen:raise ValueError('Repeated cursor')
            seen.add(cursor)

def pilot_metadata(client, geo, shows, archived=None):
    # Match the same circle as the listings. Limit title pages to venues with
    # screenings, even when those cinemas also programme films beyond this week.
    venue_ids=sorted({str(show['cinema_id']) for show in shows})
    cinema={str(x['id']):x for x in client.pages('cinemas',geo)}
    if not set(venue_ids).issubset(cinema):
        raise ValueError('Missing pilot cinema; keep previous complete capture')
    film={}
    # Archive titles are keyed by the provider's film ID. With very few
    # unseen IDs a direct lookup is cheaper than a full regional film list.
    if archived:
        required={str(fid) for show in shows for fid in show['film_ids']}
        missing=sorted(fid for fid in required if not archived.get(fid))
        if len(missing)<=3 and all(fid.isdecimal() for fid in missing):
            return cinema, {fid:archived[fid] for fid in required if archived.get(fid)}
    for i in range(0,len(venue_ids),PAGE_SIZE):
        params={'country':geo['country'],'cinema_id':','.join(venue_ids[i:i+PAGE_SIZE])}
        for x in client.pages('films',params):
            film[str(x['id'])]=x.get('title') or x.get('name')
    return cinema,film

def safe_url(s):
    if not isinstance(s,str):return None
    u=urlsplit(s)
    return s if u.scheme=='https' and u.hostname and not u.username and not u.password else None

def live_refresh(config):
    token=os.environ.get('SHOWTIMES_API_TOKEN')
    if not token: raise ValueError('SHOWTIMES_API_TOKEN is missing')
    client=Client(token, config['max_requests_per_refresh'])
    pilot=config['pilot']; tz=ZoneInfo('America/Toronto'); today=datetime.now(tz).date(); until=today+timedelta(days=config['days_ahead']-1)
    start=datetime.combine(today,datetime.min.time(),tzinfo=tz); end=datetime.combine(until+timedelta(days=1),datetime.min.time(),tzinfo=tz)
    geo={'country':'CA','latitude':pilot['latitude'],'longitude':pilot['longitude'],'radius_km':pilot['radius_km']}
    shows=client.pages('showtimes',dict(geo,**{'from':start.isoformat(),'to':end.isoformat()}))
    if not shows:raise ValueError('No pilot showtimes returned; no replacement')
    archived={}
    for p in sorted((OUT/'archive').glob('*.json'),reverse=True)[:14]:
        for x in json.loads(p.read_text())['titles']:
            if x.get('title'):archived.setdefault(str(x['id']),x['title'])
    cinema,film=pilot_metadata(client,geo,shows,archived)
    for fid,title in archived.items():
        if not film.get(fid):film[fid]=title
    result=[]; seen=set()
    for x in shows:
        sid=str(x['id']); vid=str(x['cinema_id']); starts=x['starts_at']; ids=[str(f) for f in x['film_ids']]
        if x.get('country','').upper() != 'CA':raise ValueError('Out-of-scope showtime')
        starts_dt=datetime.fromisoformat(starts).astimezone(tz)
        if not start <= starts_dt < end:continue
        starts=starts_dt.isoformat()
        if sid in seen:continue
        seen.add(sid)
        if vid not in cinema or not ids:raise ValueError('Missing cinema or film identifiers')
        for fid in ids:
            if not film.get(fid):
                if not fid.isdecimal():raise ValueError('Invalid film identifier')
                response=client.get('films/'+fid,{})
                v=response.get('data',response)
                if str(v.get('id'))!=fid:raise ValueError('Incorrect film ID')
                film[fid]=v.get('title') or v.get('name')
            if not film.get(fid):raise ValueError('No title for film')
        c=cinema[vid]; title=c.get('name') or c.get('title')
        if not title:raise ValueError('Missing cinema name')
        result.append({'id':sid,'cinemaId':vid,'cinema':title,'titles':[film[f] for f in ids],'startsAt':starts,
             'booking':safe_url(x.get('booking_link')) or safe_url(x.get('listing_page_link')) or safe_url(c.get('website')),
             'lastSeen':x.get('last_seen_at'),'audio':x.get('audio_languages') or [],'subtitles':x.get('subtitle_languages') or []})
    if not result:raise ValueError('No in-scope showtimes; no replacement')
    write(OUT/'live.json',{'source':'Showtimes API','pilot':pilot,'captured_at':datetime.now(timezone.utc).isoformat(),'from':today.isoformat(),'through':until.isoformat(),'requests':client.calls,'showtimes':sorted(result,key=lambda x:(x['startsAt'],x['cinema'],x['id']))})
    print('Live capture:',len(result),'screenings;',client.calls,'requests',dict(client.by_endpoint))

def refresh_if_due(config, now, force=False):
    """Prevent watchdog retries spending the first page every six hours."""
    status=OUT/'pilot-status.json'
    saved=json.loads((OUT/'live.json').read_text())
    captured=saved.get('captured_at')
    age=(now-datetime.fromisoformat(captured)).total_seconds()/3600 if captured else float('inf')
    if not force and not (age>=96 or (now.weekday() in (0,3) and age>=24)):
        return
    if status.exists():
        last=json.loads(status.read_text())
        if last.get('retry_after') and now<datetime.fromisoformat(last['retry_after']):
            raise WeeklyAllowance('Pilot paused until '+last['retry_after']+'. No live requests made.')
    try:
        live_refresh(config)
    except WeeklyAllowance:
        write(status,dict(state='insufficient_weekly_allowance',attempted_at=now.isoformat(),
                          retry_after=(now+timedelta(hours=24)).isoformat()))
        raise
    write(status,dict(state='complete',attempted_at=now.isoformat()))


def main():
    p=argparse.ArgumentParser(); p.add_argument('--live',action='store_true'); p.add_argument('--archive-only',action='store_true'); p.add_argument('--live-only',action='store_true'); p.add_argument('--scheduled-live',action='store_true'); args=p.parse_args(); config=json.loads(CONFIG.read_text())
    if args.scheduled_live:
        return refresh_if_due(config,datetime.now(timezone.utc),os.getenv('MANUAL_LIVE')=='true')
    if not args.live_only:archive_refresh(config['archive_start'],datetime.now(timezone.utc).date()-timedelta(days=1))
    if args.live or args.live_only:live_refresh(config)
if __name__=='__main__':main()
