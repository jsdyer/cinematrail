import csv,gzip,io,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from refresh_showtimes import archive_summary,safe_url
class Showtimes(unittest.TestCase):
 def test_double_feature(self):
  buf=io.StringIO(); fields=['country','showing_at','showtime_id','film_id','cinema_id','film_title','cinema_name','chain','release_year']; w=csv.writer(buf); w.writerow(fields)
  for f,t in [('1','First'),('2','Second'),('1','First')]:w.writerow(['ca','2026-12-08T12:00:00','a',f,'c',t,'Cinema','Independent','2026'])
  s=archive_summary(gzip.compress(buf.getvalue().encode()),'2026-12-08')
  self.assertEqual((s['rows'],s['screenings'],s['filmScreenings'],s['cinemas']),(3,1,2,1))
 def test_archive(self):
  root=ROOT/'web/showtimes'; index=json.loads((root/'archive-index.json').read_text())
  self.assertGreater(len(index['days']),0)
  for x in index['days']:
   y=json.loads((root/'archive'/(x['date']+'.json')).read_text())
   self.assertEqual(sum(y['hourCounts'].values()),x['screenings'])
   self.assertEqual(sum(r['count'] for r in y['titles']),x['filmScreenings'])
   self.assertEqual(sum(r['count'] for r in y['venues']),x['screenings'])
 def test_link(self):
  self.assertIsNone(safe_url('javascript:alert(1)'));self.assertIsNone(safe_url('https://user:password@example.com/'));self.assertEqual(safe_url('https://example.com/'),'https://example.com/')
