"""Check the port inventory against the pinned monorepo and local behavior evidence.

The CSV is an inventory, not a progress meter. A mapping means at least one
related path was exercised. It does not close the TypeScript source or test file.
--generate only generates a NEW file from the original unannotated plan.
"""
from argparse import ArgumentParser
from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PIN = '145f6b3a1f9239e82e587ad60a17290227ae1b55'
BASE_SHA = 'a1b81ba1737b760c987d2c0d5e822946b8bfd65bc8f1f631ec410132f7f62a24'
PACKAGES = ('agent','ai','coding-agent','codemode','schema','mcp','telemetry','tui')
COLUMNS = 'start_here source_package kind upstream_path proposed_area status blood_path passing_case source_link'.split()


def links():
    records = {}

    def area(pkg, path, test, src='', cases=''):
        for role, names, suffix in [('src',src,'.ts'),('test',cases,'.test.ts')]:
            for name in names.split():
                upstream = f'packages/{pkg}/{role}/{name}{suffix}'
                if upstream in records:
                    raise ValueError('duplicate mapping: '+upstream)
                records[upstream] = ('pkg/'+path+'.blood',test)

    area('agent','piagent/loop','pkg/piagent/loop_tests.blood','agent agent-loop','agent-loop agent')
    area('agent','piwire/wire','pkg/piwire/wire_tests.blood','types')
    area('agent','pi/worker','tests/flow.py','stream-fn')
    area('ai','piwire/wire','pkg/piwire/wire_tests.blood','types')
    area('ai','piagent/fixture','tests/parity.py','providers/faux','faux-provider')
    area('ai','piagent/loadout','pkg/piagent/replay_tests.blood','utils/transcript')
    area('ai','piai/complete','tests/flow.py','api/openai-completions','streaming-tool-arguments')
    area('ai','piai/request','pkg/piai/request_tests.blood',cases='openai-completions-empty-tools')
    area('ai','piai/chat','pkg/piai/boundary_tests.blood','utils/openrouter-finish-reason')
    area('ai','piai/transport','pkg/piai/transport_tests.blood',cases='openai-completions-retry')
    area('ai','piai/reasoning','pkg/piai/chat_tests.blood','api/openai-completions-reasoning','openai-completions-reasoning-details openai-completions-reasoning-opaque')
    area('ai','piai/usage','pkg/piai/chat_tests.blood',cases='openrouter-cost')
    area('ai','pianthropic/complete','tests/adapters.py','api/anthropic-messages')
    area('ai','piresponses/complete','tests/adapters.py','api/openai-responses')
    area('ai','piresponses/stream','pkg/piresponses/stream_tests.blood','api/openai-responses-shared')
    area('ai','pi/pricing','pkg/pi/pricing_tests.blood','models','model-cost-tiers anthropic-cache-write-1h-cost')
    area('ai','picli/catalog','tests/models.py','model-catalog models.generated')
    for p in ('openai','anthropic','groq','xai','openrouter','deepseek'):
        area('ai','picli/catalog_generated','pkg/picli/catalog_tests.blood',f'providers/{p}.models')
    area('ai','pishell/tools','pkg/pishell/search_tests.blood','utils/validation')
    area('schema','pishell/tools','pkg/pishell/bash_tests.blood','coerce','coerce')
    area('schema','piagent/tools','pkg/piagent/loop_tests.blood','validator')
    ca='coding-agent'
    area(ca,'pi/main','tests/prompts.py','main modes/print-mode')
    area(ca,'pi/driver','tests/parity.py','modes/json-event core/agent-session-runtime')
    area(ca,'pi/worker','tests/flow.py','core/agent-session')
    area(ca,'piagent/jsonl','pkg/piagent/jsonl_tests.blood','modes/rpc/jsonl','rpc-jsonl')
    area(ca,'pi/rpc','tests/control.py','modes/rpc/rpc-mode modes/rpc/rpc-types','rpc rpc-prompt-response-semantics')
    area(ca,'pi/compact','tests/compact.py','core/compaction/compaction','compaction agent-session-compaction')
    area(ca,'pi/compact','tests/compact_abort.py',cases='suite/regressions/9340-9777-auto-compaction-cancellation')
    area(ca,'pi/export','tests/export_session.py','core/export-html/index')
    area(ca,'pistore/session','tests/control.py','core/session-manager')
    area(ca,'pistore/store','pkg/pistore/store_tests.blood',cases='session-manager/load-entries session-manager/file-operations session-manager/migration session-manager/save-entry')
    area(ca,'pistore/session','pkg/pistore/session_tests.blood',cases='session-manager/custom-session-id session-manager/labels session-manager/session-name')
    area(ca,'pistore/projection','pkg/pistore/projection_tests.blood',cases='session-manager/build-context session-context-edit session-manager/tree-traversal')
    area(ca,'pistore/fork','pkg/pistore/store_tests.blood',cases='suite/regressions/8989-fork-compaction-label-boundary')
    area(ca,'pi/messages','pkg/pi/messages_tests.blood','core/messages')
    area(ca,'pi/user_bash','tests/user_bash.py','core/bash-executor','suite/agent-session-bash-persistence')
    area(ca,'piagent/prompt','tests/prompts.py','core/system-prompt','system-prompt')
    area(ca,'picli/args','pkg/picli/args_tests.blood','cli/args cli/agent-dir-arg','args')
    area(ca,'picli/resources','tests/prompts.py','cli/file-processor cli/initial-message','initial-message')
    area(ca,'picli/settings','pkg/picli/resources_tests.blood','core/settings-manager core/project-trust core/trust-manager')
    area(ca,'picli/models','tests/models.py','core/model-registry core/model-resolver cli/list-models','model-resolver')
    area(ca,'picli/resources','pkg/picli/resources_tests.blood','core/resource-loader core/skills core/package-manager','skills')
    area(ca,'picli/expand','pkg/picli/resources_tests.blood','core/prompt-templates','prompt-templates')
    area(ca,'pifiles/read','pkg/pifiles/read_tests.blood','core/tools/read core/tools/truncate','read-streaming')
    area(ca,'pifiles/paths','pkg/pifiles/files_tests.blood','core/tools/path-utils')
    area(ca,'pifiles/files','pkg/pifiles/files_tests.blood','core/tools/write')
    area(ca,'pifiles/edit','pkg/pifiles/edit_tests.blood','core/tools/edit')
    area(ca,'pifiles/match','pkg/pifiles/boundary_tests.blood','core/tools/edit-diff')
    area(ca,'pi/worker','tests/flow.py','core/tools/file-mutation-queue core/tools/index','file-mutation-queue tools')
    area(ca,'pishell/bash','pkg/pishell/bash_tests.blood','core/tools/bash','suite/regressions/11613-bash-timeout-after-shell-exit')
    area(ca,'pishell/spill','pkg/pishell/output_tests.blood','core/tools/output-accumulator','bash-executor-truncation')
    for tool, unit in [('find','find'),('grep','grep'),('ls','search')]:
        area(ca,'pishell/'+unit,'pkg/pishell/search_tests.blood','core/tools/'+tool)
    area(ca,'piext/host','pkg/piext/host_tests.blood','core/extensions/loader core/extensions/types')
    area(ca,'pi/extensions','tests/extension.py','core/extensions/runner')
    area(ca,'pi/adapters','tests/adapters.py','core/mcp-servers','suite/agent-session-mcp')
    area(ca,'pi/input','tests/interactive.py','core/keybindings modes/interactive/interactive-mode')
    area(ca,'piui/draw','tests/render_compare.py','modes/interactive/tui-renderer')
    area(ca,'piui/events','pkg/piui/rendering_tests.blood',' '.join('modes/interactive/components/'+x for x in ('assistant-message','tool-execution','user-message','branch-summary-message','compaction-summary-message')))
    area(ca,'piui/dock','pkg/piui/terminal_tests.blood','modes/interactive/components/footer')
    area(ca,'pi/display','pkg/pi/display_tests.blood',cases='footer-width')
    area(ca,'piui/transcript','tests/render_compare.py','core/tools/renderers/read')
    area(ca,'piui/rich','pkg/piui/rendering_tests.blood','modes/interactive/theme/theme')
    area(ca,'piui/system','pkg/piui/system_tests.blood','modes/interactive/theme/system-theme','system-theme')
    area(ca,'piui/terminal_colors','tests/vte_startup.py','modes/interactive/theme/theme-controller','theme-controller')
    area(ca,'pi/commands','tests/startup_compare.py','core/slash-commands')
    area('mcp','pimcp/client','pkg/pimcp/client_tests.blood','client protocol/jsonrpc','client')
    area('mcp','pimcp/config','pkg/pimcp/tools_tests.blood','config','config')
    area('mcp','pimcp/content','pkg/pimcp/tools_tests.blood','model-content output-limit protocol/content','model-content output-limit')
    area('mcp','pimcp/tools','pkg/pimcp/tools_tests.blood','naming','naming')
    area('mcp','pimcp/transport','pkg/pimcp/client_tests.blood','transports/stdio transports/lines transports/pipe','stdio lines pipe')
    area('tui','piui/editor','pkg/piui/editor_tests.blood','components/editor components/input autocomplete word-navigation undo-stack','editor input editor-history-keybindings undo-stack word-navigation')
    area('tui','piui/input','pkg/piui/editor_tests.blood','keys keybindings stdin-buffer','keys keybindings stdin-buffer')
    area('tui','piui/markdown','pkg/piui/rendering_tests.blood','components/markdown','markdown')
    area('tui','piui/cells','pkg/piui/cells_tests.blood','utils','visible-width slice-graphemes')
    area('tui','piui/draw','tests/render_compare.py','tui tui-alt-screen','tui-alt-screen tui-render')
    area('tui','piui/draw','tests/terminal_scroll.py','tui-main-screen')
    area('tui','piui/rich','tests/render_compare.py','colors')
    area('tui','piui/oklab','pkg/piui/system_tests.blood','oklab','colors')
    area('tui','piui/terminal_colors','pkg/piui/system_tests.blood','terminal-colors','terminal-colors')
    area('tui','piui/cells','pkg/piui/terminal_tests.blood',cases='wrap-ansi')
    area('tui','pi/input','tests/term.py','terminal','terminal exit-restore')
    return records


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def check(a):
    buf=a.path.read_bytes()
    reader=csv.DictReader(StringIO(buf.decode('utf-8'),newline=''))
    require(reader.fieldnames==COLUMNS,'unexpected columns')
    rows=list(reader)
    names={r['upstream_path'] for r in rows}
    require(len(rows)==len(names)==1356,'missing or duplicate paths')
    require(Counter(r['kind'] for r in rows)=={'source':660,'test':696},'wrong grouping')
    if a.upstream:
        def git(*args):
            return subprocess.check_output(['git','-C',a.upstream,*args],text=True)
        require(git('rev-parse','HEAD').strip()==PIN,'wrong Pi revision')
        globs=[f'packages/{p}/{g}' for p in PACKAGES for g in ('src/*.ts','test/*.test.ts')]
        require(set(git('ls-files','--',*globs).splitlines())==names,'inventory differs from pinned tracked paths')
    mapped=links()
    missing=mapped.keys()-names
    require(not missing, 'missing paths: '+str(sorted(missing)))
    if a.generate:
        require(sha256(buf).hexdigest()==BASE_SHA,'generation requires the original plan CSV')
    for row in rows:
        src=row['upstream_path']
        require(row['source_link']==f'https://github.com/earendil-works/pi/blob/{PIN}/{src}',src)
        require(src.split('/')[1]==row['source_package'] and row['source_package'] in PACKAGES,src)
        if src in mapped:
            dest,case=mapped[src]
            require((ROOT/dest).is_file() and (ROOT/case).is_file(),(src,dest,case))
            if a.generate:
                row.update(status='partial',blood_path=dest,passing_case=case)
            require(row['status']=='partial' and (row['blood_path'],row['passing_case'])==(dest,case),src)
        else:
            require(row['status']=='open' and not row['blood_path'] and not row['passing_case'],src)
    if a.generate:
        with a.generate.open('x',encoding='utf-8',newline='') as dst:
            w=csv.DictWriter(dst,fieldnames=COLUMNS,lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
    print('Port map: checked',len(rows),'unique pinned paths.',dict(Counter((r['kind'],r['status']) for r in rows)))


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('--path',type=Path,default=ROOT/'PORT-MAP.csv')
    p.add_argument('--generate',type=Path,help='new destination; requires the original unannotated CSV')
    p.add_argument('--upstream',type=Path,help='optional git checkout for a full inventory comparison')
    check(p.parse_args())
