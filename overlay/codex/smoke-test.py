#!/usr/bin/python3
"""Offline integration test in a disposable project under the desktop user's Projects."""
import tempfile,os,shutil,subprocess as sp,hashlib
from pathlib import Path
if os.getuid()!=1000:raise SystemExit('Run as picasso')
p=Path.home()/'Projects'
with tempfile.TemporaryDirectory(prefix='.picasso-offline-test-',dir=p) as path:
    t=Path(path)
    (t/'hello.c').write_text('#include <stdio.h>\nint main(void){puts("Picasso native ARM64");return 0;}\n')
    (t/'中文测试.txt').write_text('桌面与 Codex 共享这个目录。\n')
    check="""set -eu
test "$(id -u)" -eq 1000
test -f hello.c
test -r 中文测试.txt
test ! -w /usr/local/bin
test -w .
git init -q
git add hello.c 中文测试.txt
git diff --cached --check
gcc -O2 -Wall -Werror hello.c -o hello
test "$(./hello)" = 'Picasso native ARM64'
python3 -c 'from pathlib import Path;assert Path("中文测试.txt").read_text().startswith("桌面")'
node -e 'if(!require("fs").readFileSync("中文测试.txt","utf8").includes("共享"))process.exit(1)'
rg -q 共享 中文测试.txt
codex --version
codex sandbox -- /usr/bin/python3 -c 'from pathlib import Path; assert Path("hello.c").read_text().startswith("#include"); print("sandbox read OK")'
codex sandbox -- /usr/bin/id
codex sandbox -- /bin/sh -c 'if test -w /usr/bin;then exit 2;fi; echo "system read-only OK"'
./hello >result.txt
git status --short |wc -l
"""
    sp.run(['/usr/local/bin/codex-shell','-c',check],cwd=t,check=True,timeout=60)
    assert (t/'result.txt').read_text()=='Picasso native ARM64\n'
    print('UID, shared project, Git, C, Python, Node, ripgrep, UTF-8 and Codex sandbox passed.')
print('Disposable directory removed:',not t.exists())
