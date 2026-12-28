"""Offline tests. All changes are confined to a temporary, disposable user tree."""
import ipaddress
import fcntl
import json
import os
import pty
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import tempfile
import termios
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
probe = runpy.run_path(str(HERE / 'probe.py'))
installer = runpy.run_path(str(HERE / 'manage.py'))
URL = 'http://127.0.0.1:29290'
FAKE = """from pathlib import Path
import sys
if sys.argv[1:] == ['check-config']:
    sys.exit(0)
print((Path.home() / 'mode').read_text().strip(), 29290)
"""


# Run the unchanged installer in its own interpreter with only the release mocked.
RUN_INSTALLER = """
import os
from pathlib import Path
import runpy
import sys

sys.argv.pop(0)
release = (Path.home() / 'osrelease').read_text().strip()
host = os.uname()
os.uname = lambda: os.uname_result((host.sysname, host.nodename, release, host.version, host.machine))
runpy.run_path(sys.argv[0], run_name='__main__')
"""


class Routing(unittest.TestCase):
    def test_truth_table(self):
        select = probe["choose"]
        for port in ("closed", "open", "unknown", None):
            self.assertEqual(select("tun", port), "tun")
            self.assertEqual(select("unknown", port), "unknown")
        self.assertEqual(select("other", "open"), "proxy")
        self.assertEqual(select("other", "closed"), "waiting")
        self.assertEqual(select("other", "unknown"), "unknown")

    def test_renamed_tun_and_route_errors(self):
        addr = ipaddress.ip_interface('172.19.0.1/30')
        routes = [{"prefsrc": "172.19.0.1", "dev": "eth79"}]
        addresses = [{"addr_info": [{"local": "172.19.0.1", "prefixlen": 30}]}]
        def check():
            return probe["route_kind"](addr, lambda *a: routes if a[0] == "route" else addresses)
        self.assertEqual(check(), 'tun')
        addresses[0]['addr_info'][0]['prefixlen'] = 24
        self.assertEqual(check(), 'unknown')
        routes[0].update(prefsrc='192.168.1.100', gateway='192.168.1.1')
        self.assertEqual(check(), 'other')
        routes.clear()
        self.assertEqual(check(), 'unknown')

    def test_profiles(self):
        with tempfile.TemporaryDirectory() as wd:
            path = Path(wd) / 'config.json'
            default = (ipaddress.IPv4Interface('172.19.0.1/30'), 29290)
            self.assertEqual(probe['read_profile'](path), default)
            path.write_text('{}')
            self.assertEqual(probe['read_profile'](path), default)
            for prefix in range(33):
                address = f'10.8.0.7/{prefix}'
                path.write_text(json.dumps(dict(tun_address=address, http_port=8081)))
                self.assertEqual(probe['read_profile'](path),
                                 (ipaddress.IPv4Interface(address), 8081))

    def test_bad_profile(self):
        invalid = [True, False, 1234, None, '10.8.0.7', '10.8.0.7/', '10.8.0.7/33',
                   '10.8.0.7/255.255.255.0', '10.8.0.7/24/8', '10.8.0.7/+8',
                   '10.8.0.999/24', '::1/128']
        profiles = [dict(tun_address=value) for value in invalid]
        profiles.extend([dict(http_port=0), dict(http_port=True), dict(anything='bad')])
        with tempfile.TemporaryDirectory() as wd:
            path = Path(wd) / 'config.json'
            for profile in profiles:
                with self.subTest(profile=profile):
                    path.write_text(json.dumps(profile))
                    with self.assertRaises(ValueError):
                        probe['read_profile'](path)

    def test_loopback(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.bind(('127.0.0.1', 0))
            port = server.getsockname()[1]
            self.assertEqual(probe['loopback'](port), 'closed')
            server.listen()
            self.assertEqual(probe['loopback'](port), 'open')

    def test_observe_custom_profile(self):
        with tempfile.TemporaryDirectory() as wd, socket.socket() as server:
            server.bind(('127.0.0.1', 0))
            port = server.getsockname()[1]
            config = Path(wd) / '.config/wslroute/config.json'
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps(dict(tun_address='10.8.0.7/32', http_port=port)))
            # CONFIG is bound when probe.py is loaded.
            with mock.patch.dict(os.environ, HOME=wd):
                observe = runpy.run_path(str(HERE / 'probe.py'))['observe']

            ordinary = [{'dev': 'eth0', 'prefsrc': '192.0.2.5', 'gateway': '192.0.2.1'}]
            tunnel = [{'dev': 'vpn7', 'prefsrc': '10.8.0.7'}]
            addresses = [{'addr_info': [{'local': '10.8.0.7', 'prefixlen': 32}]}]
            replies = [subprocess.CompletedProcess([], 0, stdout=json.dumps(data))
                       for data in (ordinary, ordinary, tunnel, addresses)]
            with mock.patch('os.uname') as uname, mock.patch('subprocess.run', side_effect=replies):
                uname.return_value.release = '6.6.0-microsoft-standard-WSL2'
                self.assertEqual(observe(), ('waiting', port))
                server.listen()
                self.assertEqual(observe(), ('proxy', port))
                with mock.patch('socket.socket', side_effect=AssertionError('unexpected TCP probe')):
                    self.assertEqual(observe(), ('tun', port))


