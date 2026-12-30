"""Visit a project-path build in Chromium with no network dependencies."""
import os
import shutil
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import Error, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def capture(page, path):
    """Retry only the transient compositor failure seen on headless Chromium."""
    for attempt in range(3):
        try:
            page.screenshot(path=str(path), full_page=attempt < 2, animations="disabled")
            return
        except Error as error:
            if "Page.captureScreenshot" not in str(error) or "Unable to capture screenshot" not in str(error) or attempt == 2:
                raise
            page.wait_for_timeout(250 * (attempt + 1))


def main():
    checks = ROOT/'browser-checks'
    checks.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as root:
        shutil.copytree(ROOT/'dist', Path(root)/'cinematrail')
        handler = partial(Quiet, directory=root)
        with ThreadingHTTPServer(('127.0.0.1', 0), handler) as http:
            threading.Thread(target=http.serve_forever, daemon=True).start()
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH'))
                url = f'http://127.0.0.1:{http.server_port}/cinematrail/'
                for w in (1280, 768, 390, 320):
                    p = browser.new_page(viewport={'width':w,'height':900})
                    p.set_default_timeout(7000)
                    p.route('**/assets/tool-metrics.js', lambda r:r.fulfill(body='',content_type='text/javascript'))
                    errors = []
                    p.on('pageerror',lambda e: errors.append(str(e)))
                    p.goto(url)
                    p.wait_for_selector('#left h3')
                    assert p.inner_text('#left h3') == 'Twilight Drive-In'
                    assert p.inner_text('#left .badge') == 'Former cinema'
                    assert p.locator('#left .schedule').count() == 0
                    assert p.inner_text('#right h3') == 'Starlight Drive-In'
                    assert p.get_attribute('#right .schedule', 'href') == 'https://www.starlightdrivein.ca/index.html'
                    assert p.locator('#a').bounding_box()['y'] < 650
                    assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    capture(p, checks/f'trail-{w}.png')
                    p.get_by_role('button',name='Nova Scotia').click()
                    assert '2017' in p.inner_text('#left')
                    assert '1999' in p.inner_text('#right')
                    p.select_option('#b','oxford')
                    assert p.inner_text('#left h3') == 'Valley Drive-In'
                    p.select_option('#a', 'beaubien')
                    assert '1937' in p.inner_text('#caption')
                    p.click('#bookmark')
                    p.wait_for_selector('#left h3')
                    p.reload()
                    p.wait_for_selector('#left h3')
                    assert p.inner_text('#left h3') == 'Cinéma Beaubien'
                    assert p.inner_text('#right h3') == 'Oxford Theatre'
                    p.select_option('#status','former')
                    assert p.locator('#list .row').count() >= 2
                    p.select_option('#province', 'NS')
                    assert 'Oxford' in p.inner_text('#list')
                    p.select_option('#kind', 'Drive-in')
                    assert 'No matches' in p.inner_text('#count')
                    p.click('#reset')
                    p.fill('#search', 'Montreal')
                    assert 'Beaubien' in p.inner_text('#list')
                    p.fill('#search','<img src=x onerror="bad()">')
                    assert 'No matches' in p.inner_text('#count') and p.locator('img').count() == 0
                    p.fill('#search','1912')
                    p.get_by_role('button',name='Show Revue Cinema in slot B').click()
                    assert p.inner_text('#right h3') == 'Revue Cinema'
                    assert '1912' not in p.get_attribute('#bookmark', 'href')
                    p.select_option('#a', 'barber')
                    assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    p.goto(url+'?a=missing&b=rio')
                    p.locator('#warning').wait_for()
                    p.emulate_media(media='print')
                    assert p.locator('#left').is_visible() and not p.locator('#trail').is_visible()
                    p.emulate_media(media='screen')
                    p.goto(url+'showtimes/#trends?date=2026-12-21&cinema=1003806')
                    p.wait_for_selector('#past .cinema')
                    assert '72 screenings' in p.inner_text('#archive-count')
                    assert 'Langley' in p.inner_text('#past') and '6:50 pm' in p.inner_text('#past')
                    p.click('#clear')
                    p.fill('#archive-search', 'Halifax')
                    assert '74 screenings' in p.inner_text('#archive-count')
                    assert '6:30 pm' in p.inner_text('#past')
                    assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    expired=dict(captured_at='2024-05-01T07:00:00Z',through='2024-05-07',
                                 showtimes=[{'startsAt':'2024-05-02T12:00:00-04:00'}])
                    expired['from']='2024-05-01'
                    p.route('**/showtimes/live.json', lambda r:r.fulfill(json=expired))
                    p.route('**/showtimes/pilot-status.json', lambda r:r.fulfill(json={
                        'state':'insufficient_weekly_allowance','attempted_at':'2024-05-08T08:00:00Z',
                        'retry_after':'2099-05-09T08:00:00Z'}))
                    p.click('#now-tab')
                    p.wait_for_function("document.getElementById('live-status').textContent.includes('next check')")
                    assert '2024-05-07' in p.inner_text('#live-status')
                    assert p.locator('.live-filters').is_hidden()
                    assert 'unavailable' in p.inner_text('#live-count')
                    assert not p.locator('#listings .listing').count()
                    assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    p.click('#archive-tab')
                    assert p.input_value('#archive-search') == 'Halifax'
                    p.unroute('**/showtimes/live.json')
                    p.route('**/showtimes/live.json',lambda r:r.fulfill(json={
                        'captured_at':'2099-05-01T07:00:00Z','from':'2099-05-01','through':'2099-05-07',
                        'showtimes':[{'startsAt':'2099-05-03T21:00:00-04:00','cinemaId':'7',
                                      'cinema':'Sample cinema','titles':['Example']}]}))
                    p.reload()
                    p.click('#now-tab')
                    p.wait_for_selector('#listings .listing')
                    assert p.locator('.live-filters').is_visible()
                    assert 'Example' in p.inner_text('#listings')
                    p.fill('#live-search','different title')
                    assert 'No upcoming matches' in p.inner_text('#listings')
                    assert not errors, errors
                    p.close()
                    print('Browser verified at width',w)
                fallback = browser.new_page(java_script_enabled=False)
                fallback.goto(url)
                fallback.click('#directory summary')
                assert fallback.locator('#directory a').count() >= 30
                fallback.close()
                browser.close()
            http.shutdown()


if __name__ == '__main__':
    main()
