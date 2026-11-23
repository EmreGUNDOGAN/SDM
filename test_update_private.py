"""2.0.6: releases from the shared private repository with the user's key; the public one without."""
import unittest
from unittest.mock import MagicMock

import updater
from updater import KEY_ERROR, PRIVATE_API, GitHubUpdater, UpdateError


def release(tag, version, draft=False, prerelease=False, api=PRIVATE_API):
    name = f'SDM-Setup-{version}.exe'
    return {'tag_name': tag, 'draft': draft, 'prerelease': prerelease, 'body': f'notes {version}',
            'assets': [{'id': 7, 'name': name, 'size': 10, 'digest': 'sha256:' + 'a' * 64,
                        'url': f'{api}/releases/assets/7'}]}


def answer(payload, status=200, headers=None):
    r = MagicMock(status_code=status, headers=headers or {})
    r.json.return_value = payload
    r.__enter__.return_value = r
    return r


class PrivateUpdateTests(unittest.TestCase):
    def setUp(self):
        self.old = updater.VERSION
        updater.VERSION = '2.0.6'

    def tearDown(self):
        updater.VERSION = self.old

    def test_key_picks_newest_stable_sdm_release_among_other_apps(self):
        session = MagicMock()
        session.get.return_value = answer([release('vault-v9.9.9', '9.9.9'), release('sdm-v2.0.8', '2.0.8', draft=True),
                                           release('sdm-v2.0.7', '2.0.7'), release('sdm-v2.0.9', '2.0.9', prerelease=True),
                                           release('hud-v1.2.0', '1.2.0')])
        found = GitHubUpdater('key', session=session).check()
        self.assertEqual((found['version'], found['asset']['name'], found['notes']),
                         ('v2.0.7', 'SDM-Setup-2.0.7.exe', 'notes 2.0.7'))
        self.assertTrue(session.get.call_args.args[0].startswith(PRIVATE_API + '/releases'))

    def test_key_with_nothing_newer_is_up_to_date(self):
        session = MagicMock()
        session.get.return_value = answer([release('sdm-v2.0.6', '2.0.6'), release('hud-v3.0.0', '3.0.0')])
        self.assertIsNone(GitHubUpdater('key', session=session).check())

    def test_wrong_key_gives_the_fixed_message(self):
        session = MagicMock()
        session.get.return_value = answer({}, status=401)
        with self.assertRaises(UpdateError) as caught:
            GitHubUpdater('bad', session=session).check()
        self.assertEqual(str(caught.exception), KEY_ERROR)
        self.assertEqual(GitHubUpdater('bad', session=session).key_days(), (False, None))

    def test_key_days_reads_the_expiry_header(self):
        session = MagicMock()
        session.get.return_value = answer([], headers={'github-authentication-token-expiration': '2999-01-01 00:00:00 UTC'})
        ok, days = GitHubUpdater('key', session=session).key_days()
        self.assertTrue(ok and days > 300)
        session.get.return_value = answer([])
        self.assertEqual(GitHubUpdater('key', session=session).key_days(), (True, None))  # a key that never ends

    def test_key_with_spaces_is_refused_before_saving(self):
        with self.assertRaises(UpdateError):
            updater.save_token('github_pat_ab cd')


if __name__ == '__main__':
    unittest.main()
