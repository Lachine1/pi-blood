"""Manual summary, retained tail and interrupted summary with a pinned local provider fixture."""
import json
import sys
import tempfile
from pathlib import Path

from control import Rpc
from flow import FLAGS, env


def compact(binary, root):
    base = root / 'project'
    base.mkdir()
    script = root/'turns.json'
    script.write_text(json.dumps([{'text':'answer one'}, {'text':'z'*82000},
                                  {'stopReason':'error','errorMessage':'summary unavailable'},
                                  {'text':'summary for next model'},
                                  {'text':'ok'}]))
    prefix = [binary,*FLAGS,'--session-dir',str(root/'sessions'),'--fixture',str(script)]
    with Rpc(prefix,base,env(root)) as rpc:
        rpc.command('compact',success=False)
        for q in ('remember the blue filing cabinet', 'provide the large result'):
            rpc.command('prompt',message=q)
            rpc.wait('agent_settled',timeout=20)
        before = rpc.command('get_entries')['entries']
        rpc.command('compact', success=False)
        assert rpc.history[-1]['error']=='summary unavailable'
        assert rpc.command('get_entries')['entries']==before
        assert not rpc.command('get_state')['isCompacting']
        summary = rpc.command('compact', customInstructions='retain cabinet colour')
        assert summary['summary'] == 'summary for next model', summary
        entries = rpc.command('get_entries')['entries']
        assert entries[:-1] == before and entries[-1]['type'] == 'compaction'
        assert entries[-1]['firstKeptEntryId'] in [x['id'] for x in before]
        assert sum(e['type']=='compaction_start' for e in rpc.history)==2
        failed,success=[e for e in rpc.history if e['type']=='compaction_end']
        assert failed['errorMessage']=='summary unavailable' and not failed['aborted']
        assert success['result']==summary and not success['aborted']
        projected = rpc.command('get_messages')['messages']
        assert any(m['role']=='compactionSummary' and m['summary']==summary['summary'] for m in projected)
        assert projected[-1]['content'][0]['text'] == 'z'*82000
        assert 'remember the blue filing cabinet' not in str(projected)
        assert not rpc.command('get_state')['isCompacting']
        rpc.command('prompt',message='continue')
        rpc.wait('agent_settled')
        assert rpc.command('get_last_assistant_text')['text']=='ok'
    print('Compaction: rejected empty, retried a failed manual summary, preserved v3 log and recent tail, continued after checkpoint.')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='pi-compact-') as d:
        compact(Path(sys.argv[1]).resolve(strict=True), Path(d))
