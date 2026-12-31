#!/usr/bin/python3 -I
"""Manage OpenSSH independently of the recovery SSH server on port 22."""
import fcntl, ipaddress as ip, json, os, signal, subprocess as sp, sys, time, uuid
from pathlib import Path
os.environ.clear()
os.environ.update(PATH='/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',LANG='C')
os.umask(0o077)
run=Path('/run/picasso-sshd')
cfg=run/'wifi.conf'
policy=Path('/etc/ssh/picasso-wifi')
pid=Path('/run/sshd.pid')
block=Path('/etc/ssh/picasso-disabled')
daemon='/usr/sbin/sshd'
def out(*args):
    return sp.check_output(args,text=True,timeout=5,stderr=sp.DEVNULL).strip()
def replace(path,txt):
    temp=path.with_suffix('.new')
    temp.write_text(txt)
    os.replace(temp,path)
def active():
    try:
        p=int(pid.read_text().strip())
        if p>1 and Path('/proc',str(p),'exe').resolve()==Path(daemon):
            return p
    except (OSError,ValueError): pass
    return None
def connected():
    return str(uuid.UUID(out('nmcli','-w','2','-g','GENERAL.CON-UUID','device','show','wlan0')))
def getaddr(peer):
    data=json.loads(out('ip','-j','-4','address','show','dev','wlan0','scope','global'))
    for device in data:
        if 'UP' not in device.get('flags',[]): continue
        for v in device.get('addr_info',[]):
            iface=ip.IPv4Interface((v['local'],v['prefixlen']))
            if (peer in iface.network and peer not in (iface.ip,iface.network.broadcast_address,iface.network.network_address)
                and iface.ip.is_private and not iface.ip.is_loopback):
                return str(iface.ip)
    return None
def make_config():
    try:
        profile,host=policy.read_text().split()
        peer=ip.IPv4Address(host)
        if not peer.is_private or peer.is_loopback or peer.is_link_local or connected()!=profile: return ''
        local=getaddr(peer)
        if not local: return ''
        return (f'ListenAddress {local}\nAllowUsers root@{peer}\n'
                f'Match User root Address {peer} LocalAddress {local}\n'
                '    PermitRootLogin prohibit-password\n    PasswordAuthentication no\n')
    except (OSError,sp.SubprocessError,ValueError,KeyError): return ''
def terminate():
    p=active()
    if not p:return
    os.kill(p,signal.SIGTERM)
    for _ in range(40):
        if not active():return
        time.sleep(.05)
    sys.exit('sshd listener is still stopping')
def verify():
    sp.run([daemon,'-t'],check=True,timeout=6)
    # Fail closed on an unexpected listener, user or changed port.
    raw=cfg.read_text().splitlines() if cfg.exists() else []
    allowed={'root@127.0.0.1'}
    addr={'127.0.0.1:2222'}
    for line in raw:
        if line.startswith('ListenAddress '):addr.add(line.split()[1]+':2222')
        if line.startswith('AllowUsers '):allowed.add(line.split()[1].lower())
    parsed={}
    for line in out(daemon,'-T','-C','user=root,addr=127.0.0.1,laddr=127.0.0.1,lport=2222').splitlines():
        k,*v=line.split()
        parsed.setdefault(k.lower(),[]).extend(v)
    if (set(parsed.get('listenaddress',[]))!=addr or set(parsed.get('allowusers',[]))!=allowed
        or parsed.get('passwordauthentication')!=['no'] or parsed.get('pidfile')!=[str(pid)]):
        raise RuntimeError('Check sshd_config and 00-picasso.conf. Unsafe default or unexpected bind.')
def display():
    p=active()
    print('OpenSSH',('running pid '+str(p)) if p else 'stopped','| boot',('off' if block.exists() else 'on'))
    if p:
        for line in cfg.read_text().splitlines() if cfg.exists() else []:
            if line.startswith('ListenAddress '): print('Wi-Fi: ssh -p 2222 root@'+line.split()[1])
            if line.startswith('AllowUsers '): print('Allowed client:',line.split('@')[1])
        if not cfg.exists() or not cfg.stat().st_size: print('Wi-Fi off. Waiting for the trusted profile and subnet.')
    return 0 if p else 3
def main():
    if os.getuid()!=0:sys.exit('Use sudo rc-service sshd status')
    if not Path('/etc/picasso-root').is_file():sys.exit('This helper is for the persistent K30 only')
    run.mkdir(mode=0o700,exist_ok=True)
    lock=(run/'lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX)
    op=sys.argv[1] if len(sys.argv)>1 else ''
    if op=='status':return display()
    if op in ('stop','disable'):
        if op=='disable':block.touch()
        terminate()
        print('OpenSSH stopped. USB rescue SSH remains active.')
        return 0
    if op=='checkconfig':
        verify()
        print('OpenSSH configuration OK')
        return 0
    if op=='trust-current' and len(sys.argv)==3:
        peer=ip.IPv4Address(sys.argv[2])
        if not peer.is_private or peer.is_loopback or peer.is_link_local or not getaddr(peer):
            sys.exit('Specify one client IPv4 address on the current private Wi-Fi subnet')
        replace(policy,connected()+' '+str(peer)+'\n')
        op='start'
    if op=='enable':
        block.unlink(missing_ok=True)
        op='start'
    if op=='boot' and block.exists():return 0
    if op in ('update','offline') and not active():return 0
    if op not in ('start','boot','update','offline','restart','reload'):
        sys.exit('Usage: rc-service sshd start|stop|status|restart|reload|checkconfig|enable|disable')
    text='' if op=='offline' else make_config()
    same=cfg.exists() and cfg.read_text()==text
    if not same:replace(cfg,text)
    try:verify()
    except Exception:
        if not same:terminate()
        raise
    if active() and (not same or op in ('restart','reload')):terminate()
    if not active():
        sp.run([daemon],check=True,timeout=7)
        for _ in range(50):
            if active():break
            time.sleep(.04)
    return display()
if __name__=='__main__':sys.exit(main())
