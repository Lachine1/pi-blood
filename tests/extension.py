"""Drive the explicit extension host through the actual executable, not an in-process double."""

import json
from pathlib import Path
import sys
import tempfile
import time

from control import Rpc
from flow import FLAGS, call, env, run
from parity import records


FACTORY = r'''
import { appendFileSync, writeFileSync } from 'node:fs';
export default (pi: any) => {
  if (process.env.OPENAI_API_KEY) throw new Error('unexpected environment');
  console.log('ordinary output must not be treated as JSONL');
  appendFileSync('loads', process.pid+'\n');
  pi.on('tool_call', (ev: any) => {
    appendFileSync('seen', ev.toolName+'\n');
    if (ev.toolName === 'write') return {block:true,reason:'read project only'};
  });
  pi.registerCommand('say',{handler:(arg: string,ctx: any) => ctx.ui.notify('notice '+arg)});
  pi.registerTool({name:'fixture_echo',description:'Fixture tool',executionMode:'sequential',
    parameters:{type:'object',properties:{text:{type:'string'}},required:['text']},
    execute:async (id: string,params: any) => {
      if (params.text === 'pause') {
        writeFileSync('paused','yes');
        await new Promise(resolve=>setTimeout(resolve,20000));
      }
      return {content:[{type:'text',text:'echo '+params.text}], details:{call:id}};
    }
  });
};
'''


def exercise(binary, root):
    work = root/'isolated'
    work.mkdir()
    envs = env(root)
    envs['OPENAI_API_KEY'] = 'fixture-only'
    ext = work/'explicit fixture.ts'
    ext.write_text(FACTORY, encoding='utf-8')
    # No ambient project extension discovery, including on --approve.
    ambient = work/'.pi/extensions'
    ambient.mkdir(parents=True)
    (ambient/'test.ts').write_text(FACTORY, encoding='utf-8')
    fixture = root/'turns.json'
    fixture.write_text('[{"text":"none"}]', encoding='utf-8')
    base = [binary,*FLAGS,'--fixture',str(fixture),'--no-session']
    assert run([*base,'-a','-p','sanity'],work,envs).stdout == b'none\n'
    assert not (work/'loads').exists()
    first = {'calls':[call('write', {'path':'never','content':'blocked'},'w'),
                      call('fixture_echo', {'text':'猫'},'e')]}
    fixture.write_text(json.dumps([first,{'text':'done'},first,{'text':'reloaded'},
                       {'calls':[call('fixture_echo',{'text':'pause'},'wait')]}]))
    # Pi's -ne disables discovery, not explicit -e paths.
    with Rpc([*base,'-e',str(ext),'-e',str(ext)],work,envs) as rpc:
        for iteration in (1,2):
            if iteration==2:
                ext.write_text(FACTORY.replace("'echo '","'after '"), encoding='utf-8')
                assert rpc.command('prompt',message='/reload')['disposition']=='handled'
            commands = rpc.command('get_commands')['commands']
            assert [cmd['name'] for cmd in commands if cmd['source']=='extension'] == ['say']
            assert rpc.command('prompt',message='/say 友')['disposition']=='handled'
            assert any(m.get('method')=='notify' and m.get('message')=='notice 友' for m in rpc.history)
            start = len(rpc.history)
            assert rpc.command('prompt',message='exercise tools')['disposition']=='started'
            assert not rpc.wait('agent_settled')['aborted']
            results = [e for e in rpc.history[start:] if e['type']=='tool_execution_end']
            assert len(results)==2, results
            denied, echoed = results
            assert denied['isError'] and 'durationMs' not in denied
            assert denied['result']['content'][0]['text']=='read project only'
            assert not (work/'never').exists()
            assert not echoed['isError'] and echoed['result']['details']=={'call':'e'}
            assert echoed['result']['content'][0]['text']==('echo 猫' if iteration==1 else 'after 猫')
            assert (work/'seen').read_text().splitlines()==['write','fixture_echo']*iteration
            assert len((work/'loads').read_text().splitlines())==iteration
        rpc.command('prompt',message='pause')
        rpc.wait('tool_execution_start')
        deadline = time.monotonic()+2
        while not (work/'paused').exists() and time.monotonic()<deadline:
            time.sleep(0.01)
        assert (work/'paused').exists()
        rpc.command('abort')
        assert rpc.wait('agent_settled',timeout=3)['aborted']
        assert 'fixture-only' not in str(rpc.history)
    for pid in (work/'loads').read_text().splitlines():
        assert not Path('/proc',pid).exists(), pid
    fixture.write_text(json.dumps([first,{'text':'done'}]))
    excluded = records(run([*base,'-e',str(ext),'--tools','read','--mode','json','test'],work,envs).stdout)
    assert [e['isError'] for e in excluded if e['type']=='tool_execution_end']==[True,True]
    assert not (work/'never').exists()
    onlyext = records(run([*base,'-e',str(ext),'--no-builtin-tools','--mode','json','test'],work,envs).stdout)
    assert [e['isError'] for e in onlyext if e['type']=='tool_execution_end']==[True,False]
    bad = root/'wrong.mjs'
    bad.write_text('export default pi => pi.registerTool({name:"read",description:"oops",parameters:{},execute(){}})')
    refusal = run([*base,'-e',str(bad),'-p','test'],work,envs,ok=False)
    assert b'reserved' in refusal.stderr.lower(), refusal.stderr
    print('Extensions: opt-in TS factory, blocked write, sequential custom tool, command notice, reload, live abort, reaping and allowlists OK.')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='pib-extensions-') as directory:
        exercise(Path(sys.argv[1]).resolve(strict=True), Path(directory))
