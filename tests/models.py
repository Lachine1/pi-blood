"""Host-free RPC model discovery, model switches and non-secret public metadata."""

from pathlib import Path
import sys
import tempfile

from control import Rpc
from flow import FLAGS,env,run


def exercise(binary,root):
    settings=env(root)
    marker='local-only-pricing-test'
    settings['OPENAI_API_KEY']=marker
    catalog=run([binary,*FLAGS,'--list-models'],root,settings).stdout.decode().splitlines()
    assert len(catalog)==len(set(catalog))==477 and not any(marker in row for row in catalog)
    assert {row.split('/')[0] for row in catalog}=={'openai','anthropic','openrouter','groq','deepseek','xai'}
    params=[binary,*FLAGS,'--models','openai/gpt-4o-mini,openai/gpt-4.1','--session-dir',str(root/'sessions')]
    with Rpc(params,root,settings) as rpc:
        choices=rpc.command('get_available_models')['models']
        assert [m['id'] for m in choices]==['gpt-4o-mini','gpt-4.1']
        assert rpc.command('get_state')['model']['id']=='gpt-4o-mini'
        result=rpc.command('cycle_model')
        assert result['isScoped'] and result['model']['id']=='gpt-4.1',result
        assert rpc.command('get_state')['model']['api']=='openai-responses'
        rpc.command('set_model',provider='anthropic',modelId='claude-sonnet-4-6',success=False)
        rpc.command('set_thinking_level',level='medium')
        state=rpc.command('get_state')
        assert marker not in str(rpc.history)
    log=Path(state['sessionFile'])
    assert marker not in log.read_text()
    with Rpc([binary,*FLAGS,'--session',str(log)],root,settings) as rpc:
        current=rpc.command('get_state')
        assert current['model']['id']=='gpt-4.1' and current['thinkingLevel']=='medium',current
    with Rpc([binary,*FLAGS,'--session',str(log),'--model','openai/gpt-4o-mini','--thinking','off'],root,settings) as rpc:
        current=rpc.command('get_state')
        assert current['model']['id']=='gpt-4o-mini' and current['thinkingLevel']=='off', current
    print('Model control: 477 unique offline records, scoped cycling, endpoint guard, saved model, explicit override and no key disclosure OK.')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='pib-model-') as tmp:
        exercise(Path(sys.argv[1]).resolve(strict=True), Path(tmp))
