#!/usr/bin/python3 -I
"""Run a locally unpacked ARM64 app in a private, unprivileged Ubuntu environment."""
import os, pwd, sys, socket, tempfile, subprocess as sp, fcntl, time
from urllib.parse import urlsplit
from pathlib import Path

uid=os.getuid()
if uid!=1000 or os.geteuid()!=uid or pwd.getpwuid(uid).pw_name!='picasso':
    sys.exit('请使用桌面账户 picasso。')
os.umask(0o077)
name=Path(sys.argv[0]).name
verify=sys.argv[1:]==['--check-browser']
offline=verify or sys.argv[1:]==['--offline-test']
if name != 'cc-switch' or (sys.argv[1:] and not offline):
    sys.exit('Use cc-switch')
cc=name=='cc-switch'
home=Path(pwd.getpwuid(uid).pw_dir)
base=home/'.local/share/picasso-apps'
app=base/'cc-switch-4.0.66'
guest=Path('/opt/picasso/ubuntu')
run=Path('/run/user/1000')
src=Path(os.getenv('XDG_RUNTIME_DIR',str(run)))
display=os.getenv('WAYLAND_DISPLAY','wayland-0')
if '/' in display or not (src/display).is_socket() or (src/display).stat().st_uid!=uid:
    sys.exit('请从手机 GNOME 桌面启动应用。')
if not (app/'AppRun').is_file() or app.is_symlink() or app.stat().st_uid!=uid:
    sys.exit('找不到已解包的应用 '+str(app))
def owned(d):
    d.mkdir(mode=0o700,parents=True,exist_ok=True)
    if d.is_symlink() or not d.is_dir() or d.stat().st_uid!=uid:
        sys.exit('文件夹权限异常 '+str(d))
    return str(d)
env=dict(PATH='/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',HOME=str(home),
         LANG='zh_CN.UTF-8',LANGUAGE='zh_CN:zh',SHELL='/bin/bash',USER='picasso',LOGNAME='picasso',
         TZ='Asia/Shanghai',XDG_RUNTIME_DIR=str(run),XDG_SESSION_TYPE='wayland',WAYLAND_DISPLAY='wayland-0',
         XDG_DATA_DIRS='/usr/local/share:/usr/share',XDG_CURRENT_DESKTOP='GNOME',GDK_BACKEND='wayland',
         LIBGL_ALWAYS_SOFTWARE='1',GALLIUM_DRIVER='llvmpipe',LP_NUM_THREADS='3',NO_AT_BRIDGE='1',
         GSETTINGS_BACKEND='keyfile',GTK_USE_PORTAL='0',GIO_USE_VFS='local')
args=['/usr/bin/bwrap','--unshare-user','--unshare-ipc','--unshare-pid','--unshare-uts','--cap-drop','ALL',
      '--ro-bind',str(guest),'/','--proc','/proc','--dev','/dev','--perms','1777','--tmpfs','/dev/shm',
      '--tmpfs','/run','--perms','0700','--dir',str(run),'--perms','1777','--tmpfs','/tmp',
      '--tmpfs','/sys','--ro-bind','/sys/devices/system/cpu','/sys/devices/system/cpu',
      '--ro-bind','/etc/machine-id','/etc/machine-id','--ro-bind','/etc/hosts','/etc/hosts',
      '--ro-bind',str(src/display),str(run/'wayland-0'),'--ro-bind',str(app),'/mnt',
      '--ro-bind',str(Path(__file__).resolve().with_name('picasso-app-start')),'/run/app-start']
if offline:
    # No access to the user's project files, credentials, network, or bus.
    args+=['--unshare-net','--die-with-parent','--perms','0700','--tmpfs',str(home)]
    env['WAYLAND_DEBUG']='client'
else:
    state=base/(name+'-home')
    args+=['--bind',owned(state),str(home),'--ro-bind','/etc/resolv.conf','/etc/resolv.conf']
    if cc:
        # CC Switch and the Codex application use the same Codex configuration.
        codex=home/'.local/share/picasso-codex/home/.codex'
        owned(state/'.codex')
        args+=['--bind',owned(codex),str(home/'.codex')]
    if 'XDG_ACTIVATION_TOKEN' in os.environ:env['XDG_ACTIVATION_TOKEN']=os.environ['XDG_ACTIVATION_TOKEN']
