"""B3 real yt-dlp processors, local SponsorBlock HTTP and FFmpeg output."""
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlsplit

import yt_dlp

from file_tools import NO_WINDOW, tool_path
from media_postprocess import postprocessors
from utils import DEFAULT_SETTINGS, normalize_download_settings


class SettingsTests(unittest.TestCase):
    def test_defaults_are_opt_in_for_sponsorblock_and_keep_native_chapters(self):
        self.assertEqual(DEFAULT_SETTINGS['sponsorblock_mode'], 'off')
        self.assertIs(DEFAULT_SETTINGS['embed_chapters'], True)
        self.assertEqual([p['key'] for p in postprocessors({})], ['FFmpegMetadata'])
        self.assertEqual(postprocessors({'embed_chapters': False}), [])

    def test_validation_rejects_unknown_modes_and_non_boolean_values(self):
        for mode in (None, True, 'remove', [], {}):
            with self.subTest(mode=type(mode).__name__), self.assertRaises(ValueError):
                normalize_download_settings({'sponsorblock_mode': mode})
        for value in (None, 0, 'true', []):
            with self.subTest(value=type(value).__name__), self.assertRaises(ValueError):
                normalize_download_settings({'embed_chapters': value})
        self.assertEqual(normalize_download_settings({'other_owner': 'kept'})['other_owner'], 'kept')

    def test_native_order_fresh_chains_and_no_information_attachment(self):
        for mode in ('mark', 'cut'):
            settings = {'sponsorblock_mode': mode}
            before = copy.deepcopy(settings)
            result = postprocessors(settings)
            self.assertEqual(settings, before)
            self.assertEqual([p['key'] for p in result], ['SponsorBlock', 'ModifyChapters', 'FFmpegMetadata'])
            self.assertEqual(result[0]['when'], 'after_filter')
            self.assertEqual(result[1]['remove_sponsor_segments'], ['sponsor'] if mode == 'cut' else [])
            self.assertIs(result[2]['add_infojson'], False)
            self.assertIs(result[2]['add_metadata'], False)
            result[0]['categories'].append('intro')
            self.assertEqual(postprocessors(settings)[0]['categories'], ['sponsor'])


class RealProcessorsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.ffmpeg, cls.ffprobe = tool_path('ffmpeg'), tool_path('ffprobe')
        cls.source = cls.root / 'source.mp4'
        result = subprocess.run([cls.ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin',
            '-f', 'lavfi', '-i', 'color=c=blue:s=96x64:r=10', '-t', '8',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '10', '-sc_threshold', '0',
            '-pix_fmt', 'yuv420p', '-an', str(cls.source)],
            capture_output=True, timeout=30, creationflags=NO_WINDOW)
        if result.returncode:
            raise AssertionError('Local media fixture generation failed')

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.requests = []
        self.missing = False
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                owner.requests.append((self.path, dict(self.headers)))
                if owner.missing:
                    self.send_error(404)
                    return
                body = json.dumps([{'videoID': 'B3-fixture', 'segments': [
                    {'segment': [2, 4], 'category': 'sponsor', 'actionType': 'skip',
                     'videoDuration': 8, 'description': ''}]}]).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def process(self, mode, embed=True, extractor='Youtube'):
        output = self.root / (self.id().split('.')[-1] + '.mp4')
        output.write_bytes(self.source.read_bytes())
        options = dict(postprocessors=postprocessors({'sponsorblock_mode': mode, 'embed_chapters': embed}),
                       ffmpeg_location=str(Path(self.ffmpeg).parent), quiet=True, no_warnings=True,
                       cachedir=False, proxy='', socket_timeout=3)
        with yt_dlp.YoutubeDL(options) as ydl:
            # Only redirect the genuine native SponsorBlock API to this fixture.
            for processor in ydl._pps['after_filter']:
                processor._API_URL = f'http://127.0.0.1:{self.server.server_port}'
            info = dict(id='B3-fixture', title='B3 fixture', extractor_key=extractor,
                        duration=8, ext='mp4', filepath=str(output), vcodec='h264', acodec='none',
                        chapters=[dict(start_time=0, end_time=4, title='Opening'),
                                  dict(start_time=4, end_time=8, title='Main')])
            info = ydl.run_all_pps('after_filter', info)
            info = ydl.post_process(str(output), info)
        result = subprocess.run([self.ffprobe, '-v', 'error', '-show_chapters',
            '-show_format', '-show_streams', '-of', 'json', str(output)], capture_output=True,
            timeout=15, creationflags=NO_WINDOW)
        self.assertEqual(result.returncode, 0, 'Real chapter probe failed')
        return json.loads(result.stdout), output, info

    def test_off_preserves_real_chapter_titles_without_api_request(self):
        probe, output, _ = self.process('off')
        self.assertEqual([c['tags']['title'] for c in probe['chapters']], ['Opening', 'Main'])
        self.assertAlmostEqual(float(probe['format']['duration']), 8, delta=.2)
        self.assertEqual(self.requests, [])
        self.assertEqual(list(self.root.glob(output.stem + '*.info.json')), [])
        self.assertFalse(any(stream.get('codec_type') == 'attachment' for stream in probe.get('streams', [])))

    def test_mark_embeds_sponsor_chapter_and_preserves_duration(self):
        probe, _, _ = self.process('mark')
        self.assertTrue(any('Sponsor' in c['tags']['title'] for c in probe['chapters']))
        self.assertAlmostEqual(float(probe['format']['duration']), 8, delta=.2)
        self.assertEqual(len(self.requests), 1)
        query = parse_qs(urlsplit(self.requests[0][0]).query)
        self.assertEqual(json.loads(query['categories'][0]), ['sponsor'])
        self.assertNotIn('Cookie', self.requests[0][1])
        self.assertNotIn('Authorization', self.requests[0][1])

    def test_cut_removes_sponsor_time_and_retimes_embedded_chapters(self):
        probe, _, info = self.process('cut')
        self.assertAlmostEqual(float(probe['format']['duration']), 6, delta=.2)
        self.assertAlmostEqual(info['duration'], 6, delta=.2)
        self.assertEqual([c['tags']['title'] for c in probe['chapters']], ['Opening', 'Main'])
        self.assertAlmostEqual(float(probe['chapters'][1]['start_time']), 2, delta=.2)

    def test_missing_segments_keeps_native_chapters_and_media(self):
        self.missing = True
        probe, _, _ = self.process('mark')
        self.assertEqual([c['tags']['title'] for c in probe['chapters']], ['Opening', 'Main'])
        self.assertAlmostEqual(float(probe['format']['duration']), 8, delta=.2)
        self.assertEqual(len(self.requests), 1)

    def test_unsupported_site_never_queries_sponsorblock(self):
        probe, _, _ = self.process('mark', extractor='Generic')
        self.assertEqual([c['tags']['title'] for c in probe['chapters']], ['Opening', 'Main'])
        self.assertEqual(self.requests, [])

    def test_disabled_chapter_embedding_keeps_original_bytes(self):
        _, output, _ = self.process('off', embed=False)
        self.assertEqual(output.read_bytes(), self.source.read_bytes())
        self.assertEqual(self.requests, [])


if __name__ == '__main__':
    unittest.main()
