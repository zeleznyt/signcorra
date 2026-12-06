"""Local desktop lifetime tied to browser connections, not background JS timers.

Each root tab holds one authenticated event stream. Frames do not count as tabs.
A tab close/pagehide closes its lease; broken sockets are detected by server pings.
The last lease starts a grace deadline. Refresh/reopen cancels that deadline
atomically, unless shutdown has already begun. Once stopping, new mutations are
rejected; the launcher waits for the workspace lock before creating a new service.
In-flight writes are never terminated. Native pickers/POSTs count as active work.
Shared remote annotation servers do not use this controller.
"""
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import re
import secrets
import threading
import time


class Stopping(RuntimeError):
    pass


class BrowserLifetime:
    def __init__(self, *, enabled=True, grace=.5, startup=60, clock=time.monotonic):
        self.enabled=enabled;self.grace=grace;self.startup=startup;self.clock=clock
        self.lock=threading.RLock();self.stop_event=threading.Event()
        self.connections={};self.busy=0;self.deadline=clock()+startup

    @staticmethod
    def identity(value):
        if not isinstance(value,str) or not re.fullmatch('[A-Za-z0-9_-]{1,120}',value):
            raise ValueError('Invalid browser session identity')
        return value

    def attach(self,tab,lease):
        self.identity(tab);self.identity(lease)
        with self.lock:
            if self.stop_event.is_set():raise Stopping('SignCorra is shutting down; reopen the launcher.')
            key=secrets.token_urlsafe(16)
            self.connections[key]=(tab,lease);self.deadline=None
            return key

    def connected(self,key):
        with self.lock:return key in self.connections and not self.stop_event.is_set()

    def detach(self,key):
        with self.lock:
            self.connections.pop(key,None)
            if not self.connections and self.deadline is None:self.deadline=self.clock()+self.grace

    def leave(self,tab,lease):
        self.identity(tab);self.identity(lease)
        with self.lock:
            for key,owner in list(self.connections.items()):
                if owner==(tab,lease):self.connections.pop(key)
            if not self.connections and self.deadline is None:self.deadline=self.clock()+self.grace

    def reserve_launch(self):
        with self.lock:
            if self.stop_event.is_set():raise Stopping('SignCorra is shutting down; retrying the launcher.')
            if not self.connections:self.deadline=self.clock()+self.startup

    @contextmanager
    def activity(self):
        with self.lock:
            if self.stop_event.is_set():raise Stopping('SignCorra is shutting down; reopen the launcher.')
            self.busy+=1
        try:yield
        finally:
            with self.lock:self.busy-=1

    def expired(self):
        with self.lock:
            due=self.enabled and not self.stop_event.is_set() and not self.connections and not self.busy and self.deadline is not None and self.clock()>=self.deadline
            if due:self.stop_event.set()
            return due

    def close_tab(self,tab):
        self.identity(tab)
        with self.lock:
            for key,owner in list(self.connections.items()):
                if owner[0]==tab:self.connections.pop(key)
            others=bool(self.connections)
            if not others:self.stop_event.set()
            return others

    def stop(self):
        with self.lock:self.stop_event.set()


class DesktopHTTPServer(ThreadingHTTPServer):
    # Closing the service drains request threads before releasing project locks.
    # SSE handlers wake promptly on stop_event; request sockets have a timeout.
    daemon_threads=False
    block_on_close=True
    allow_reuse_address=True

    def service_actions(self):
        if self.lifetime.expired():
            threading.Thread(target=self.shutdown,daemon=True).start()

    def shutdown(self):
        self.lifetime.stop()
        super().shutdown()

    def server_close(self):
        self.lifetime.stop()
        super().server_close()