if cc:
    env.update(APPDIR='/mnt',WEBKIT_DISABLE_DMABUF_RENDERER='1',WEBKIT_DISABLE_COMPOSITING_MODE='1',
               WEBKIT_EXEC_PATH='/mnt/usr/lib/aarch64-linux-gnu/webkit2gtk-4.1',
               WEBKIT_INJECTED_BUNDLE_PATH='/mnt/usr/lib/aarch64-linux-gnu/webkit2gtk-4.1/injected-bundle')
if cc and not verify:
    # Tauri's single-instance plugin needs the same private bus on a second
    # launch, including when the first window was minimized to its tray.
    session=src/('picasso-cc-test-bus' if offline else 'picasso-cc-bus')
    owned(session)
    session.chmod(0o700)
    token=os.open(session/'owner.lock',os.O_CREAT|os.O_NOFOLLOW|os.O_RDWR,0o600)
    try:
        fcntl.flock(token,fcntl.LOCK_EX|fcntl.LOCK_NB)
        (session/'session').unlink(missing_ok=True)
        env['PICASSO_START_BUS']='1'
    except BlockingIOError:
        for _ in range(60):
            if (session/'session').is_socket(): break
            time.sleep(.08)
        else:sys.exit('CC Switch 正在启动，请稍后再试。')
    env['DBUS_SESSION_BUS_ADDRESS']='unix:path=/run/picasso-bus/session'
    args+=['--bind',str(session),'/run/picasso-bus']
def web_link(raw):
    if not 1<=len(raw)<=16384: return False
    try:
        url=raw.decode('utf8')
        if any(ord(c)<33 or ord(c)==127 for c in url) or chr(92) in url: return False
        u=urlsplit(url)
        if u.scheme not in ('http','https') or not u.hostname or u.username is not None or u.password is not None:
            return False
        if u.port is not None and not 1<=u.port<=65535:return False
        if offline:return verify and url=='https://example.invalid/picasso-test'
        from gi.repository import Gio
        return bool(Gio.AppInfo.launch_default_for_uri(url,None))
    except Exception:return False

# Use a narrow, private socket for HTTP(S). Do not mount the desktop D-Bus
# or the user's credentials into the network client's environment.
lib=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(dir=src,prefix='web-') as tmp:
    endpoint=tmp+'/open'
    with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as listener:
        listener.bind(endpoint)
        listener.listen(3)
        listener.settimeout(.6)
        args+=['--ro-bind',endpoint,'/run/web.sock',
               '--ro-bind',str(lib/'picasso-open-web'),'/usr/local/bin/xdg-open',
               '--ro-bind',str(lib/'picasso-browser.desktop'),'/usr/share/applications/chatgpt.desktop',
               '--chdir','/mnt','--']
        if not cc or verify:args+=['/usr/bin/dbus-run-session','--']
        if verify:
            args+=['/bin/sh','-ec','''
                test ! -e /run/dbus/system_bus_socket
                test "$(id -u)" = 1000
                test ! -e "$HOME/.codex"
                gio mime x-scheme-handler/https |head -3
                if xdg-open file:///etc/passwd;then exit 55;fi
                if xdg-open ssh://example.invalid;then exit 56;fi
                if xdg-open https://name:invalid@example.invalid;then exit 57;fi
                xdg-open 'https://example.invalid/picasso-test'
                gio open 'https://example.invalid/picasso-test'
                sleep 1
            ''']
        else:args+=['/run/app-start']
        proc=sp.Popen(args,env=env)
        accepted=0
        while proc.poll() is None:
            try:
                client,_=listener.accept()
                with client:
                    client.settimeout(.8)
                    ok=web_link(client.recv(16385))
                    if ok:accepted+=1
                    client.send(b'OK' if ok else b'NO')
            except (TimeoutError,ConnectionError):pass
        if verify:
            print('Test links handled offline:',accepted)
            if accepted!=2:sys.exit(58)
        sys.exit(proc.returncode)
