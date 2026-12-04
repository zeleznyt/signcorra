"""Launcher regression: a second job must not touch the first owner's keys."""
import contextlib
import os
if os.name == 'nt':
    import unittest
    raise unittest.SkipTest('The private remote sshd launcher is POSIX-only')
import fcntl
import io
import json
from pathlib import Path
import signal
import tempfile
import unittest
from unittest.mock import patch
import remote


class RemoteTests(unittest.TestCase):
    def test_per_user_private_paths_are_distinct(self):
        config = Path('/example/config.json')
        first = remote.private_directory(config, 'service-private/{user}', 'reviewer01')
        second = remote.private_directory(config, 'service-private/{user}', 'reviewer02')
        self.assertNotEqual(first, second)
        self.assertEqual(first, Path('/example/service-private/reviewer01'))
        with self.assertRaises(ValueError):
            remote.private_directory(config, '{unsupported}', 'reviewer01')

    def test_duplicate_job_returns_before_private_directory_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bridge = root / 'bridge'
            bridge.mkdir()
            c = {'project': 'project.json', 'catalog': 'catalog.json', 'cache_dir': 'cache', 'decisions_dir': 'decisions',
                 'remote': {'bridge_dir': 'bridge', 'private_dir': 'must-not-touch', 'authorized_keys': 'keys'}}
            path = root / 'config.json'
            path.write_text(json.dumps(c))
            handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT)}
            try:
                with (bridge / 'server.lock').open('a') as held:
                    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    with patch.object(remote, 'prepare_private_directory', side_effect=AssertionError('private access before lock')), contextlib.redirect_stdout(io.StringIO()) as output:
                        remote.start(path)
                    self.assertIn('already running', output.getvalue())
                    self.assertFalse((root / 'must-not-touch').exists())
            finally:
                for sig, handler in handlers.items():
                    signal.signal(sig, handler)


if __name__ == '__main__':
    unittest.main()