class Shell(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='wslroute-offline-')
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        self.rc = root / '.bashrc'
        self.rc.write_text('export TEST_USER=yes\n')
        self.bin = root / 'bin'
        self.bin.mkdir()
        self.env = dict(HOME=str(root), PATH=f'{self.bin}:/usr/bin:/bin', LANG='C.UTF-8',
                        TERM='xterm', USER='tester', SHELL='/bin/bash', PS1='test$ ', HISTFILE='/dev/null')
        (root / 'mode').write_text('proxy')
        self.source = root / 'src'
        self.source.mkdir()
        for f in installer['FILES']:
            shutil.copyfile(HERE / f, self.source / f)
        (self.source / 'probe.py').write_text(FAKE)
        # Redirect both the readability check and the read in the disposable hook.
        self.release = root / 'osrelease'
        self.release.write_text('6.6.0-microsoft-standard-WSL2\n')
        hook = self.source / 'hook.bash'
        script = hook.read_text()
        self.assertEqual(script.count('/proc/sys/kernel/osrelease'), 2)
        hook.write_text(script.replace('/proc/sys/kernel/osrelease', '"$HOME/osrelease"'))
        self.fake('codex')
        self.fake('agy')
        self.fake('new-client')

    def fake(self, name):
        path = self.bin / name
        path.write_text("""#!/bin/bash
printf '[%s,%s,%s,%s]' "${http_proxy-}" "${HTTP_PROXY-}" "${https_proxy-}" "${HTTPS_PROXY-}"
printf '<%s>' "$@"
printf '\\n'
""")
        path.chmod(0o700)

    def proc(self, args, *, data=None, code=0):
        p = subprocess.run(args, env=self.env, cwd=self.root, input=data, capture_output=True,
                           text=True, timeout=12)
        self.assertEqual(p.returncode, code, p.stderr[-400:])
        return p

    def bash(self, text, code=0):
        return self.proc(['/bin/bash', '--noprofile', '--norc', '-c',
                          'set -eu\n__wr_dir="$HOME/src"\n. "$__wr_dir/route.bash"\n' + text],
                         code=code).stdout

    def cli(self, *args, code=0):
        return self.proc(['/bin/bash', str(self.source / 'wslroute'), *args], code=code).stdout

    def interactive(self, commands):
        # Use a real controlling terminal. Ubuntu's interactive bash under WSL can
        # fail in a stripped environment with pipes for all standard streams.
        def control_tty():
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)
        master, slave = pty.openpty()
        try:
            p = subprocess.Popen(['/bin/bash', '--noprofile', '--rcfile', str(self.rc), '-i'],
                                 cwd=self.root, env=self.env, stdin=slave, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True, preexec_fn=control_tty)
            os.write(master, (commands + '\nexit 0\n').encode())
            try:
                out, err = p.communicate(timeout=12)
            except subprocess.TimeoutExpired:
                p.kill()
                p.communicate()
                raise
            self.assertEqual(p.returncode,0,err[-400:])
            return out
        finally:
            os.close(master)
            os.close(slave)

    def install(self, *args, code=0):
        return self.proc(['/usr/bin/python3', '-IS', '-c', RUN_INSTALLER,
                          str(self.source / 'manage.py'), *args], code=code)

    def test_non_wsl_install_rejected(self):
        self.release.write_text('6.6.0-generic\n')
        before = self.rc.read_bytes()
        result = self.install('install', code=1)
        self.assertIn('This installer targets WSL.', result.stderr)
        self.assertEqual(self.rc.read_bytes(), before)
        self.assertFalse((self.root / '.local').exists())

    def test_switching_and_custom_values(self):
        out = self.bash('''__wslroute_sync
agy
export NO_PROXY='localhost,internal'
export https_proxy='http://manual.invalid:1234'
__wslroute_sync
new-client
printf '%s\\n' "$NO_PROXY"
unset https_proxy
export ALL_PROXY=socks5://example.invalid
__wslroute_sync
new-client
''')
        self.assertIn(f'[{URL},{URL},{URL},{URL}]', out)
        self.assertIn('[,,http://manual.invalid:1234,]', out)
        self.assertIn('localhost,internal', out)
        self.assertIn('[,,,]', out)

    def test_tun_removes_only_pinned_endpoint(self):
        (self.root / 'mode').write_text('tun')
        self.env.update(http_proxy=URL+'/', https_proxy=URL, HTTPS_PROXY=URL+'0',
                        HTTP_PROXY='https://other.invalid:9090', NO_PROXY='existing')
        self.assertIn('[,https://other.invalid:9090,,' + URL + '0]',
                      self.cli('run', '--', 'new-client'))

    def test_waiting_keeps_environment(self):
        for state in ['waiting', 'unknown']:
            (self.root / 'mode').write_text(state)
            self.env.update(https_proxy=URL)
            self.assertIn('[,,'+URL+',]', self.cli('run', 'agy'))

    def test_readonly_and_bypass(self):
        out = self.bash('''readonly HTTPS_PROXY='http://example.invalid'
export NO_PROXY=existing
__wslroute_sync
echo "$__wr_policy $NO_PROXY"''')
        self.assertIn('manual existing', out)
        self.assertEqual(self.bash('''__wslroute_sync
echo "$no_proxy"
__wr_mode=tun
__wslroute_apply
echo "${no_proxy-removed}"''').strip(), 'localhost,127.0.0.1,::1\nremoved')

    def test_codex_arguments(self):
        self.assertIn('<--no-daemon><exec><a b>',self.cli('run','--','codex','exec','a b'))
        for argv in (['app-server', 'daemon'], ['--remote=https://example.invalid'], ['doctor'],
                     ['--no-daemon', 'resume']):
            self.assertEqual(self.cli('run','codex',*argv).count('--no-daemon'),
                             int('--no-daemon' in argv))
        (self.root/'mode').write_text('tun')
        self.assertNotIn('--no-daemon',self.cli('run','codex','exec'))

    def test_no_secrets_in_status_and_no_eval(self):
        self.env.update(HTTPS_PROXY='https://user:secret@example.invalid:1234')
        self.assertNotIn('secret',self.cli('status'))
        (self.root / 'mode').write_text('proxy $(touch BAD)')
        self.assertIn('[,,,'+self.env['HTTPS_PROXY']+']',self.cli('run','agy'))
        self.assertFalse((self.root/'BAD').exists())

    def test_process_exit_and_arguments(self):
        self.cli('run','--','/bin/bash','-c','exit 23',code=23)
        self.cli('run','--',code=2)
        self.assertIn('<$(touch BAD)><x y>', self.cli('run','agy','$(touch BAD)','x y'))
        self.assertFalse((self.root/'BAD').exists())

    def multica_path(self, *, include_client=True):
        daemon = self.root / 'daemon bin'
        daemon.mkdir()
        shutil.copy(HERE / 'examples/multica/codex', daemon)
        # Never search the host PATH, even when testing a missing client.
        self.env['PATH'] = f'{daemon}:{self.bin}' if include_client else str(daemon)

    def test_multica_mode_switch(self):
        self.install('install')
        self.multica_path()
        args = ['codex', 'app-server', 'a b']
        self.assertEqual(self.proc(args).stdout, f'[{URL},{URL},{URL},{URL}]<app-server><a b>\n')
        (self.root / 'mode').write_text('tun')
        self.env.update(http_proxy=URL, HTTP_PROXY=URL, https_proxy=URL, HTTPS_PROXY=URL)
        self.assertEqual(self.proc(args).stdout, '[,,,]<app-server><a b>\n')

    def test_multica_manual_proxy(self):
        self.install('install')
        self.multica_path()
        self.env.update(https_proxy='http://manual.invalid:8080')
        for mode in ('proxy', 'tun'):
            (self.root / 'mode').write_text(mode)
            self.assertEqual(self.proc(['codex', 'exec']).stdout,
                             '[,,http://manual.invalid:8080,]<exec>\n')

    def test_multica_without_install(self):
        self.multica_path()
        self.env.update(HTTP_PROXY=URL)
        self.assertEqual(self.proc(['codex', 'app-server', 'a b']).stdout,
                         f'[,{URL},,]<app-server><a b>\n')

    def test_multica_missing_client(self):
        self.multica_path(include_client=False)
        result = self.proc(['codex', 'app-server'], code=127)
        self.assertEqual(result.stdout, '')
        self.assertIn('Multica needs a second, executable codex on PATH.', result.stderr)

    def test_profile_lifecycle(self):
        for before in [b'# keep\n'+installer['OLD'], b'# environment\n', b'# no newline']:
            self.rc.write_bytes(before)
            self.install('install','--dry-run')
            self.assertEqual(self.rc.read_bytes(),before)
            self.install('install')
            self.install('install')
            after=self.rc.read_bytes()
            self.assertEqual(after.count(installer['BLOCK']),1)
            self.rc.write_bytes(after+b'# later\n')
            self.install('uninstall')
            self.assertEqual(self.rc.read_bytes(),before.rstrip(b'\n')+b'\n# later\n')

    def test_edited_profiles_rejected(self):
        edited = installer['OLD'].replace(b'fi\n', b'    echo keep\nfi\n', 1)
        self.rc.write_bytes(edited)
        result = self.install('install', code=1)
        self.assertIn('Existing routing block was edited.', result.stderr)
        self.assertEqual(self.rc.read_bytes(),edited)

    def test_real_prompt_round_trip(self):
        self.install('install')
        out=self.interactive("""echo hook=$__wr_hook
agy first
echo tun > "$HOME/mode"; __wr_last=0
new-client tun
echo proxy > "$HOME/mode"; __wr_last=0
new-client proxy
false
echo status=$?
wslroute pause
echo tun > "$HOME/mode"; __wr_last=0
agy paused
wslroute resume
agy resumed
codex exec 'a b'""")
        self.assertIn('hook=preexec',out)
        self.assertIn(f'[{URL},{URL},{URL},{URL}]<first>',out)
        self.assertIn('[,,,]<tun>',out)
        self.assertIn(f'[{URL},{URL},{URL},{URL}]<proxy>',out)
        self.assertIn('status=1',out)
        self.assertIn(f'[{URL},{URL},{URL},{URL}]<paused>',out)
        self.assertIn('[,,,]<resumed>',out)
        self.assertIn('[,,,]<exec><a b>',out)

    def test_existing_debugger(self):
        self.rc.write_text("trap ': existing_debug_trap' DEBUG\nPROMPT_COMMAND=': keep_prompt'\n")
        self.install('install')
        out=self.interactive('echo hook=$__wr_hook\ntrap -p DEBUG\ndeclare -p PROMPT_COMMAND')
        self.assertIn('hook=prompt',out)
        self.assertIn('existing_debug_trap',out)
        self.assertIn('keep_prompt',out)

    def test_routing_change_invalidates_cache(self):
        out=self.bash('''__wslroute_sync
echo tun > "$HOME/mode"
__wr_routes=changed
__wslroute_auto
agy detected
echo proxy > "$HOME/mode"
__wr_last=0
__wslroute_auto
agy returned''')
        self.assertIn('[,,,]<detected>',out)
        self.assertIn(f'[{URL},{URL},{URL},{URL}]<returned>',out)

    def test_late_manual_override(self):
        out=self.bash('''__wslroute_sync
export HTTPS_PROXY='http://example.invalid:1234'
__wslroute_auto
agy''')
        self.assertIn('[,,,http://example.invalid:1234]',out)

    def test_fresh_client_after_switch_and_repeated_source(self):
        self.install('install')
        out=self.interactive('''. ~/.bashrc
. ~/.bashrc
echo tun > "$HOME/mode"; __wr_routes=changed
new-client go
echo original=$?
declare -p PROMPT_COMMAND''')
        self.assertIn('[,,,]<go>',out)
        self.assertIn('original=0',out)
        self.assertEqual(out.count('__wslroute_arm'),1)

    def test_uninstall_keeps_profile_changes(self):
        self.install('install')
        self.rc.write_bytes(self.rc.read_bytes().replace(b'# >>> wslroute >>>',b'# changed'))
        self.install('uninstall',code=1)
        self.assertIn(b'# changed',self.rc.read_bytes())


class DNS(unittest.TestCase):
    def test_only_restore_managed_marker(self):
        dns=runpy.run_path(str(HERE/'optional-systemd/aurora-wsl-tun-dns'))
        render=dns['render']
        raw=b'# This file was automatically generated by WSL.\nnameserver 10.255.255.254\n'
        active=render(raw,True)
        self.assertIn(b'nameserver 172.19.0.2\nnameserver 10.255.255.254',active)
        self.assertEqual(render(active,True),active)
        self.assertEqual(render(active,False),raw)
        custom=raw+b'nameserver 127.0.0.53\n'
        self.assertEqual(render(custom,True),custom)


if __name__ == '__main__':
    unittest.main(verbosity=2)
