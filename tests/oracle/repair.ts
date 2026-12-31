// Pi's test-only adapter. The test requires the actual failing test output before it will act.
import { fauxProvider, fauxAssistantMessage, fauxToolCall } from '@earendil-works/pi-ai';
export default function (pi) {
  const provider = fauxProvider({provider:'portfixture', models:[{id:'offline',reasoning:false}], tokenSize:{min:5,max:5}});
  const call = (name, args, id) => fauxAssistantMessage(fauxToolCall(name, args, {id}), { stopReason:'toolUse' });
  const checked = (ctx, id, error = false) => {
    const msg = ctx.messages.at(-1);
    if (msg?.role !== 'toolResult' || msg.toolCallId !== id || !!msg.isError !== error) throw new Error(`Bad tool result: ${id}`);
    return msg.content[0]?.text ?? '';
  };
  provider.setResponses([
    call('bash', {command:'bash check.sh'}, 'fail'),
    ctx => {
      if (!checked(ctx,'fail',true).includes('expected green')) throw new Error('No initial failure');
      return call('read', {path:'color.txt'}, 'source');
    },
    ctx => call('edit', {path:'color.txt',edits:[{oldText:checked(ctx,'source').trim(),newText:'green'}]}, 'patch'),
    ctx => { checked(ctx,'patch'); return call('bash',{command:'bash check.sh'}, 'pass'); },
    ctx => fauxAssistantMessage(checked(ctx,'pass').trim()),
  ]);
  pi.registerProvider(provider.provider);
}
