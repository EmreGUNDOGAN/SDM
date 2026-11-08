import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
import requests
from browser_files import validate_file_url, prepare_transfer


class FileSafetyTests(unittest.TestCase):
    def test_private_address_rejected(self):
        with patch.dict('os.environ',{'SDM_ALLOW_LOCAL_TEST_URLS':'0'}), patch('socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',80))]):
            with self.assertRaises(ValueError):validate_file_url('http://example.com/file')

    def test_mixed_public_private_dns_rejected(self):
        with patch.dict('os.environ',{'SDM_ALLOW_LOCAL_TEST_URLS':'0'}), patch('socket.getaddrinfo',return_value=[(2,1,6,'',('8.8.8.8',80)),(2,1,6,'',('192.168.1.1',80))]):
            with self.assertRaises(ValueError):validate_file_url('https://example.com/file')

    def test_embedded_credentials_and_blob_rejected(self):
        for url in ['blob:https://example.com/id','file:///C:/test','https://user:pass@example.com/file']:
            with self.subTest(url=url),self.assertRaises(ValueError):validate_file_url(url)

    def test_browser_cookie_reaches_only_its_own_host(self):
        # A13: login file works with the browser's Cookie; a redirect to another host gets none.
        seen=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                seen.append((self.headers['Host'].split(':')[0],self.path,self.headers.get('Cookie')))
                if self.path=='/hop':
                    self.send_response(302);self.send_header('Location',f'http://localhost:{port}/file.bin')
                elif self.headers.get('Cookie')!='session=ok':self.send_response(403)
                else:
                    self.send_response(206);self.send_header('Content-Range','bytes 0-0/10')
                    self.send_header('Content-Type','application/octet-stream')
                self.send_header('Content-Length','0');self.end_headers()
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler);port=server.server_port
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with patch.dict('os.environ',{'SDM_ALLOW_LOCAL_TEST_URLS':'1','NO_PROXY':'*'}):
                result=prepare_transfer(f'http://127.0.0.1:{port}/file.bin','session=ok')
                self.assertEqual((result['filesize'],result['supports_ranges']),(10,True))
                with self.assertRaises(requests.HTTPError):
                    prepare_transfer(f'http://127.0.0.1:{port}/hop','session=ok')
        finally:
            server.shutdown();server.server_close()
        self.assertEqual(seen,[('127.0.0.1','/file.bin','session=ok'),('127.0.0.1','/hop','session=ok'),
                               ('localhost','/file.bin',None)])

    def test_public_address_accepted(self):
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('8.8.8.8',443))]):
            self.assertEqual(validate_file_url('https://example.com/file'),'https://example.com/file')
