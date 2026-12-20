"""2.0.7: subtitle tracks are listed Turkish first, checked at the engine boundary, kept for a restart and embedded."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-subtitles-'))
import engine_contract as c  # noqa: E402
from database import DownloadDatabase  # noqa: E402
from media_adapter import MediaAdapter  # noqa: E402
from video_downloader import VideoDownloadTask, subtitle_options  # noqa: E402


class SubtitleTests(unittest.TestCase):
    def test_site_tracks_turkish_then_english_never_automatic_captions(self):
        info = {'subtitles': {'de': [{'ext': 'vtt', 'name': 'Deutsch'}], 'en-US': [{'ext': 'vtt'}], 'tr': [{'ext': 'vtt'}],
                              'live_chat': [{'ext': 'json'}], 'fr': [], '../x': [{'ext': 'vtt'}]},
                'automatic_captions': {'es': [{'ext': 'vtt'}]}}
        self.assertEqual(subtitle_options(info), [{'lang': 'tr', 'name': 'Türkçe'}, {'lang': 'en-US', 'name': 'English'},
                                                  {'lang': 'de', 'name': 'Deutsch'}])
        self.assertEqual(subtitle_options({}), [])
        many = {'subtitles': {f'x{i}': [{'ext': 'vtt'}] for i in range(12)}}
        self.assertEqual(len(subtitle_options(many)), 8)

    def test_player_files_get_stable_languages(self):
        """2.0.8: label or address names the language; unknown or repeated ones get sub<n>; bad addresses refused."""
        from stream_media import StreamValidationError, subtitle_tracks
        tracks = [{'url': 'https://cdn.example/s/tr.vtt', 'label': ''}, {'url': 'https://cdn.example/a.vtt', 'label': 'İngilizce'},
                  {'url': 'https://cdn.example/b.srt', 'label': 'Türkçe (SDH)'}, {'url': 'https://cdn.example/x.vtt', 'label': ''}]
        self.assertEqual([lang for lang, _, _ in subtitle_tracks(tracks)], ['tr', 'en', 'sub3', 'sub4'])
        self.assertEqual(subtitle_tracks(tracks), subtitle_tracks(tracks))
        self.assertEqual(subtitle_tracks(None), [])
        for bad in ([{'url': 'ftp://cdn.example/a.vtt'}], [{'url': 'https://cdn.example/a.vtt', 'label': 5}], {}):
            with self.assertRaises(StreamValidationError):
                subtitle_tracks(bad)

    def test_player_tracks_used_when_manifest_subtitles_are_unusable(self):
        from stream_media import add_subtitle_tracks, subtitle_tracks
        info = {'subtitles': {'live_chat': [{'ext': 'json'}], 'empty': []}}
        tracks = subtitle_tracks([{'url': 'https://cdn.example/s/tr.vtt', 'label': 'Türkçe'}])
        add_subtitle_tracks(info, tracks)
        self.assertEqual(subtitle_options(info), [{'lang': 'tr', 'name': 'Türkçe'}])

    def test_engine_keeps_valid_languages_and_refuses_the_rest(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(DownloadDatabase, '_instance', None):
            db = DownloadDatabase(Path(folder) / 'fixture.db')
            media = MediaAdapter(db)
            try:
                reply = media.submit(c.AddMedia(url='https://www.youtube.com/watch?v=x', folder=folder, subtitles=('tr', 'en')))
                self.assertTrue(reply.ok, reply)
                self.assertEqual(json.loads(db.get_download(reply.download_id)['options_json'])['subtitles'], ['tr', 'en'])
                task = media._task(media.records[reply.download_id])
                self.assertEqual(task.subtitles, ['tr', 'en'])
                for bad in (dict(subtitles=('../tr',)), dict(subtitles=['tr']), dict(subtitles=tuple('abcdefghi')),
                            dict(subtitles=('tr',), audio_codec='mp3', audio_bitrate=192)):
                    reply = media.submit(c.AddMedia(url='https://www.youtube.com/watch?v=y', folder=folder, **bad))
                    self.assertFalse(reply.ok, bad)
            finally:
                media.close()

    def test_task_embeds_only_for_whole_videos(self):
        seen = []

        class FakeYDL:
            def __init__(self, options):
                seen.append(options)
                raise RuntimeError('stop')

        with tempfile.TemporaryDirectory() as folder, patch('video_downloader.yt_dlp.YoutubeDL', FakeYDL):
            for kwargs in (dict(subtitles=('tr',)), dict(subtitles=('tr',), quality='Yalnızca Ses (MP3)',
                           audio={'codec': 'mp3', 'bitrate': 192}), dict()):
                VideoDownloadTask(1, 'https://www.youtube.com/watch?v=x', folder, **kwargs)._run()
        video, audio, plain = seen
        self.assertEqual((video['writesubtitles'], video['subtitleslangs']), (True, ['tr']))
        self.assertIn({'key': 'FFmpegEmbedSubtitle'}, video['postprocessors'])
        for options in (audio, plain):
            self.assertFalse(options['writesubtitles'])
            self.assertNotIn({'key': 'FFmpegEmbedSubtitle'}, options['postprocessors'])


if __name__ == '__main__':
    unittest.main()
