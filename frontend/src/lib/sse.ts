// Reads a server-sent-events response (`data: {json}` lines) and calls `onEvent` for each message.
export async function readSse<T = Record<string, unknown>>(res: Response, onEvent: (ev: T) => void): Promise<void> {
  if (!res.body) throw new Error('Réponse vide.');
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i + 2);
      for (const line of block.split('\n')) {
        if (!line.startsWith('data:')) continue;
        try { onEvent(JSON.parse(line.slice(5).trim()) as T); } catch { /* ignore a malformed line */ }
      }
    }
  }
}
