"""Test duplex RPC, cancellation and session interoperability, using isolated project copies."""

import argparse
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import tempfile
import time

from flow import FLAGS, call, env, run
from parity import PROMPT, ROOT, records


class Rpc:
    def __init__(self, base, cwd, environ):
        self.p = subprocess.Popen([*base, '--mode', 'rpc'], cwd=cwd, env=environ, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        self.stream = b''
        self.history = []
        self.count = 0

    def __enter__(self):
        return self

    def __exit__(self, typ, exc, tb):
        self.p.stdin.close()
        try:
            status = self.p.wait(timeout=5)
            if status != 0 and not typ:
                raise AssertionError((status, self.p.stderr.read()[-800:]))
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
            raise
        finally:
            self.p.stdout.close()
            self.p.stderr.close()

    def wait(self, event, id_=None, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if b'\n' not in self.stream:
                left = max(0, deadline - time.monotonic())
                if not select.select([self.p.stdout], [], [], left)[0]:
                    break
                chunk = os.read(self.p.stdout.fileno(), 65536)
                if not chunk:
                    raise AssertionError(('unexpected EOF', self.p.poll(), self.p.stderr.read()[-700:]))
                self.stream += chunk
                continue
            line, self.stream = self.stream.split(b'\n', 1)
            record = json.loads(line)
            self.history.append(record)
            if record['type'] == event and (id_ is None or record.get('id') == id_):
                return record
        raise AssertionError(('timeout', event, id_, [x['type'] for x in self.history[-15:]]))

    def command(self, kind, *, success=True, **fields):
        self.count += 1
        id_ = f'r{self.count}'
        msg = {'type':kind, 'id':id_, **fields}
        self.p.stdin.write((json.dumps(msg) + '\n').encode())
        answer = self.wait('response', id_)
        assert answer['command'] == kind and answer['success'] == success, answer
        return answer.get('data')


def control(binpath, tmp):
    work = tmp / 'project'
    work.mkdir()
    (work/'note.txt').write_text('read from disk\n')
    settings = env(tmp)
    runner = [binpath, *FLAGS, '--model','portfixture/offline','--tools','read','--session-dir', str(tmp/'sessions')]
    with Rpc(runner, work, settings) as rpc:
        state = rpc.command('get_state')
        assert state['messageCount'] == 0 and not state['isStreaming']
        rpc.command('no_such_command', success=False)
        assert rpc.command('prompt', message=PROMPT) == {'disposition':'started'}
        assert rpc.wait('agent_settled')['aborted'] is False
        assert rpc.command('get_last_assistant_text')['text'] == 'read from disk'
        assert not rpc.command('get_state')['isStreaming']
        entries = rpc.command('get_entries')
        assert len(entries['entries']) == 7
        assert not rpc.command('get_entries', since=entries['leafId'])['entries']
        assert rpc.command('get_tree')['leafId'] == entries['leafId']
        rpc.command('set_session_name', name='first')
        assert rpc.command('get_state')['sessionName'] == 'first'
        prompt = rpc.command('get_fork_messages')['messages'][0]
        assert prompt['text'] == PROMPT
        rpc.command('clone')
        assert rpc.command('get_state')['sessionId'] != state['sessionId']
        assert rpc.command('fork', entryId=prompt['entryId'])['text'] == PROMPT
        assert rpc.command('get_last_assistant_text')['text'] is None
        rpc.command('new_session')
        assert not rpc.command('get_messages')['messages']
        rpc.command('switch_session', sessionPath=state['sessionFile'])
        assert rpc.command('get_last_assistant_text')['text'] == 'read from disk'
    print('Duplex RPC: correlated prompt, settlement, readback, entries, tree, name, clone, fork, new and switch OK.')
    # No synchronous waiting for Bash. Keep the original child alive until an abort arrives.
    fixture = tmp / 'long.json'
    fixture.write_text(json.dumps([{'calls':[call('bash',{'command':'printf started; sleep 30'},'long')]}]))
    opts = [binpath, *FLAGS, '--no-session','--fixture',str(fixture)]
    with Rpc(opts, work, settings) as rpc:
        rpc.command('prompt', message='start long job')
        rpc.wait('tool_execution_update')
        assert rpc.command('get_state')['isStreaming']
        rpc.command('prompt', message='bad', success=False)
        rpc.command('steer', message='steering')
        rpc.command('follow_up', message='later')
        assert rpc.command('clear_queue') == {'steering':['steering'],'followUp':['later']}
        rpc.command('abort')
        assert rpc.wait('agent_settled', timeout=4)['aborted']
        assert not rpc.command('get_state')['isStreaming']
        assert len([r for r in rpc.history if r['type']=='tool_execution_end']) == 1
        assert len([r for r in rpc.history if r['type']=='agent_settled']) == 1
    print('RPC during Bash: busy guard, steer, follow-up, clear, abort and single settlement OK.')
    fixture.write_text(json.dumps([{'calls':[call('bash',{'command':'sleep 4','timeout':0.15},'timeout')]},{'text':'ok'}]))
    timed = records(run([*opts, '--mode','json','time out'],work,settings,timeout=3).stdout)
    assert any(x['type']=='tool_execution_end' and x['isError'] for x in timed)
    print('Real Bash timeout returned a tool error before the sleeping command finished.')


def cross_read(binary, ref, root):
    work = root / 'cross'
    work.mkdir()
    mods = next(p for p in ref.parents if p.name == 'node_modules')
    (root / 'node_modules').symlink_to(mods, target_is_directory=True)
    ext = root / 'reference.ts'
    shutil.copyfile(ROOT/'tests/oracle/provider.ts',ext)
    common = [*FLAGS, '--tools','read','--model','portfixture/offline']
    native = [binary,*common]
    official = [ref,*common,'-e',str(ext)]
    environment = env(root)
    for label, first, other in [('Blood → Pi',native,official),('Pi → Blood',official,native)]:
        folder = root / ('native' if first == native else 'official')
        note = work/'note.txt'
        note.write_text('first text\n')
        run([*first,'-p','--session-dir',str(folder),PROMPT],work,environment)
        source, = folder.glob('*.jsonl')
        orig = source.read_bytes()
        copy = folder/'copy.jsonl'
        shutil.copyfile(source, copy)
        note.write_text('reopened text\n')
        result = run([*other,'-p','--session',str(copy),PROMPT],work,environment)
        assert result.stdout.strip() == b'reopened text', (label, result.stdout, result.stderr)
        before = records(orig)
        after = records(copy.read_bytes())
        assert source.read_bytes() == orig and after[:len(before)] == before
        assert after[len(before)]['parentId'] == before[-1]['id']
        assert after[-1]['message']['content'][0]['text'] == 'reopened text'
        print(label, 'continued the same session on a copy; prior entries unchanged')


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('binary',type=Path)
    parser.add_argument('--reference',type=Path)
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='pib-rpc-') as folder:
        native = opts.binary.resolve(strict=True)
        control(native,Path(folder))
        if opts.reference:
            cross_read(native,opts.reference.resolve(strict=True),Path(folder))
