"""End-to-end tests for the additional key actions, using a private PTY."""

import json
from pathlib import Path
import sys
import tempfile
import time

from flow import FLAGS,call
from terminal_compare import Terminal


def exercise(cli, root):
    project=root/'test'
    project.mkdir()
    home=root/'ctrlp'
    home.mkdir()
    args=[cli,*FLAGS,'--no-session','--use-theme','light','--models','gpt-4o,gpt-4o-mini']
    with Terminal(home,project,args) as tty:
        tty.until(lambda _,s:'gpt-4o' in s and 'gpt-4o-mini' not in s,'initial scoped model')
        tty.send('UNSENT 猫'.encode())
        typed=tty.until(lambda _,s:'UNSENT 猫' in s,'draft')
        tty.send(b'\x10')
        changed=tty.until(lambda _,s:'gpt-4o-mini' in s,'Ctrl+P')
        assert 'UNSENT 猫' in '\n'.join(changed['rows']), 'cycling lost draft'
        assert changed['cursor'][0]==typed['cursor'][0]
        tty.send(b'\x03')
        tty.until(lambda _,s:'UNSENT' not in s,'clear')
        time.sleep(.56)
        tty.send(b'\x03')
        tty.until(lambda _,s:'gpt-4o-mini' in s,'expired Ctrl+C')
        tty.send(b'!!printf "SHELL-%s" 9000\r')
        tty.until(lambda _,s:'SHELL-9000' in s,'interactive Bash')
        tty.send(b'\x04')
    work=root/'queue'
    work.mkdir()
    fixture=root/'scenario.json'
    fixture.write_text(json.dumps([{'calls':[call('bash',{'command':'printf "WORK-%s" 123; sleep 15'},'long')]},
                                    {'text':'RESUMED-OK'}]))
    with Terminal(work,project,[cli,*FLAGS,'--session-dir',str(work/'sessions'),'--fixture',str(fixture)]) as tty:
        tty.until(lambda _,s:'offline' in s,'test model')
        tty.send(b'start\r')
        tty.until(lambda _,s:'WORK-123' in s,'running tool')
        tty.send('later 猫\r'.encode())
        tty.until(lambda _,s:'later 猫' in s and 'Steering' in s,'steering queued')
        tty.send(b'draft')
        tty.until(lambda _,s:'draft' in s,'typing')
        tty.send(b'\x1b')
        tty.until(lambda _,s:'later 猫' in s and 'draft' in s and 'Steering' not in s and 'aborted' in s.lower(),'Escape recovered draft',timeout=3)
        tty.send(b'\r')
        tty.until(lambda _,s:'RESUMED-OK' in s,'submit restored draft')
        tty.send(b'\x04')
        log,=(work/'sessions').glob('*.jsonl')
        entries=[json.loads(line) for line in log.read_text().splitlines()]
        users=[e['message']['content'][0]['text'] for e in entries if e.get('message',{}).get('role')=='user']
        assert users==['start','later 猫\n\ndraft'],users
    print('PTY controls: scoped model cycling without losing the draft, expired Ctrl+C, !!, Escape restore and no duplicate steering OK.')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='pt-') as tmp:
        exercise(Path(sys.argv[1]).resolve(strict=True),Path(tmp))
