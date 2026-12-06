"""Deterministic deadlines plus a real event-stream disconnect and drained write."""
import http.client
import threading
import time
import unittest
from lifecycle import BrowserLifetime,Stopping
import test_desktop


class LifetimeTests(unittest.TestCase):
    def setUp(self):
        self.time=0
        self.life=BrowserLifetime(grace=15,startup=60,clock=lambda:self.time)

    def test_refresh_multiple_tabs_and_late_old_leave(self):
        old=self.life.attach('tab','old')
        other=self.life.attach('other','lease')
        self.life.leave('tab','old');self.time=100
        self.assertFalse(self.life.expired())
        self.life.detach(other);self.time=110
        self.assertFalse(self.life.expired())
        fresh=self.life.attach('tab','fresh')
        self.life.leave('tab','old');self.life.detach(old)
        self.assertTrue(self.life.connected(fresh))
        self.time=1000;self.assertFalse(self.life.expired())
        self.life.leave('tab','fresh');self.time=1016
        self.assertTrue(self.life.expired())
        with self.assertRaises(Stopping):self.life.reserve_launch()
        with self.assertRaises(Stopping):self.life.attach('tab','next')

    def test_busy_write_and_quick_launcher_reopen(self):
        self.time=61
        with self.life.activity():self.assertFalse(self.life.expired())
        self.life.reserve_launch();self.time=120
        self.assertFalse(self.life.expired())
        self.time=122;self.assertTrue(self.life.expired())
        with self.assertRaises(Stopping):
            with self.life.activity():pass

    def test_default_shutdown_grace_is_subsecond_and_drains_active_writes(self):
        clock=[0];life=BrowserLifetime(clock=lambda:clock[0])
        self.assertEqual(life.grace,.5)
        lease=life.attach('tab','lease');life.detach(lease);clock[0]=.6
        with life.activity():self.assertFalse(life.expired())
        self.assertTrue(life.expired())

    def test_explicit_close_does_not_stop_another_tab(self):
        self.life.attach('one','a');self.life.attach('two','b')
        self.assertTrue(self.life.close_tab('one'))
        self.assertFalse(self.life.stop_event.is_set())
        self.assertFalse(self.life.close_tab('two'))
        self.assertTrue(self.life.stop_event.is_set())


class StreamTests(unittest.TestCase):
    setUp=test_desktop.DesktopTests.setUp
    stop=test_desktop.DesktopTests.stop
    login=test_desktop.DesktopTests.login
    request=test_desktop.DesktopTests.request
    def test_presence_real_sse_newlines_and_last_tab_shutdown(self):
        self.login();self.server.lifetime.enabled=True;self.server.lifetime.grace=.2
        stream=http.client.HTTPConnection(*self.server.server_address,timeout=3)
        stream.request('GET','/api/presence?tab=one&lease=first',headers={'Cookie':self.cookie})
        response=stream.getresponse()
        self.assertEqual(response.status,200)
        self.assertEqual(response.fp.readline(),b'data: ready\n')
        self.assertEqual(response.fp.readline(),b'\n')
        self.assertEqual(self.request('/api/leave',{'tab':'one','lease':'first'})[0].status,200)
        response.close();stream.close()
        self.thread.join(timeout=3)
        self.assertFalse(self.thread.is_alive())

