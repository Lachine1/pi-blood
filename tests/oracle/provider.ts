// Isolated test-only provider. The official Pi CLI runs its real read tool in a temporary cwd.
import { fauxProvider, fauxAssistantMessage, fauxToolCall } from '@earendil-works/pi-ai';
export default function (pi) {
  const scripted = fauxProvider({provider:'portfixture', models:[{id:'offline',reasoning:false}], tokenSize:{min:5,max:5}});
  scripted.setResponses([
    fauxAssistantMessage(fauxToolCall('read', {path:'note.txt'}, {id:'read-1'}), {stopReason:'toolUse'}),
    context => {
      const m = context.messages.at(-1);
      if (m?.role !== 'toolResult' || m.toolCallId !== 'read-1' || m.isError || m.content[0]?.type !== 'text') throw new Error('Missing read result');
      return fauxAssistantMessage(m.content[0].text.trim());
    },
  ]);
  pi.registerProvider(scripted.provider);
}
