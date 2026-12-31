"""Cancel or fail a real loopback summary and retry on the same duplex RPC connection."""
import json
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from control import Rpc
from flow import FLAGS, env


def exercise(binary, root, scenario):
    manual = scenario.startswith('manual')
    stale = scenario.endswith('-save')
    work=root/'work'
    work.mkdir()
    settings=env(root)
    script=root/'seed.json'
    script.write_text(json.dumps([{'text':'answer one'},{'text':'Z'*82000}]))
    with Rpc([binary,*FLAGS,'--session-dir',str(root/'logs'),'--fixture',str(script)],work,settings) as rpc:
        rpc.command('bash',command='printf TOPSECRET-FIXTURE',excludeFromContext=True)
        for prompt in ('blue cabinet','large result'):
            rpc.command('prompt',message=prompt)
            rpc.wait('agent_settled',timeout=15)
        session=Path(rpc.command('get_state')['sessionFile'])
    original=session.read_bytes()
    arrived=threading.Event()
    release=threading.Event()
    calls=[]
    errors=[]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def do_POST(self):
            try:
                req=json.loads(self.rfile.read(int(self.headers['content-length'])))
                assert self.path=='/v1/chat/completions'
                assert 'TOPSECRET-FIXTURE' not in str(req)
                calls.append(req)
                self.send_response(200)
                self.send_header('Content-Type','text/event-stream')
                self.end_headers()
                if len(calls)==1:
                    self.wfile.write(b'data: {"choices":[{"delta":{"content":"never commit this"}}]}\n\n')
                    self.wfile.flush()
                    arrived.set()
                    assert release.wait(8), 'no release from client'
                    if stale:
                        self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
                    return
                text='Saved: blue cabinet' if len(calls)==2 else 'continued'
                msg={'choices':[{'delta':{'content':text},'finish_reason':'stop'}]}
                self.wfile.write(('data: '+json.dumps(msg)+'\n\ndata: [DONE]\n\n').encode())
            except (AssertionError, OSError, TypeError, ValueError, RecursionError) as e:
                errors.append(repr(e))
                self.close_connection=True
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=srv.serve_forever,daemon=True)
    thread.start()
    try:
        url=f'http://127.0.0.1:{srv.server_port}/v1'
        cfg=Path(settings['PI_CODING_AGENT_DIR'])
        cfg.mkdir(parents=True,exist_ok=True)
        (cfg/'models.json').write_text(json.dumps({'providers':{'lab':{'baseUrl':url,
            'models':[{'id':'test','contextWindow':35000}]}}}))
        with Rpc([binary,*FLAGS,'--model','lab/test','--session',str(session),'--retries','0'],work,settings) as rpc:
            if manual:
                rpc.p.stdin.write(b'{"type":"compact","id":"manual"}\n')
            else:
                assert rpc.command('prompt',message='NEVER-DISPATCH')=={'disposition':'started'}
            reason='manual' if manual else 'threshold'
            assert rpc.wait('compaction_start')['reason']==reason
            assert arrived.wait(3),errors
            assert rpc.command('get_state')['isCompacting']
            rpc.command('new_session',success=False)
            before=session.read_bytes()
            if manual:
                assert before==original
            else:
                # Selecting the test model can append a model_change before the summary.
                assert before.startswith(original) and b'NEVER-DISPATCH' not in before
            previous=rpc.command('get_entries')
            if stale:
                # Swap only this disposable test log, after the summary has begun.
                # Its name is unchanged but the store must refuse the new inode.
                old=root/'original.jsonl'
                session.rename(old)
                session.write_bytes(b'other writer\n')
                release.set()
            else:
                rpc.command('abort')
            end=rpc.wait('compaction_end',timeout=3)
            assert end['reason']==reason and end['aborted']==(not stale) and 'result' not in end,end
            if stale:
                assert 'Session changed' in end['errorMessage'],end
                assert session.read_bytes()==b'other writer\n'
                old.replace(session)
            if manual:
                failed=rpc.wait('response','manual',timeout=3)
                assert failed['command']=='compact' and not failed['success'],failed
                assert ('session changed' if stale else 'aborted') in failed['error'].lower(),failed
            else:
                assert rpc.wait('agent_settled',timeout=3)['aborted']==(not stale)
            idle=rpc.command('get_state')
            assert not idle['isCompacting'] and not idle['isStreaming'] and not idle['pendingMessageCount']
            assert rpc.command('get_entries')==previous and session.read_bytes()==before
            assert sum(m['type']=='compaction_end' for m in rpc.history)==1
            assert sum(m['type']=='agent_settled' for m in rpc.history)==int(not manual)
            assert sum(m['type']=='response' and m['command']=='compact' for m in rpc.history)==int(manual)
            release.set()
            rpc.command('prompt',message='continue from summary')
            rpc.wait('agent_settled')
            assert rpc.command('get_last_assistant_text')['text']=='continued'
            assert [(m['reason'],m['aborted']) for m in rpc.history if m['type']=='compaction_end']==[(reason,not stale),('threshold',False)]
            assert sum(m['type']=='agent_settled' for m in rpc.history)==1+int(not manual)
            assert sum(m['type']=='response' and m['command']=='prompt' for m in rpc.history)==1+int(not manual)
        assert len(calls)==3
        for req in calls[:2]:
            assert not req.get('tools') and 'blue cabinet' in str(req) and 'Z'*50 not in str(req)
        assert calls[-1].get('tools') and 'Saved: blue cabinet' in str(calls[-1]) and 'Z'*50 in str(calls[-1])
        assert b'never commit this' not in session.read_bytes()
        assert 'NEVER-DISPATCH' not in str(calls) and b'NEVER-DISPATCH' not in session.read_bytes()
        print(f'Compaction {scenario}: no partial commit, one terminal result, same RPC connection retried with retained tail.')
    finally:
        release.set()
        srv.shutdown()
        srv.server_close()
        thread.join(3)
        assert not errors, errors


if __name__ == '__main__':
    cases=('manual-abort','threshold-abort','manual-save','threshold-save')
    for case in sys.argv[2:] or cases:
        assert case in cases,case
        with tempfile.TemporaryDirectory(prefix='pib-summary-') as scratch:
            exercise(Path(sys.argv[1]).resolve(strict=True),Path(scratch),case)
