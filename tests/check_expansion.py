"""Run local Chromium checks on the feature under its published slug."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check():
    slug = 'cinematrail'
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        (Path(tmp)/slug).symlink_to(ROOT/'dist', target_is_directory=True)
        browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH'))
        with ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=tmp)) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            for width in (320, 800, 1360):
                p = browser.new_page(viewport={'width': width, 'height': 900})
                p.set_default_timeout(6000)
                p.route('**/assets/tool-metrics.js', lambda r: r.fulfill(body='', content_type='text/javascript'))
                errors = []
                p.on('pageerror', lambda exc: errors.append(str(exc)))
                p.goto(f'http://127.0.0.1:{server.server_port}/{slug}/')
                p.locator('a[href="./box-office/"]').first.click()
                exercise(p)
                assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert not errors, errors
                if os.getenv('CAPTURE'):
                    p.screenshot(path=os.path.join(os.environ['CAPTURE'], f'{slug}-{width}.png'))
                if width == 320:
                    p.route('**/survey.json', lambda route: route.abort())
                    p.reload()
                    expect(p.locator('#error')).to_contain_text('Could not load')
                    expect(p.locator('#tear')).to_be_disabled()
                    expect(p.locator('#download')).to_be_visible()
                p.close()
            server.shutdown()
        browser.close()


def exercise(p):
    p.click('#tear')
    expect(p.locator('#verdict')).to_contain_text('$0.08 short')
    p.click('#indoor')
    p.click('#tear')
    expect(p.locator('#verdict')).to_contain_text('$0.10 left')
    p.fill('#cash','14.90')
    p.click('#tear')
    expect(p.locator('#verdict')).to_contain_text('Exact change')
    p.select_option('#season','2001/2002')
    expect(p.locator('#tear')).to_be_disabled()
    p.click('#attendance')
    expect(p.locator('#history')).to_contain_text('1,477,000')
    p.locator('#history button').last.click()
    p.reload()
    expect(p.locator('#verdict')).to_contain_text('$14.94')
    expect(p.locator('#evidence')).to_contain_text('3371')


if __name__ == '__main__':
    check()
