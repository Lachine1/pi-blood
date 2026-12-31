"""Run Pi and the port in private tmux PTYs and compare actual terminal cells.

No default tmux server, user's shell configuration or live model is used.
The default gate checks semantic milestones + reports geometry differences;
--exact also fails on any difference in captured rows/cursor/scrollback.
"""

import argparse
import difflib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from flow import FLAGS, env
from parity import ROOT


class Terminal:
    def __init__(self, where, work, argv):
        self.env = env(where)
        self.env.update(TERM='xterm-256color', COLORTERM='truecolor', LC_ALL='C.UTF-8')
        self.base = ['tmux', '-S', str(where/'mux'), '-f', '/dev/null']
        self.start = ['new-session','-d','-s','check','-x','96','-y','28','-c',str(work),'--',*map(str,argv)]

    def mux(self,*args,check=True):
        proc = subprocess.run([*self.base,*args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,env=self.env,timeout=6)
        if check and proc.returncode:
            raise AssertionError((args,proc.returncode,proc.stderr.decode(errors='replace')[-350:]))
        return proc.stdout.decode('utf-8',errors='strict')

    def __enter__(self):
        self.mux(*self.start)
        self.mux('set-option','-t','check','status','off')
        return self

    def __exit__(self,*_):
        self.mux('kill-server',check=False)

    def send(self, value):
        self.mux('send-keys','-t','check:0.0','-H',*[f'{byte:02x}' for byte in value])

    def frame(self):
        lines=self.mux('capture-pane','-p','-t','check:0.0','-S','-').split('\n')[:-1]
        info = self.mux('display-message','-p','-t','check:0.0',
                        '#{alternate_on} #{cursor_x} #{cursor_y} #{history_size} #{pane_width} #{pane_height}').strip()
        values=list(map(int,info.split()))
        return {'rows':lines,'alternate':values[0], 'cursor':values[1:3], 'history':values[3], 'size':values[4:]}

    def until(self, condition, label, timeout=8):
        end = time.monotonic()+timeout
        while True:
            frame = self.frame()
            if condition(frame,'\n'.join(frame['rows'])):
                # Capture only settled cells, not an intermediate streaming repaint.
                time.sleep(.12)
                frame = self.frame()
                if condition(frame,'\n'.join(frame['rows'])):
                    return frame
            if time.monotonic() > end:
                raise AssertionError((label,frame))
            time.sleep(.035)


def transcript(binary, workspace, home, mode, official):
    home.mkdir()
    pre = [binary,*FLAGS,'--no-session','--model','portfixture/offline','--tools','read','--tui-mode',mode]
    if official:
        release = next(d for d in binary.parents if d.name=='pi-coding-agent')
        assert json.loads((release/'package.json').read_text())['version']=='1.12.0'
        modules=next(d for d in release.parents if d.name=='node_modules')
        (home/'node_modules').symlink_to(modules,target_is_directory=True)
        ext=home/'provider.ts'
        shutil.copyfile(ROOT/'tests/oracle/provider.ts',ext)
        pre += ['-e',ext]
    with Terminal(home,workspace,pre) as term:
        ready=term.until(lambda _,s:'offline' in s and 'ctrl+' in s.lower(),'startup')
        assert ready['alternate']==int(mode=='fullscreen'),ready
        draft='quote the note 猫 🧪'
        term.send(('\x1b[200~'+draft+'\x1b[201~').encode())
        typed=term.until(lambda _,s: draft in s,'paste')
        term.mux('resize-window','-t','check:0','-x','72','-y','21')
        small=term.until(lambda f,s:f['size']==[72,21] and draft in s,'resize')
        term.send(b'\r')
        # Pi's collapsed read shows the path, not the body. The path is not
        # in the prompt: require it independently from the echoed answer.
        done=term.until(lambda f,s: 'note.txt' in s and [r.strip() for r in f['rows']].count('VIEW-RESULT')==1
                        and 'interrupting' not in s.lower() and 'working' not in s.lower(),'file and answer')
        assert all(f['alternate']==ready['alternate'] for f in (typed,small,done))
        assert typed['cursor'][0]==small['cursor'][0] and typed['cursor'][0]>ready['cursor'][0]
        term.send(b'\x04')
        deadline=time.monotonic()+5
        while term.mux('list-panes','-t','check','-F','#{pane_id}',check=False).strip():
            if time.monotonic()>=deadline:
                raise AssertionError(('Ctrl-D left terminal running',term.frame()))
            time.sleep(.05)
    return {'startup':ready,'paste':typed,'resize':small,'result':done}


def compare(opt):
    binary=opt.binary.resolve(strict=True)
    reference=opt.reference.resolve(strict=True)
    differences=[]
    with tempfile.TemporaryDirectory(prefix='pt-') as tmp:
        root=Path(tmp)
        work=root/'project'
        work.mkdir()
        (work/'note.txt').write_text('VIEW-RESULT\n',encoding='utf-8')
        for mode in ('fullscreen','regular'):
            upstream=transcript(reference,work,root/(mode+'-pi'),mode,True)
            native=transcript(binary,work,root/(mode+'-blood'),mode,False)
            for stage,expected in upstream.items():
                actual=native[stage]
                assert expected['size']==actual['size'] and actual['alternate']==expected['alternate']
                if expected!=actual:
                    differences.append((mode,stage))
                eq=sum(a==b for a,b in zip(expected['rows'],actual['rows']))
                total=max(len(expected['rows']),len(actual['rows']))
                geom=' / '.join(f"{f['cursor']} h={f['history']}" for f in (expected,actual))
                print(f'{mode:10} {stage:7}: {eq}/{total} identical rows; cursor + scrollback Pi/Blood: {geom}')
                if opt.diff and stage in ('startup','result'):
                    print('\n'.join(difflib.unified_diff(expected['rows'],actual['rows'],fromfile='Pi',tofile='Blood',lineterm='',n=1)))
    print('Terminal behavior: both modes entered the right buffer, pasted CJK/emoji, resized, read the file, displayed its result and exited.')
    if differences:
        print('Non-identical screen snapshots:', ', '.join('-'.join(pair) for pair in differences))
        if opt.exact:
            raise AssertionError('Full cell parity is not established')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('binary',type=Path)
    p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--diff',action='store_true')
    p.add_argument('--exact',action='store_true')
    compare(p.parse_args())
