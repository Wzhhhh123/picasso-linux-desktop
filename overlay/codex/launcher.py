#!/usr/bin/python3
"""Run the upstream arm64 Ubuntu build as the local GNOME user."""
import os, pwd, sys, re
from urllib.parse import unquote
from pathlib import Path

uid = os.getuid()
account = pwd.getpwuid(uid)
if uid != 1000 or os.geteuid() != uid or account.pw_name != 'picasso':
    sys.exit('请用 picasso 账户启动 Codex，无需 sudo。')
os.umask(0o077)
home = Path(account.pw_dir)
runtime = Path('/run/user') / str(uid)
root = Path('/opt/picasso/ubuntu')
if not (root / 'usr/lib/chatgpt/ChatGPT').is_file():
    sys.exit('找不到 Codex 桌面程序。')
data = home / '.local/share/picasso-codex/home'
data.mkdir(mode=0o700, parents=True, exist_ok=True)
if data.is_symlink() or data.stat().st_uid != uid:
    sys.exit('Codex 用户文件夹权限异常。')
data.chmod(0o700)
mode = Path(sys.argv[0]).name
cli = mode == 'codex'
shell = mode == 'codex-shell'
argv = sys.argv[1:]
if not cli and not shell:
    if len(argv) > 1 or (argv and (not argv[0].startswith('codex:') or '\n' in argv[0])):
        sys.exit('只接受 codex: 链接。')
    if not (runtime / 'wayland-0').is_socket():
        sys.exit('请在手机的 GNOME 桌面启动 Codex。')
env = dict(PATH='/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin', HOME=str(home),
           USER=account.pw_name, LOGNAME=account.pw_name, SHELL='/bin/bash',
           LANG='zh_CN.UTF-8', LANGUAGE='zh_CN:zh', TZ='Asia/Shanghai',
           XDG_RUNTIME_DIR=str(runtime), XDG_SESSION_TYPE='wayland',
           XDG_CURRENT_DESKTOP='GNOME', XDG_SESSION_DESKTOP='gnome',
           WAYLAND_DISPLAY='wayland-0', GTK_USE_PORTAL='1',
           XDG_DATA_DIRS='/usr/local/share:/usr/share',
           TERM=os.environ.get('TERM','xterm-256color'))
for var in ('COLORTERM','XDG_ACTIVATION_TOKEN','DESKTOP_STARTUP_ID',
            'https_proxy','http_proxy','no_proxy','HTTPS_PROXY','HTTP_PROXY','NO_PROXY'):
    if var in os.environ: env[var]=os.environ[var]
args=['/usr/bin/bwrap','--unshare-user','--unshare-pid','--unshare-ipc',
      '--cap-drop','ALL','--ro-bind',str(root),'/','--proc','/proc',
      '--dev','/dev','--perms','1777','--tmpfs','/dev/shm',
      '--tmpfs','/run',
      '--perms','0700','--dir',str(runtime),'--ro-bind','/etc/resolv.conf','/etc/resolv.conf',
      '--ro-bind','/etc/hosts','/etc/hosts','--ro-bind','/etc/machine-id','/etc/machine-id',
      '--bind',str(data),str(home)]
for sub in ('Projects','Documents','Downloads'):
    d=home / sub
    d.mkdir(mode=0o700,exist_ok=True)
    if not d.is_dir() or d.is_symlink() or d.stat().st_uid!=uid:
        sys.exit('请检查目录 ' + str(d))
    (data / sub).mkdir(mode=0o700, exist_ok=True)
    args+=['--bind',str(d),str(d)]
# Keep the working directory when called from a shared project or terminal.
cwd=Path.cwd()
if not any(cwd.is_relative_to(home / name) for name in ('Projects','Documents','Downloads')):
    if cli and cwd!=home:
        sys.exit('请先进入 ~/Projects、~/Documents 或 ~/Downloads 里的项目。')
    cwd=home / 'Projects'
for sock in (runtime / 'wayland-0',runtime / 'pulse/native',Path('/run/dbus/system_bus_socket')):
    if sock.is_socket(): args+=['--ro-bind',str(sock),str(sock)]
bus=os.environ.get('DBUS_SESSION_BUS_ADDRESS','')
m=re.match('unix:path=([^,;]+)',bus)
if m:
    src=Path(unquote(m.group(1)))
    if src.is_socket() and src.stat().st_uid==uid:
        args+=['--ro-bind',str(src),str(runtime/'bus')]
        env['DBUS_SESSION_BUS_ADDRESS']='unix:path='+str(runtime/'bus')
if shell or cli:
    args+=['--perms','1777','--tmpfs','/tmp']
if shell:
    command=['/bin/bash',*(argv or ['-i'])]
elif cli:
    command=['/usr/local/bin/codex',*argv]
else:
    # Keep the application singleton socket visible on subsequent launches.
    # This directory belongs to the same login, not to other desktop apps.
    ipc=runtime/'picasso-codex'
    ipc.mkdir(mode=0o700,exist_ok=True)
    if ipc.is_symlink() or ipc.stat().st_uid!=uid:
        sys.exit('Codex 临时文件夹权限异常。')
    ipc.chmod(0o700)
    args+=['--bind',str(ipc),'/tmp']
    # Keep the Chromium sandbox enabled and use Wayland for native touch.
    command=['/usr/bin/chatgpt','--ozone-platform=wayland','--enable-wayland-ime',
             '--wayland-text-input-version=3','--lang=zh-CN','--start-maximized']
    if os.environ.get('PICASSO_CODEX_GPU')=='1':
        args+=['--ro-bind','/sys','/sys','--dev-bind','/dev/dri/renderD128','/dev/dri/renderD128']
    else:
        args+=['--tmpfs','/sys','--ro-bind','/sys/devices/system/cpu','/sys/devices/system/cpu']
        command+=['--disable-gpu']
    command+=argv
args+=['--chdir',str(cwd),'--',*command]
os.execve(args[0],args,env)
