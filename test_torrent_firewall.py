"""Execute the installer's exact PS policy with fake firewall cmdlets only."""
import json
from pathlib import Path
import re
import subprocess
import unittest


ROOT = Path(__file__).parent


def policy(name):
    source = (ROOT / 'installer.iss').read_text(encoding='utf-8')
    block = source[source.index(name + ' ='):].split('\n\n', 1)[0]
    return ''.join(part[1:-1].replace("''", "'") for part in re.findall(r"'(?:[^']|'')*'", block))


class TorrentFirewallTests(unittest.TestCase):
    def run_policy(self, mode, existing=False, other_owner=False, fail_udp=False):
        # No NetSecurity module/native policy command is called. These functions
        # shadow every firewall verb before evaluating the exact installer text.
        path = "C:\\fixture user's ($data)\\SDM.exe"
        prelude = r'''
$ErrorActionPreference = 'Stop'
$calls = [System.Collections.Generic.List[object]]::new()
function Get-NetFirewallRule {
  param($Name, $ErrorAction)
  if ($existing) { [pscustomobject]@{ Name = $Name } }
}
function Get-NetFirewallApplicationFilter {
  param([Parameter(ValueFromPipeline)]$Rule)
  process { [pscustomobject]@{ Program = $(if ($otherOwner) { 'C:\other\app.exe' } else { $p }) } }
}
function New-NetFirewallRule {
  param($Name,$DisplayName,$Group,$Direction,$Action,$Enabled,$Program,$Protocol,$LocalPort,$Profile)
  if ($failUdp -and $Protocol -eq 'UDP') { throw 'Synthetic firewall create failure' }
  $calls.Add([pscustomobject]@{name=$Name;program=$Program;protocol=$Protocol;port=$LocalPort;profile=$Profile;direction=$Direction;action=$Action})
}
function Remove-NetFirewallRule {
  param([Parameter(ValueFromPipeline)]$Rule, $Name)
  process { $calls.Add([pscustomobject]@{removed=$(if ($Name) { $Name } else { $Rule.Name })}) }
}
foreach ($name in @('Get-NetFirewallRule','Get-NetFirewallApplicationFilter','New-NetFirewallRule','Remove-NetFirewallRule')) {
  if ((Get-Command $name).CommandType -ne 'Function') { throw 'Unsafe test command binding' }
}
'''
        script = (prelude + "\n$p = '" + path.replace("'", "''") + "';$prefix='SDM-Torrent-fixture-';"
                  + '$existing=$' + str(existing).lower() + ';$otherOwner=$' + str(other_owner).lower() + ';'
                  + '$failUdp=$' + str(fail_udp).lower() + ';'
                  + '\ntry { ' + policy(mode) + ' } finally { ConvertTo-Json -InputObject @($calls.ToArray()) -Compress }')
        completed = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
            capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return path, completed

    def test_add_is_scoped_to_sdm_private_network_high_ports_and_two_protocols(self):
        path, result = self.run_policy('TorrentFirewallAddScript')
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = json.loads(result.stdout)
        self.assertEqual({call['protocol'] for call in calls}, {'TCP', 'UDP'})
        self.assertTrue(all(call['program'] == path and call['profile'] == 'Private'
                            and call['port'] == '49152-65535' and call['direction'] == 'Inbound'
                            and call['action'] == 'Allow' for call in calls))

    def test_existing_own_rules_are_not_duplicated_and_other_owners_are_not_changed(self):
        _, result = self.run_policy('TorrentFirewallAddScript', existing=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [])
        _, result = self.run_policy('TorrentFirewallAddScript', existing=True, other_owner=True)
        self.assertNotEqual(result.returncode, 0)

    def test_uninstall_removes_only_own_rules(self):
        _, result = self.run_policy('TorrentFirewallRemoveScript', existing=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), 2)
        _, result = self.run_policy('TorrentFirewallRemoveScript', existing=True, other_owner=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [])

    def test_partial_add_failure_rolls_back_only_new_rules(self):
        _, result = self.run_policy('TorrentFirewallAddScript', fail_udp=True)
        self.assertNotEqual(result.returncode, 0)
        calls = json.loads(result.stdout)
        self.assertEqual([call['protocol'] for call in calls if 'protocol' in call], ['TCP'])
        self.assertEqual({call['removed'] for call in calls if 'removed' in call},
                         {'SDM-Torrent-fixture-TCP', 'SDM-Torrent-fixture-UDP'})

    def test_setup_remains_per_user_opt_in_and_silent_and_test_builds_skip_changes(self):
        source = (ROOT / 'installer.iss').read_text(encoding='utf-8')
        self.assertIn('PrivilegesRequired=lowest', source)
        task = next(line for line in source.splitlines() if line.startswith('Name: "torrentfirewall"'))
        self.assertIn('Flags: unchecked', task)
        self.assertIn("(not WizardSilent) and WizardIsTaskSelected('torrentfirewall')", source)
        self.assertIn('(not UninstallSilent)', source)
        self.assertIn("StringChangeEx(AppPath, '''', '''''', True)", source)
        self.assertEqual(source.count('#ifndef SDM_TEST_BUILD'), 2)


if __name__ == '__main__':
    unittest.main()
