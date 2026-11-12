"""PCM provenance and nonblocking native invocation; no audible user-device playback."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave
import winsound
import sounds
from utils import DEFAULT_SETTINGS,normalize_download_settings

class SoundTests(unittest.TestCase):
    def test_assets_are_original_pcm_with_pinned_sha(self):
        root=Path(__file__).parent/'assets/sounds'
        record=json.loads((root/'SOURCE.json').read_text(encoding='utf-8'))
        self.assertEqual(record['commit'],'60898a726f38172559aa29836fb7940e81176eab')
        self.assertEqual({row['name'] for row in record['files']},set(sounds.SOUNDS.values()))
        for row in record['files']:
            path=root/row['name'];body=path.read_bytes()
            self.assertEqual(len(body),row['bytes'])
            self.assertEqual(hashlib.sha256(body).hexdigest(),row['sha256'])
            with wave.open(str(path),'rb') as audio:
                self.assertEqual(audio.getcomptype(),'NONE')
                self.assertGreater(audio.getnframes()/audio.getframerate(),.1)

    def test_off_is_silent_and_three_cues_use_async_without_system_fallback(self):
        with patch.object(winsound,'PlaySound') as play:
            self.assertFalse(sounds.play_completion(DEFAULT_SETTINGS));play.assert_not_called()
            for name,filename in sounds.SOUNDS.items():
                self.assertTrue(sounds.play_completion(dict(completion_sound=True,completion_sound_name=name)))
                path,flags=play.call_args.args
                self.assertEqual(Path(path).name,filename)
                self.assertTrue(flags & winsound.SND_ASYNC)
                self.assertTrue(flags & winsound.SND_NODEFAULT)
                self.assertTrue(flags & winsound.SND_NOSTOP)

    def test_bad_or_missing_cue_and_audio_device_failure_are_safe(self):
        with patch.object(winsound,'PlaySound') as play:
            self.assertFalse(sounds.play_completion(dict(completion_sound=True,completion_sound_name='../private')))
            with patch('sounds.Path.is_file',return_value=False):
                self.assertFalse(sounds.play_completion(dict(completion_sound=True)))
            play.assert_not_called()
            play.side_effect=RuntimeError('synthetic device busy')
            self.assertFalse(sounds.play_completion(dict(completion_sound=True)))
        for value in ('../private',None,[],False):
            with self.assertRaises(ValueError):normalize_download_settings(dict(completion_sound_name=value))

    def test_completion_cue_is_independent_of_popup(self):
        from ui.row_link import RowLink
        owner=SimpleNamespace(settings=dict(completion_sound=True,notifications_enabled=False,completion_popup=False),
                              db=SimpleNamespace(get_download=lambda did:{}),
                              blackbox=SimpleNamespace(finished=lambda event:False))  # 2.0.5: not a Kara kutu download
        event=SimpleNamespace(env=SimpleNamespace(download_id=1),path='fixture.bin')
        with patch.object(winsound,'PlaySound') as play:
            RowLink.on_finished(owner,event)
            play.assert_called_once()

if __name__=='__main__':unittest.main()
