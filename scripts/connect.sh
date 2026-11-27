#!/usr/bin/env bash
# Linux, macOS or WSL. Use your own frontend login and local key/SSH agent.
# Connection metadata is shared; no access to a service owner's home is needed.
set -euo pipefail
if (( $# < 2 || $# > 4 )); then
    echo 'Usage: bash connect.sh FRONTEND_USER@FRONTEND /shared/bridge/connection.json [KEY_PATH] [LOCAL_PORT]' >&2
    exit 2
fi
frontend="$1"; endpoint="$2"; key="${3:-}"; local_port="${4:-8787}"
[[ "$frontend" =~ ^[a-zA-Z0-9_-]+@[a-zA-Z0-9.-]+$ && "$endpoint" =~ ^/[a-zA-Z0-9_./-]+$ ]] || exit 2
[[ "$local_port" =~ ^[0-9]+$ ]] && (( local_port >= 1024 && local_port <= 65535 )) || exit 2
identity=()
[[ -z "$key" ]] || identity=(-i "$key" -o IdentitiesOnly=yes)
metadata="$(ssh "${identity[@]}" "$frontend" "cat -- '$endpoint'")"
values="$(python3 -c 'import json,re,sys
c=json.loads(sys.argv[1])
for key in ("host","service_user"):
 if not re.fullmatch(r"[a-zA-Z0-9_.-]+",c[key]): raise SystemExit("Invalid endpoint")
for key in ("http_port","ssh_port"):
 if not isinstance(c[key],int) or not 1024<=c[key]<=65535: raise SystemExit("Invalid port")
for key in ("host","service_user","http_port","ssh_port","host_key_fingerprint"): print(c[key])' "$metadata")"
settings=()
while IFS= read -r value; do settings+=("$value"); done <<< "$values"
# Hostnames/ports are recycled by allocated jobs; host keys belong to a
# project/service owner. Keep trust stable across nodes and distinct per owner.
# The frontend SSH connection is still checked under its ordinary hostname.
host_alias=$(python3 - "$frontend" "$endpoint" "${settings[1]}" <<'PYALIAS'
import hashlib,sys
print('signcorra-'+hashlib.sha256('\n'.join(sys.argv[1:]).encode('utf-8')).hexdigest())
PYALIAS
)
echo "Private SSH identity: $host_alias (service owner ${settings[1]})"
echo "Verify the private server fingerprint: ${settings[4]}"
echo "Connecting… Complete any SSH prompts. Waiting for the app readiness check."
# SSH's LocalCommand runs synchronously before its forwarding loop. Start a
# bounded background probe, so the loop can run and serve the readiness request.
# The encoded payload has no shell/SSH token interpolation from endpoint data.
probe=$(python3 - "$local_port" <<'PYPROBE'
import base64,sys
code = """import json,time,urllib.request
url='http://127.0.0.1:PORT/'
deadline=time.monotonic()+45
while time.monotonic()<deadline:
 try:
  with urllib.request.urlopen(url+'readyz',timeout=1) as response:
   ready=json.load(response).get('ready') is True
  if ready:
   print('Connected. Open '+url+' in your browser. Keep this terminal open.',flush=True)
   break
 except Exception:
  pass
 time.sleep(.25)
else:
 print('SSH connected, but the app readiness check timed out. Check the server job and try the browser URL '+url,flush=True)
""".replace('PORT',sys.argv[1])
print(base64.b64encode(code.encode()).decode())
PYPROBE
)
local_command="python3 -u -c \"import base64;exec(base64.b64decode('$probe'))\" &"
exec ssh "${identity[@]}" -N -T -J "$frontend" -p "${settings[3]}" \
    -o "HostKeyAlias=$host_alias" -o PermitLocalCommand=yes -o "LocalCommand=$local_command" \
    -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
    -L "127.0.0.1:$local_port:127.0.0.1:${settings[2]}" "${settings[1]}@${settings[0]}"
