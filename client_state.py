"""Personal recent-project/connection preferences; never part of a data export.

Only nonsecret connection fields are accepted. Passwords/passphrases/tokens/key
contents are not persisted. A key path is local metadata, not the private key.
Separate user profiles prevent mode/name choices replacing a collaborator's.
"""
from pathlib import Path
import json
from portable import atomic, now


class ClientState:
    PROFILE_FIELDS = {'id', 'name', 'host', 'username', 'endpoint', 'key_path', 'transport', 'connection_type', 'auth_method', 'ssh_port', 'http_port'}

    def __init__(self, path):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {'recent': [], 'last_project': None, 'reviewer': '', 'connections': []}

    def selected(self,path,title=None):
        # A highlighted selection is not a review opening and does not reorder
        # or timestamp the recent list. Remember it independently across relaunch.
        path=str(Path(path).resolve())
        if title and not any(entry['path']==path for entry in self.data['recent']):self.data['recent'].append({'path':path,'title':title})
        self.data['selected_project']=path;self.save()

    def opened(self, path, title):
        path = str(Path(path).resolve())
        recent = [p for p in self.data['recent'] if p['path'] != path]
        self.data['recent'] = [{'path': path, 'title': title, 'opened_at': now()}]+recent[:19]
        self.data['last_project'] = path;self.data['selected_project']=path
        self.save()

    def reviewer(self, name):
        if not isinstance(name, str) or len(name) > 200:
            raise ValueError('Invalid reviewer')
        if self.data.get('reviewer') != name:
            self.data['reviewer'] = name
            self.save()

    def connection(self, profile):
        if not isinstance(profile, dict) or set(profile)-self.PROFILE_FIELDS:
            raise ValueError('Connection profiles may contain nonsecret fields only; passwords are never saved')
        if any(not isinstance(value, str) or len(value) > 4096 or any(c in value for c in ('\0','\n','\r')) or 'PRIVATE KEY' in value for value in profile.values()):
            raise ValueError('Invalid connection profile')
        if not profile.get('id') or not profile.get('host') or not profile.get('username'):
            raise ValueError('Host and username are required')
        self.data['connections'] = [p for p in self.data['connections'] if p['id'] != profile['id']]+[dict(profile)]
        self.save()

    def remove_connection(self, identity):
        """Forget a personal shortcut only; retain recovery drafts and shared work."""
        if not any(p['id']==identity for p in self.data['connections']):raise ValueError('Saved connection not found')
        self.data['connections']=[p for p in self.data['connections'] if p['id']!=identity]
        self.data.get('remote_opened',{}).pop(identity,None)
        if self.data.get('selected_remote')==identity:self.data['selected_remote']=None
        self.save()

    def select_remote(self, identity):
        if identity is not None and not any(p['id']==identity for p in self.data['connections']):
            raise ValueError('Saved remote project not found')
        self.data['selected_remote']=identity;self.save()

    def opened_remote(self, identity):
        if not any(p['id']==identity for p in self.data['connections']):
            raise ValueError('Saved remote project not found')
        self.data.setdefault('remote_opened',{})[identity]=now()
        self.data['selected_remote']=identity;self.save()

    def save(self):
        atomic(self.path, self.data)
