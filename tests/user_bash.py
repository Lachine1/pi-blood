"""A direct shell command is not a model tool or a new model turn."""

import json
from pathlib import Path
import sys
import tempfile

from control import Rpc
from flow import FLAGS, call, env, run
from parity import records


def exercise(cli, root):
    work = root/'project'
    work.mkdir()
    envs = env(root)
    base = [cli,*FLAGS,'--model','portfixture/offline','--no-session']
    with Rpc(base,work,envs) as rpc:
        result = rpc.command('bash',command="printf 'abc'; printf 'def'; exit 7",excludeFromContext=True)
        assert result == {'output':'abcdef','exitCode':7,'truncated':False,'cancelled':False}, result
        assert ''.join(m['delta'] for m in rpc.history if m.get('type')=='bash_execution_update' and m.get('id')=='r1')=='abcdef'
        msg, = rpc.command('get_messages')['messages']
        assert msg['role']=='bashExecution' and msg['command'].endswith('exit 7') and msg['excludeFromContext']
        script = {'id':'silent','type':'bash','command':'printf ready; sleep 15; printf nope > late'}
        rpc.p.stdin.write((json.dumps(script)+'\n').encode())
        assert rpc.wait('bash_execution_update','silent')['delta']=='ready'
        rpc.command('get_state')
        rpc.command('new_session',success=False)
        rpc.command('abort_bash')
        reply = rpc.wait('response','silent',timeout=3)
        assert reply['success'] and reply['data']['cancelled'] and 'exitCode' not in reply['data']
        assert not (work/'late').exists()
        output = rpc.command('bash', command="printf 'x%.0s' {1..65000}")
        assert output['truncated'] and len(output['output'])<65000
        saved=Path(output['fullOutputPath'])
        assert saved.parent==root and saved.read_bytes()==b'x'*65000 and saved.stat().st_mode & 0o777 == 0o600
        assert [m['role'] for m in rpc.command('get_messages')['messages']]==['bashExecution']*3
    with Rpc([*base,'--no-tools'],work,envs) as rpc:
        rpc.command('bash',command='printf x > disabled',success=False)
        assert not (work/'disabled').exists()
    script=root/'tool.json'
    script.write_text(json.dumps([{'calls':[call('bash',{'command':"printf 'y%.0s' {1..65000}"},'b')]},{'text':'ok'}]))
    evs=records(run([cli,*FLAGS,'--no-session','--fixture',str(script),'--mode','json','spill'],work,envs).stdout)
    end, = [e for e in evs if e['type']=='tool_execution_end']
    saved=Path(end['result']['details']['fullOutputPath'])
    assert saved.parent==root and saved.read_bytes()==b'y'*65000 and saved.stat().st_mode & 0o777 == 0o600
    print('Direct Bash: streamed bytes, numeric failure, separate history, cancellation, tool allowlist and private spill files OK.')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='pib-bash-') as d:
        exercise(Path(sys.argv[1]).resolve(strict=True), Path(d))
