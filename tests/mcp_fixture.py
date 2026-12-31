"""Harmless test-only single-tool stdio server for the executable integration gate."""

import json
import sys


def serve(request):
    command = request['method']
    if command == 'initialize':
        with open('started','a',encoding='utf-8') as f:
            f.write('initialize\n')
        return {'protocolVersion':'2025-06-18','capabilities':{'tools':{}},
                'serverInfo':{'name':'pi-blood-test','version':'1'}}
    if command == 'notifications/initialized':
        return None
    if command == 'tools/list':
        return {'tools':[{'name':'greet','description':'Test greeting',
                'inputSchema':{'type':'object','properties':{'name':{'type':'string'}},'required':['name']}}]}
    if command == 'tools/call':
        assert request['params']['name']=='greet'
        return {'content':[{'type':'text','text':'hello ' + request['params']['arguments']['name']}]}
    raise AssertionError(command)


if __name__=='__main__':
    for line in sys.stdin:
        message = json.loads(line)
        result = serve(message)
        if 'id' in message:
            print(json.dumps({'jsonrpc':'2.0','id':message['id'],'result':result}),flush=True)
