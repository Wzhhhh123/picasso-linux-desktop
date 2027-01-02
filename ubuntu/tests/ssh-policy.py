"""Exercise the installed helper with the actual ARM64 sshd -T in a disposable guest."""
import os
from pathlib import Path
import runpy
import sys
import uuid

if __name__ != "__main__" or os.geteuid() or not Path("/run/picasso-ssh-fixture").is_file():
    sys.exit("Run in the isolated test image only")
helper = runpy.run_path("/usr/local/sbin/picasso-wifi-ssh")
# Fail closed unless the test harness has mounted a temporary, empty /run.
fixture = Path("/run/picasso-sshd")
fixture.mkdir(mode=0o700, exist_ok=True)
policy = fixture / "input"
include = fixture / "wifi.conf"
os.umask(0o077)
profile_id = str(uuid.uuid4())
local = "192.168.69.12"
peer = "192.168.69.31"
gen = helper["generate"]
gen.__globals__.update(POLICY=policy, profile=lambda: profile_id)
original = helper["out"]
def output(*args):
    if args[0] == "ip":
        return '[{"flags":["UP"],"addr_info":[{"local":"192.168.69.12","prefixlen":24}]}]'
    return original(*args)

gen.__globals__["out"] = output
for name, value in (("missing", None), ("old-format", profile_id+" "+peer),
                    ("wrong-profile", str(uuid.uuid4())+" "+peer+" password"),
                    ("external", profile_id+" 203.0.113.1 key"), ("self",profile_id+" "+local+" key"),
                    ("broadcast",profile_id+" 192.168.69.255 password"), ("bad-mode",profile_id+" "+peer+" all"),
                    ("perms",profile_id+" "+peer+" password"), ("key",profile_id+" "+peer+" key"),
                    ("password",profile_id+" "+peer+" password")):
    if value is not None:
        policy.write_text(value+"\n")
        policy.chmod(0o644 if name == "perms" else 0o600)
    text = gen()
    if name in ("key","password"):
        assert f"AllowUsers root@{peer}\n" in text and f"ListenAddress {local}\n" in text
        assert ("PasswordAuthentication yes" in text) == (name == "password")
    else:
        assert not text, name
    include.write_text(text)
    helper["verify"](text)
    print("SSH-CHECK-PASS", name, flush=True)
include.write_text("")
helper["verify"]("")
print("SSH-MATRIX-PASS")
