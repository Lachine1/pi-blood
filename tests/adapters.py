"""Black-box loopback checks for the Responses/Messages and stdio MCP paths."""

from argparse import ArgumentParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading

from flow import FLAGS, call, env, run
from parity import records


ARGS = '{"path":"value.txt"}'


def responses(answer):
    if answer is None:
        call = {'type': 'function_call', 'id': 'fc_A', 'call_id': 'call_A', 'name': 'read'}
        initial = dict(call, status='in_progress', arguments='')
        end = dict(call, status='completed', arguments=ARGS)
        pieces = [('response.function_call_arguments.delta', p) for p in (ARGS[:8], ARGS[8:])]
    else:
        initial = {'type': 'message', 'id': 'msg_A', 'role': 'assistant', 'status':'in_progress', 'content': []}
        end = dict(initial, status='completed', content=[{'type':'output_text','text':answer,'annotations':[]}])
        pieces = [('response.output_text.delta', p) for p in (answer[:3], answer[3:])]
    yield {'type':'response.created', 'response':{'id':'resp_A','status':'in_progress'}}
    yield {'type':'response.output_item.added','output_index':0,'item':initial}
    for kind, part in pieces:
        yield {'type':kind,'item_id':initial['id'],'output_index':0,'delta':part}
    yield {'type':'response.output_item.done','output_index':0,'item':end}
    yield {'type':'response.completed','response':{'id':'resp_A','status':'completed','output':[end],
           'usage':{'input_tokens':110,'output_tokens':12,'total_tokens':122}}}


def anthropic(answer):
    yield {'type':'message_start','message':{'id':'msg_1','usage':{'input_tokens':110,'output_tokens':1}}}
    if answer is None:
        block = {'type':'tool_use','id':'call_A','name':'read','input':{}}
        pieces = [{'type':'input_json_delta','partial_json':p} for p in (ARGS[:6], ARGS[6:])]
    else:
        block = {'type':'text','text':''}
        pieces = [{'type':'text_delta','text':p} for p in (answer[:3], answer[3:])]
    yield {'type':'content_block_start','index':0,'content_block':block}
    for part in pieces:
        yield {'type':'content_block_delta','index':0,'delta':part}
    yield {'type':'content_block_stop','index':0}
    yield {'type':'message_delta','delta':{'stop_reason':'tool_use' if answer is None else 'end_turn'},
           'usage':{'output_tokens':12}}
    yield {'type':'message_stop'}


def model_case(binary, root, api):
    local = root / api
    local.mkdir()
    content = f'{api}: 風は西 🌱'
    (local / 'value.txt').write_text(content, encoding='utf-8')
    errors, paths = [], []
    marker = 'fixture-only-do-not-log'
    is_claude = api == 'anthropic-messages'
    model = 'anthropic/claude-test' if is_claude else 'openai/gpt-4o-mini'

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                expected = '/v1/messages' if is_claude else '/v1/responses'
                assert self.path == expected, self.path
                if is_claude:
                    assert self.headers.get('x-api-key') == marker and self.headers.get('anthropic-version')
                else:
                    assert self.headers.get('Authorization') == 'Bearer ' + marker
                data = self.rfile.read(int(self.headers['Content-Length']))
                assert marker.encode() not in data
                obj = json.loads(data)
                assert obj['stream'] and len(obj['tools']) == 1 and obj['tools'][0]['name'] == 'read'
                text = None
                if paths:
                    if is_claude:
                        result = obj['messages'][-1]['content'][0]
                        assert result['type'] == 'tool_result' and result['tool_use_id'] == 'call_A', result
                        text = result['content']
                    else:
                        result = obj['input'][-1]
                        assert result['type'] == 'function_call_output' and result['call_id'] == 'call_A', result
                        text = result['output']
                    if isinstance(text, list):
                        text = text[0]['text']
                    assert text == content, text
                assert len(paths) < 2
                paths.append(self.path)
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.end_headers()
                for frame in (anthropic if is_claude else responses)(text):
                    event = 'event: ' + frame['type'] + '\r\n' if is_claude else ''
                    packet = (event+'data: '+json.dumps(frame,ensure_ascii=False)+'\r\n\r\n').encode()
                    for i in range(0, len(packet), 17):
                        self.wfile.write(packet[i:i+17])
                    self.wfile.flush()
            except Exception as problem:
                errors.append(repr(problem))
                self.close_connection = True

    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    settings = env(root)
    settings['ANTHROPIC_API_KEY' if is_claude else 'OPENAI_API_KEY'] = marker
    try:
        endpoint = f'http://127.0.0.1:{server.server_port}/v1'
        # Authorize the _test_ credential for this specific endpoint. CLI-only
        # changes of destination do not inherit stored or ambient credentials.
        settings['ANTHROPIC_BASE_URL' if is_claude else 'OPENAI_BASE_URL'] = endpoint
        res = run([binary,*FLAGS,'--mode','json','--no-session','--model',model,'--api',api,
                   '--base-url',endpoint,'--retries','0','--tools','read','check value'],local,settings)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(3)
        assert not errors, errors
    assert len(paths)==2 and marker.encode() not in res.stdout + res.stderr
    items = records(res.stdout)
    completed = [r['message'] for r in items if r['type']=='message_end' and r['message']['role']=='assistant']
    assert len(completed) == 2 and [m['stopReason'] for m in completed] == ['toolUse','stop']
    assert all(m['api']==api and m['usage']['totalTokens']==122 for m in completed), completed
    assert completed[-1]['content'][0]['text'] == content
    print(api + ': two real HTTP POSTs, streamed tool, UTF-8 file result and usage OK (loopback).')


def mcp_case(binary, root):
    work = root/'mcp-project'
    work.mkdir()
    marker = work/'started'
    settings = env(root)
    script = root/'fixture.json'
    script.write_text(json.dumps([{'calls':[call('mcp__local__greet',{'name':'Bee'},'m1')]}, {'text':'finished'}]))
    config_file = root/'local-tools.json'
    fixture = Path(__file__).with_name('mcp_fixture.py').resolve(strict=True)
    config_file.write_text(json.dumps({'mcpServers':{'local':{'command':'/usr/bin/python3','args':['-I','-B',str(fixture)],'timeout':3}}}))
    settings['PI_BLOOD_MCP_CONFIG'] = str(config_file)
    base = [binary,*[item for item in FLAGS if item!='--no-mcp'],'--no-session','--fixture',str(script),'--mode','json']
    for deny in (['--no-mcp'], ['--no-tools'], ['--tools','read']):
        results = records(run([*base,*deny,'hello'],work,settings).stdout)
        done, = [evt for evt in results if evt['type']=='tool_execution_end']
        assert done['isError'] and not marker.exists(), (deny, done)
    for tool_filter in ([], ['--tools','mcp__local__greet']):
        results = records(run([*base,*tool_filter,'hello'],work,settings).stdout)
        done, = [evt for evt in results if evt['type']=='tool_execution_end']
        assert not done['isError'], done
        assert done['result']['content'] == [{'type':'text','text':'hello Bee'}], done
    assert marker.read_text().splitlines()==['initialize','initialize']*2
    print('MCP stdio: real process initialize/list/call, explicit selection and no launch when disabled OK.')


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('binary', type=Path)
    parser.add_argument('parts', nargs='*')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='pi-adaptors-') as d:
        cli = args.binary.resolve(strict=True)
        for kind in args.parts or ('openai-responses','anthropic-messages','mcp'):
            if kind == 'mcp':
                mcp_case(cli,Path(d))
            else:
                model_case(cli,Path(d),kind)
