"""Hold the RPC writer in the first tool result and abort after a later write commits."""

import fcntl
import json
import os
import select
import sys
import tempfile
import time
from pathlib import Path

from control import Rpc
from flow import FLAGS, call, env


def exercise(binary, root):
    # The edit and both writes run in one ordered lane. The parallel Bash
    # command stays interruptible. No timings decide which results to keep.
    calls = [
        call('bash', {'command': 'sleep 15'}, 'wait'),
        call('edit', {'path': 'large', 'oldText': 'before', 'newText': 'after'}, 'diff'),
        call('write', {'path': 'saved', 'content': 'committed'}, 'saved'),
        call('write', {'path': 'fence', 'content': 'done'}, 'fence'),
    ]
    fixture = root / 'scenario.json'
    fixture.write_text(json.dumps([{'calls': calls}]))
    args = [binary, *FLAGS, '--session-dir', root/'logs', '--fixture', fixture]
    with Rpc(args, root, env(root)) as rpc:
        out = rpc.p.stdout.fileno()
        size = fcntl.fcntl(out, fcntl.F_SETPIPE_SZ, 4096)
        pad = 'x' * (size * 4)
        (root/'large').write_text(pad + 'before\n')
        assert rpc.command('prompt', message='run batch')['disposition'] == 'started'
        for item in calls:
            assert rpc.wait('tool_execution_start')['toolCallId'] == item['id']

        # Only consume a prefix of the diff. Its full JSONL record is too large
        # for the pipe, so the owner cannot consume the next completion packet.
        while len(rpc.stream) < 128:
            assert select.select([out], [], [], 3)[0], 'no edit output'
            part = os.read(out, 128)
            assert part, 'unexpected EOF before the edit'
            rpc.stream += part
        assert b'"tool_execution_end"' in rpc.stream and b'"toolCallId":"diff"' in rpc.stream, rpc.stream[:160]
        assert b'\n' not in rpc.stream and len(rpc.stream) + size < len(pad), 'pipe was not backpressured'
        # A following mutation proves the saved tool *returned and sent Done*.
        # Merely seeing its target on disk is too early to establish this.
        deadline = time.monotonic() + 4
        fence = root/'fence'
        while not fence.exists() or fence.read_bytes() != b'done':
            assert time.monotonic() < deadline, 'ordered worker did not reach fence'
            time.sleep(0.005)
        assert (root/'saved').read_bytes() == b'committed'
        assert (root/'large').read_text() == pad + 'after\n'
        rpc.command('abort')
        assert rpc.wait('agent_settled', timeout=4)['aborted']
        state = rpc.command('get_state')
        assert not state['isStreaming']
        results = [m for m in rpc.command('get_messages')['messages'] if m['role'] == 'toolResult']
        assert [m['toolCallId'] for m in results] == [c['id'] for c in calls]
        assert results[0]['isError'] and 'abort' in results[0]['content'][0]['text'].lower()
        assert not results[1]['isError'] and len(results[1]['details']['diff']) > size
        assert not results[2]['isError'], ('committed write marked as failed', results[2])
        assert results[2]['content'][0]['text'] == 'Successfully wrote to saved'
        assert not results[3]['isError'] and results[3]['content'][0]['text'] == 'Successfully wrote to fence'
        endings = [e for e in rpc.history if e['type'] == 'tool_execution_end']
        assert len(endings) == len(calls)
        abort_at = next(i for i, e in enumerate(rpc.history) if e.get('command') == 'abort')
        saved_at = next(i for i, e in enumerate(rpc.history)
                        if e['type'] == 'tool_execution_end' and e['toolCallId'] == 'saved')
        assert saved_at > abort_at, 'write was acknowledged before cancellation; race not exercised'
        for result in results:
            event, = [e for e in endings if e['toolCallId'] == result['toolCallId']]
            assert event['isError'] == result['isError'] and event['result']['content'] == result['content']
        assert sum(e['type'] == 'agent_settled' for e in rpc.history) == 1
        assert sum(e['type'] == 'turn_start' for e in rpc.history) == 1
        records = [json.loads(line) for line in Path(state['sessionFile']).read_bytes().splitlines()]
        persisted = [r['message'] for r in records if r.get('message', {}).get('role') == 'toolResult']
        assert persisted == results
    print('Backpressured abort: completed writes retained in events, memory and disk; parallel Bash stopped, one settlement.')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='pib-drain-') as work:
        exercise(Path(sys.argv[1]).resolve(strict=True), Path(work))
