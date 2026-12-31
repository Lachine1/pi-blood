"""Exercise real resource files, trust, separate argv turns, and the no-Node launch path."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

from flow import FLAGS, env, run
from parity import records


def exercise(binary, root):
    work=root/'workspace'
    work.mkdir()
    cfg=work/'.pi'
    prompts=cfg/'prompts'
    prompts.mkdir(parents=True)
    (cfg/'settings.json').write_text(json.dumps({'prompts':['!**/disabled.md']}))
    (prompts/'disabled.md').write_text('must not run: $1')
    (prompts/'review.md').write_text('inspect $1')
    (work/'AGENTS.md').write_text('trusted instructions')
    (work/'details.txt').write_text('first message only')
    fixture=root/'script.json'
    fixture.write_text(json.dumps([{'text':'A'},{'text':'B'},{'text':'C'}]))
    envs=env(root)
    empty=root/'no-executables'
    empty.mkdir()
    envs['PATH']=str(empty)
    assert shutil.which('node',path=envs['PATH']) is None
    base=[binary,'--offline','-ne','--no-mcp','--fixture',str(fixture),'--no-session']
    for trust in (True,False):
        trustflag='--approve' if trust else '--no-approve'
        res=run([*base,trustflag,'--mode','json','@details.txt','one','/review docs','/disabled docs'],work,envs)
        events=records(res.stdout)
        assert sum(e['type']=='agent_settled' for e in events)==3
        messages=[e['message'] for e in events if e['type']=='message_end']
        users=[m['content'][0]['text'] for m in messages if m['role']=='user']
        assert len(users)==3 and 'first message only' in users[0] and users[0].endswith('one'),users
        assert users[1].strip()==('inspect docs' if trust else '/review docs'), users
        assert users[2]=='/disabled docs',users
        assert ('trusted instructions' in str(messages)) == trust
        assert 'must not run' not in str(messages)
    assert run([*base,'-p','one','two','three'],work,envs).stdout == b'C\n'
    (work/'note.txt').write_text('CJK 猫 and π 🧪\n')
    opts=[binary,*FLAGS,'--no-session','--tools','read','--model','portfixture/offline','-p','read note.txt']
    assert run(opts,work,envs).stdout=='CJK 猫 and π 🧪\n'.encode()
    if shutil.which('strace'):
        trace=root/'exec.trace'
        traced=run([shutil.which('strace'),'-f','-qq','-e','trace=execve,execveat','-o',str(trace),*opts],work,envs)
        starts=[line for line in trace.read_text().splitlines() if 'execve' in line]
        assert len(starts)==1 and str(binary) in starts[0],starts
        assert traced.stdout=='CJK 猫 and π 🧪\n'.encode()
        print('Process trace: one execve (pi-blood); no Node, Pi, shell or helper in native read path.')
    assert not (root/'home'/'agent'/'sessions').exists()
    print('Prompt handling: trusted-only resources, negative globs, @file on first of three independent prompts, final-only print and empty PATH OK.')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('binary',type=Path)
    a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='pib-resources-') as d:
        exercise(a.binary.resolve(strict=True),Path(d))
