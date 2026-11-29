import unittest
from guarded_upstream_candidate import url_ok,API,CDN,RejectRedirect
class Test(unittest.TestCase):
    def test_only_exact_https(self):
        self.assertTrue(url_ok('https://'+CDN+'/c2c/download?fake=1',CDN))
        for u in ('http://'+CDN+'/c2c/download','https://'+CDN+'@invalid.test/x',
                  'https://'+CDN+'.invalid.test/x','https://'+CDN+'/file#fragment','https://'+CDN+':443/x'):
            self.assertFalse(url_ok(u,CDN))
        self.assertFalse(url_ok('https://'+CDN+'/x',API))
        self.assertIsNone(RejectRedirect().redirect_request())
