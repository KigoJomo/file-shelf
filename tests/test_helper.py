"""Run the real helper against a stateful fake compositor. No desktop changes."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HELPER = Path(__file__).resolve().parents[1] / 'bin/file-shelf-folio'
MOCK = r'''#!/usr/bin/env python3
import json, os, re, sys
from pathlib import Path
p = Path(os.environ['MOCK_STATE'])
s = json.loads(p.read_text())
args = sys.argv[1:]
name = Path(sys.argv[0]).name
def save(): p.write_text(json.dumps(s))
if name == 'systemd-run':
    if s.get('fail_start'): sys.exit(1)
    unit = next(a.split('=', 1)[1] for a in args if a.startswith('--unit='))
    s.setdefault('starts', []).append(args)
    s.setdefault('units', {})[unit] = {'state': 'active', 'pid': 789}
    window = {'address': '0xc', 'pid': 789, 'class': 'folio', 'title': 'Home', 'tags': [],
              'floating': bool(s.get('bootstrap_rule')),
              'workspace': {'name': 'special:file-shelf' if s.get('bootstrap_rule') else '3'}}
    s['bootstrap_initial_workspace'] = window['workspace']['name']
    for other in s.get('other_new_clients', []):
        if s.get('bootstrap_rule') and other.get('class') == 'folio':
            other['workspace'] = {'name': 'special:file-shelf'}
            other['floating'] = True
        s['clients'].append(other)
    if s.get('no_window'):
        pass
    elif s.get('delay_window'):
        s['pending_window'] = window
    else:
        s['clients'].append(window)
    if s.get('second_window'):
        s['clients'].append(dict(window, address='0xd'))
    save()
    sys.exit(1 if s.get('fail_start_after_launch') else 0)
if name == 'systemctl':
    if 'stop' in args:
        s.setdefault('stopped', []).append(args[-1]); save(); sys.exit(0)
    unit = s.get('units', {}).get(args[-1], {'state': 'inactive', 'pid': 0})
    prop = next(a.split('=', 1)[1] for a in args if a.startswith('--property='))
    print(unit['pid'] if prop == 'MainPID' else unit['state'])
    sys.exit(0)
if args[0] == 'clients':
    if s.get('query_fail'): sys.exit(1)
    s['polls'] = s.get('polls', 0) + 1
    if s.get('pending_window') and s['polls'] >= s['delay_window']:
        s['clients'].append(s.pop('pending_window'))
    save()
    print(json.dumps(s['clients']))
elif args[0] == 'monitors': print(json.dumps(s['monitors']))
elif args[0] == 'activewindow': print(json.dumps(s.get('active', {})))
elif args[0] in ('dispatch', 'eval'):
    command = ' '.join(args[1:])
    s.setdefault('dispatches', []).append(command)
    save()
    if 'file_shelf_no_bar_rule' in command:
        s['no_bar_rule'] = True
        save()
        print('ok')
        sys.exit(0)
    if 'file_shelf_folio_rule' in command:
        s['bootstrap_rule'] = 'set_enabled(true)' in command
        save()
        print('ok')
        sys.exit(0)
    if s.get('dispatch_fail') or (args[0] == 'eval' and s.get('recycled_before_tag')): sys.exit(1)
    address = re.search(r'address:(0x[0-9a-f]+)', command)[1]
    client = next(c for c in s['clients'] if c['address'] == address)
    if 'workspace = ' in command:
        workspace = re.search(r'workspace = "([^"]+)"', command)[1]
        client['workspace'] = {'name': workspace}
    if 'window.tag' in command or 'tagwindow' in command:
        client.setdefault('tags', []).append('kigojomo-file-shelf')
    if 'window.float' in command or 'togglefloating' in command:
        client['floating'] = True
    save()
    print('ok')
else: sys.exit(1)
'''

def client(address='0xa', pid=123, workspace='special:file-shelf', cls='folio'):
    return dict(address=address, pid=pid, workspace={'name': workspace},
                floating=True, tags=['kigojomo-file-shelf'], **{'class': cls})

class HelperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / 'mock.json'
        self.identity = self.root / 'omarchy/file-shelf.window'
        self.identity.parent.mkdir()
        self.env = dict(os.environ, PATH=f'{self.root}:' + os.environ['PATH'],
                        XDG_STATE_HOME=str(self.root), HYPRLAND_INSTANCE_SIGNATURE='test-session',
                        MOCK_STATE=str(self.state))
        for name in ('hyprctl', 'systemd-run', 'systemctl'):
            (self.root / name).write_text(MOCK)
            (self.root / name).chmod(0o755)
        # The helper only checks that Folio is installed; it never runs it here.
        (self.root / 'folio').write_text('#!/bin/sh\nexit 1\n')
        (self.root / 'folio').chmod(0o755)
        # Polling delays protect the real desktop, but add no value with the
        # deterministic fake compositor and user manager.
        (self.root / 'sleep').write_text('#!/bin/sh\nexit 0\n')
        (self.root / 'sleep').chmod(0o755)
        self.data = dict(clients=[client()], monitors=[dict(name='TEST', disabled=False,
            focused=True, x=0, y=0, width=1920, height=1080, scale=1, transform=0,
            reserved=[0,20,0,0], activeWorkspace={'id': 3}, specialWorkspace={'name': ''})])
        self.identity.write_text(json.dumps(dict(address='0xa', pid=123, instance='test-session')))

    def run_helper(self, *args):
        self.state.write_text(json.dumps(self.data))
        result = subprocess.run([str(HELPER), *args], env=self.env, text=True,
                                capture_output=True, timeout=15)
        self.data = json.loads(self.state.read_text())
        return result

    def launch_dispatches(self):
        return [c for c in self.data.get('dispatches', [])
                if 'file_shelf_folio_rule' not in c and 'file_shelf_no_bar_rule' not in c]

    def test_reuses_only_owned_window_and_respects_reserved_bar(self):
        self.data['clients'].append(client('0xb', 456, '3'))
        r = self.run_helper('show', 'right', 'TEST')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), 'open')
        commands = self.data['dispatches']
        self.assertTrue(any('exact 830 1028,address:0xa' in c for c in commands))
        self.assertTrue(any('exact 1074 36,address:0xa' in c for c in commands))
        self.assertTrue(all('0xb' not in c for c in commands))
        self.assertFalse(self.data.get('starts'))

    def test_titlebar_rule_is_ensured_before_the_shelf_is_shown(self):
        r = self.run_helper('show', 'right', 'TEST')
        self.assertEqual(r.returncode, 0, r.stderr)
        commands = self.data['dispatches']
        rule = next(i for i, c in enumerate(commands) if 'file_shelf_no_bar_rule' in c)
        visible = next(i for i, c in enumerate(commands) if 'workspace = "3"' in c)
        self.assertLess(rule, visible)
        self.assertIn('hyprbars:no_bar', commands[rule])
        self.assertIn('tag = "kigojomo-file-shelf"', commands[rule])

    def test_custom_shelf_size_changes_geometry(self):
        r = self.run_helper('show', 'right', 'TEST', '60')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(any('exact 1132 1028,address:0xa' in c for c in self.data['dispatches']))
        self.assertTrue(any('exact 772 36,address:0xa' in c for c in self.data['dispatches']))

    def test_window_is_positioned_before_visible_workspace_move(self):
        self.identity.unlink()
        r = self.run_helper('show', 'left', 'TEST')
        self.assertEqual(r.returncode, 0, r.stderr)
        commands = self.data['dispatches']
        visible = next(i for i, c in enumerate(commands) if 'workspace = "3"' in c)
        self.assertTrue(any('workspace = "special:file-shelf"' in c for c in commands[:visible]))
        self.assertTrue(any('resize' in c or 'resizewindowpixel' in c for c in commands[:visible]))
        self.assertTrue(any('move({ window' in c or 'movewindowpixel' in c for c in commands[:visible]))
        self.assertEqual(self.data['bootstrap_initial_workspace'], 'special:file-shelf')
        self.assertFalse(self.data['bootstrap_rule'])

    def test_hide_parks_without_closing(self):
        r = self.run_helper('hide')
        self.assertEqual(r.stdout.strip(), 'hidden')
        self.assertEqual(len(self.data['clients']), 1)
        self.assertIn('special:file-shelf', self.data['dispatches'][0])

    def test_wrong_pid_session_class_and_legacy_state_are_not_owned(self):
        for identity, cls in [
            (dict(address='0xa', pid=456, instance='test-session'), 'folio'),
            (dict(address='0xa', pid=123, instance='old-session'), 'folio'),
            (dict(address='0xa', pid=123, instance='test-session'), 'org.gnome.Nautilus'),
            (dict(address='0xa', pid=123, instance='test-session'), 'folio-preview'),
            ('0xa', 'folio'),
            (dict(address='0xa;echo pwned', pid=123, instance='test-session'), 'folio')]:
            with self.subTest(identity=identity, cls=cls):
                self.identity.write_text(json.dumps(identity))
                self.data['clients'][0]['class'] = cls
                self.assertEqual(self.run_helper('hide').stdout.strip(), 'closed')
                self.assertFalse(self.data.get('dispatches'))

    def test_recycled_address_and_pid_without_window_tag_are_not_owned(self):
        self.data['clients'][0]['tags'] = []
        self.assertEqual(self.run_helper('hide').stdout.strip(), 'closed')
        self.assertFalse(self.data.get('dispatches'))

    def test_only_the_shelf_window_counts_as_focused(self):
        self.data['active'] = dict(address='0xa', pid=123, **{'class': 'folio'})
        self.assertEqual(self.run_helper('focused').stdout.strip(), 'focused')
        # Another window of the same Folio process is an ordinary Files window.
        self.data['active'] = dict(address='0xb', pid=123, **{'class': 'folio'})
        self.assertEqual(self.run_helper('focused').stdout.strip(), 'unfocused')
        # A preview started by another process is unrelated to the shelf.
        self.data['active'] = dict(address='0xb', pid=os.getpid(), **{'class': 'folio-preview'})
        self.assertEqual(self.run_helper('focused').stdout.strip(), 'unfocused')

    def test_shelf_preview_keeps_shelf_open(self):
        self.identity.write_text(json.dumps(dict(address='0xa', pid=os.getppid(), instance='test-session')))
        self.data['clients'][0]['pid'] = os.getppid()
        self.data['active'] = dict(address='0xb', pid=os.getpid(), **{'class': 'folio-preview'})
        self.assertEqual(self.run_helper('focused').stdout.strip(), 'focused')

    def test_scratchpad_is_selected_on_target_monitor(self):
        self.data['monitors'][0]['focused'] = False
        self.data['monitors'][0]['specialWorkspace']['name'] = 'special:scratchpad'
        self.data['monitors'].append(dict(self.data['monitors'][0], name='OTHER',
                                         focused=True, specialWorkspace={'name': ''}))
        self.assertEqual(self.run_helper('show', 'left', 'TEST').returncode, 0)
        self.assertTrue(any('special:scratchpad' in c for c in self.data['dispatches']))

    def test_rotated_scaled_monitor_and_bottom_geometry(self):
        self.data['monitors'][0].update(width=2160, height=3840, scale=2, transform=1, x=-1920)
        self.assertEqual(self.run_helper('show', 'bottom', 'TEST').returncode, 0)
        self.assertTrue(any('exact 1888 452,address:0xa' in c for c in self.data['dispatches']))
        self.assertTrue(any('exact -1904 612,address:0xa' in c for c in self.data['dispatches']))

    def test_launch_starts_folio_at_home_in_its_own_unit(self):
        self.identity.unlink()
        r = self.run_helper('show')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.data['starts']), 1)
        start = self.data['starts'][0]
        self.assertEqual(start[-3:], ['--', 'folio', os.environ['HOME']])
        self.assertIn('--user', start)
        saved = json.loads(self.identity.read_text())
        self.assertEqual(saved['address'], '0xc')
        self.assertEqual(saved['pid'], 789)
        self.assertRegex(saved['unit'], r'^kigojomo-file-shelf-[0-9a-f]{12}\.service$')
        self.assertTrue(any('window.tag' in c and 'w.pid ~= 789' in c for c in self.data['dispatches']))
        self.assertEqual(self.run_helper('status').stdout.strip(), 'open')
        # Reopening keeps the same window and unit.
        self.assertEqual(self.run_helper('show').returncode, 0)
        self.assertEqual(len(self.data['starts']), 1)
        self.assertEqual(json.loads(self.identity.read_text())['unit'], saved['unit'])

    def test_simultaneous_and_earlier_unrelated_windows_are_untouched(self):
        for delay in (0, 4):
            with self.subTest(delay=delay):
                self.identity.unlink(missing_ok=True)
                self.data['clients'] = [client()]
                self.data['dispatches'] = []
                self.data['units'] = {}
                self.data['polls'] = 0
                self.data['delay_window'] = delay
                self.data['other_new_clients'] = [dict(client('0xb', 555, '3'), title='Home', tags=[]),
                                                   dict(client('0xd', 456, '3'), title='Downloads', tags=[])]
                r = self.run_helper('show')
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(self.identity.read_text())['address'], '0xc')
                windows = {c['address']: c for c in self.data['clients']}
                # The ordinary Folio window caught by the temporary rule is restored.
                self.assertEqual(windows['0xb']['workspace']['name'], '3')
                self.assertEqual(windows['0xd']['workspace']['name'], '3')
                self.assertEqual(windows['0xa']['workspace']['name'], 'special:file-shelf')
                self.assertTrue(all('address:0xa' not in c for c in self.data['dispatches']))

    def test_unexpected_second_window_is_not_adopted(self):
        self.identity.unlink()
        self.data['second_window'] = True
        self.assertNotEqual(self.run_helper('show').returncode, 0)
        self.assertFalse(self.launch_dispatches())
        self.assertEqual(len(self.data['stopped']), 1)
        self.assertFalse(self.data.get('bootstrap_rule'))
        self.assertNotIn('address', json.loads(self.identity.read_text()))

    def test_start_failure_does_not_adopt(self):
        self.identity.unlink()
        self.data['fail_start'] = True
        self.assertNotEqual(self.run_helper('show').returncode, 0)
        self.assertFalse(self.launch_dispatches())
        self.assertFalse(self.data.get('bootstrap_rule'))

    def test_window_that_never_appears_stops_only_our_unit(self):
        self.identity.unlink()
        self.data['no_window'] = True
        self.assertNotEqual(self.run_helper('show').returncode, 0)
        unit = json.loads(self.identity.read_text())['launch']['unit']
        self.assertEqual(self.data['stopped'], [unit])
        self.assertFalse(self.data.get('bootstrap_rule'))

    def test_window_recycled_before_tag_is_rejected(self):
        self.identity.unlink()
        self.data['recycled_before_tag'] = True
        self.assertNotEqual(self.run_helper('show').returncode, 0)
        self.assertNotIn('address', json.loads(self.identity.read_text()))
        self.assertTrue(all('window.move' not in c for c in self.data.get('dispatches', [])))

    def test_interrupted_launch_resumes_same_process(self):
        self.identity.unlink()
        self.data['recycled_before_tag'] = True
        self.assertNotEqual(self.run_helper('show').returncode, 0)
        self.data.pop('recycled_before_tag')
        r = self.run_helper('show')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.data['starts']), 1)
        self.assertEqual(json.loads(self.identity.read_text())['address'], '0xc')

    def test_lost_start_reply_does_not_start_a_second_process(self):
        self.identity.unlink()
        self.data['fail_start_after_launch'] = True
        self.assertNotEqual(self.run_helper('show').returncode, 0)
        self.data.pop('fail_start_after_launch')
        r = self.run_helper('show')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.data['starts']), 1)

    def test_compositor_failure_is_an_error_not_closed(self):
        self.data['query_fail'] = True
        self.assertNotEqual(self.run_helper('status').returncode, 0)

    def test_failed_dispatch_reports_error(self):
        self.data['dispatch_fail'] = True
        self.assertNotEqual(self.run_helper('hide').returncode, 0)

    def test_invalid_edge_does_not_touch_windows(self):
        self.assertNotEqual(self.run_helper('show', 'top').returncode, 0)
        self.assertFalse(self.data.get('dispatches'))

if __name__ == '__main__':
    unittest.main()
