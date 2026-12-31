"""Public CLI checks against a temporary project, real file tools and a local SSE test endpoint."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import contextmanager

from parity import ROOT, records


def env(d):
    home = d / 'home'
    home.mkdir(exist_ok=True)
    return dict(PATH='/usr/bin:/bin', HOME=str(home), TMPDIR=str(d), SHELL='/bin/bash',
                PI_CODING_AGENT_DIR=str(home / 'agent'), PI_OFFLINE='1', LANG='C.UTF-8')


FLAGS = ['--offline', '--no-extensions', '--no-mcp', '--no-approve', '--no-context-files',
         '--no-skills', '--no-prompt-templates', '--no-themes']


def run(cmd, cwd, environment, ok=True, timeout=20):
    p = subprocess.run(cmd, cwd=cwd, env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       input=b'', timeout=timeout)
    assert (p.returncode == 0) == ok, (p.returncode, p.stderr[-900:], p.stdout[-450:])
    return p


def initialization(d):
    work = d / 'repo'
    work.mkdir()
    (work / 'color.txt').write_text('red\n')
    (work / 'check.sh').write_text('set -eu\nIFS= read -r color < color.txt\n'
                                   'if [[ $color != green ]]; then printf "expected green\\n"; exit 1; fi\n'
                                   'printf "passed: %s\\n" "$color"\n')
    return work


def call(name, args, id_):
    return {'id': id_, 'name': name, 'arguments': args}


def sequence():
    return [call('bash', {'command': 'bash check.sh'}, 'fail'),
            call('read', {'path': 'color.txt'}, 'source'),
            call('edit', {'path': 'color.txt', 'edits': [{'oldText': 'red', 'newText': 'green'}]}, 'patch'),
            call('bash', {'command': 'bash check.sh'}, 'pass')]


def verify_repair(proc, work):
    events = records(proc.stdout)
    assert events[-1] == {'type': 'agent_settled', 'aborted': False}
    starts = [e for e in events if e['type'] == 'tool_execution_start']
    calls = [call(e['toolName'], e['args'], e['toolCallId']) for e in starts]
    assert calls == sequence(), calls
    results = [e for e in events if e['type'] == 'tool_execution_end']
    assert [e['isError'] for e in results] == [True, False, False, False], results
    assert 'expected green' in results[0]['result']['content'][0]['text']
    assert results[1]['result']['content'][0]['text'] == 'red\n'
    assert (work / 'color.txt').read_bytes() == b'green\n'
    text = [e['message']['content'][0]['text'] for e in events
            if e['type'] == 'message_end' and e['message']['role'] == 'assistant' and e['message']['content'][0]['type'] == 'text']
    assert text[-1] == 'passed: green', text
    return calls, [e['isError'] for e in results], text[-1], (work / 'color.txt').read_bytes(), proc.returncode


def reference_repair(binary, scratch):
    scratch.mkdir()
    work = initialization(scratch)
    mod = next(p for p in binary.parents if p.name == 'node_modules')
    (scratch / 'node_modules').symlink_to(mod, target_is_directory=True)
    shutil.copyfile(ROOT / 'tests/oracle/repair.ts', scratch / 'provider.ts')
    proc = run([binary, *FLAGS, '-e', str(scratch / 'provider.ts'), '--tools', 'read,bash,edit,write',
                '--model', 'portfixture/offline', '--no-session', '--mode', 'json', 'Fix the failing check.'], work, env(scratch))
    return verify_repair(proc, work)


@contextmanager
def endpoint():
    requests = []
    errors = []
    token = 'local-integration-marker'

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                assert self.path == '/v1/chat/completions', self.path
                assert self.headers.get('Authorization') == f'Bearer {token}'
                request = json.loads(self.rfile.read(int(self.headers['content-length'])))
                assert request['stream'] is True
                assert {x['function']['name'] for x in request['tools']} == {'read','edit','write','bash'}
                turn = len(requests)
                requests.append(request)
                if turn:
                    result = request['messages'][-1]
                    assert result['role'] == 'tool' and result['tool_call_id'] == sequence()[turn-1]['id'], result
                    if turn == 1:
                        assert 'expected green' in str(result['content'])
                    if turn == 2:
                        assert 'red' in str(result['content'])
                    if turn == 4:
                        assert 'passed: green' in str(result['content'])
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.end_headers()

                def emit(delta, finish=None):
                    chunk = {'id':'reply-' + str(turn), 'model':request['model'],
                             'choices':[{'index':0, 'delta':delta, 'finish_reason':finish}]}
                    data = ('data: ' + json.dumps(chunk, ensure_ascii=False) + '\r\n\r\n').encode()
                    for i in range(0,len(data),13):
                        self.wfile.write(data[i:i+13])
                    self.wfile.flush()

                emit({'role':'assistant'})
                if turn < 4:
                    step = sequence()[turn]
                    args = dict(step['arguments'])
                    if turn == 2:
                        args['edits'][0]['oldText'] = result['content'].strip()
                    payload = json.dumps(args, separators=(',',':'))
                    emit({'tool_calls':[{'index':0,'id':step['id'],'type':'function',
                                         'function':{'name':step['name'],'arguments':payload[:5]}}]})
                    emit({'tool_calls':[{'index':0,'function':{'arguments':payload[5:]}}]})
                    emit({}, 'tool_calls')
                else:
                    emit({'content':result['content'].strip()})
                    emit({}, 'stop')
                self.wfile.write(b'data: [DONE]\n\n')
                self.wfile.flush()
            except Exception as e:
                errors.append(repr(e))
                self.close_connection = True

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/v1', token, requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(3)
        assert not errors, errors


def exercise(binary, scratch, reference=None):
    work = initialization(scratch)
    environment = env(scratch)
    with endpoint() as (base, token, requests):
        environment['OPENAI_API_KEY'] = token
        environment['OPENAI_BASE_URL'] = base
        proc = run([binary, *FLAGS, '--base-url', base, '--model','openai/gpt-4o-mini', '--mode','json',
                    '--session-dir',str(scratch/'sessions'), '--retries','0', 'Fix the failing check.'], work, environment)
        assert len(requests) == 5
    observed = verify_repair(proc, work)
    assert token.encode() not in proc.stdout + proc.stderr
    for f in (scratch/'sessions').glob('*.jsonl'):
        assert token.encode() not in f.read_bytes()
    print('Streaming: five loopback model calls, split arguments, real failing check → read → edit → passing check. No credential in events or session.')
    if reference:
        assert observed == reference_repair(reference, scratch/'reference')
        print('Pi comparison: received calls/arguments, failure flags, final text, bytes and exit status match upstream.')
    del environment['OPENAI_API_KEY']
    del environment['OPENAI_BASE_URL']
    fixture = scratch / 'script.json'

    def scripted(data, *flags):
        fixture.write_text(json.dumps(data))
        proc = run([binary,*FLAGS,'--fixture',str(fixture),'--no-session','--mode','json',*flags,'run'],work,environment)
        return records(proc.stdout)

    def final(evs):
        return [x for x in evs if x['type'] == 'tool_execution_end']

    script = [{'calls': [call('write',{'path':'same.txt','content':'one'},'a'),
                         call('edit',{'path':'same.txt','oldText':'one','newText':'two'},'b'),
                         call('write',{'path':'same.txt','content':'three'},'c')]}, {'text':'done'}]
    assert all(not x['isError'] for x in final(scripted(script)))
    assert (work / 'same.txt').read_text() == 'three'
    (work / 'same.txt').unlink()
    assert all(x['isError'] for x in final(scripted(script,'--tools','read')))
    assert not (work / 'same.txt').exists()
    script[0]['stopReason'] = 'length'
    assert all(x['isError'] for x in final(scripted(script))) and not (work / 'same.txt').exists()
    search = [{'calls':[call('ls',{},'ls'),call('find',{'pattern':'*.txt'},'find'),
                        call('grep',{'pattern':'green','path':'color.txt'},'grep')]},{'text':'done'}]
    data = final(scripted(search, '--tools','find,grep,ls'))
    assert len(data) == 3 and all(not e['isError'] for e in data), data
    for e in data:
        assert 'color.txt' in e['result']['content'][0]['text'] or 'green' in e['result']['content'][0]['text']
    # A barrier instead of a timing assumption: the second worker must run for the first to succeed.
    parallel = [{'calls':[call('bash', {'command':'while [[ ! -f ready ]]; do sleep .01; done; sleep .1; printf first','timeout':3},'slow'),
                          call('bash', {'command':'printf second; touch ready'},'fast')]},{'text':'done'}]
    events = scripted(parallel)
    completions = final(events)
    assert not any(e['isError'] for e in completions), completions
    assert [e['toolCallId'] for e in completions] == ['fast','slow']
    assert [e['message']['toolCallId'] for e in events if e['type']=='message_end' and e['message']['role']=='toolResult'] == ['slow','fast']
    print('Tools: read/write/edit/bash/grep/find/ls OK; denied and truncated calls left no file. Mutations ordered, parallel completions reversed, history kept call order.')


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('binary', type=Path)
    cli.add_argument('--reference',type=Path)
    a = cli.parse_args()
    with tempfile.TemporaryDirectory(prefix='pi-test-flow-') as case:
        exercise(a.binary.resolve(strict=True), Path(case), a.reference.resolve(strict=True) if a.reference else None)
