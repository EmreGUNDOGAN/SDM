import unittest
from video_downloader import is_video_site

class VideoSiteTests(unittest.TestCase):
    def test_new_feed_sites_and_real_subdomains_are_video_pages(self):
        for url in ('https://www.reddit.com/r/test/comments/abc/','https://www.linkedin.com/feed/update/urn:li:activity:123/',
                    'https://x.com/user/status/123','https://m.youtube.com/watch?v=fixture'):
            self.assertTrue(is_video_site(url))
    def test_domain_strings_in_paths_or_host_suffixes_do_not_select_video_backend(self):
        for url in ('https://youtube.com.evil.invalid/file','https://evil.invalid/?youtube.com',
                    'https://notreddit.com/file','file:///x.com/user/status/123'):
            self.assertFalse(is_video_site(url))
    def test_canonical_feed_post_shapes_match_installed_native_extractors(self):
        from yt_dlp.extractor.twitter import TwitterIE
        from yt_dlp.extractor.instagram import InstagramIE
        from yt_dlp.extractor.reddit import RedditIE
        from yt_dlp.extractor.linkedin import LinkedInIE
        for extractor,url in ((TwitterIE,'https://x.com/user/status/2222222222222222222'),
            (InstagramIE,'https://www.instagram.com/reel/POST_B/'),
            (RedditIE,'https://www.reddit.com/r/test/comments/def456/'),
            (LinkedInIE,'https://www.linkedin.com/feed/update/urn:li:activity:2222222222222222222/')):
            self.assertTrue(extractor.suitable(url),extractor.__name__)
    def test_bridge_accepts_new_sites_but_preserves_host_and_protocol_boundary(self):
        from browser_bridge import validate_url
        for url in ('https://www.reddit.com/r/test/comments/abc/',
                    'https://www.linkedin.com/feed/update/urn:li:activity:123/'):
            self.assertEqual(validate_url(url),url)
        for url in ('https://reddit.com.evil.invalid/file','https://notlinkedin.com/file',
                    'https://evil.invalid/?reddit.com','file:///linkedin.com/file',
                    'https://127.0.0.1/reddit.com','https://user:synthetic@reddit.com/file'):
            with self.subTest(url=url),self.assertRaises(ValueError):validate_url(url)
if __name__=='__main__':unittest.main()
