export type Me = { tenant: string; role: string; user: string; source: string; model_enabled: boolean; models?: { id: string; name: string }[]; prompts: string[] };
export type Status = 'queued' | 'running' | 'waiting' | 'completed' | 'failed' | 'cancelled';
export type Result = { columns: string[]; rows: (string | number | boolean | null)[][]; numeric: number[]; elapsed_ms: number; truncated: boolean };
export type Output = {
  type?: 'approval' | 'clarification' | 'paused'; question?: string; interrupt_id?: string; message?: string;
  sql?: string; metric?: string; result?: Result; report?: string; tokens?: number; verified?: boolean; intent?: { grain?: string; steps?: string[] }; result_fingerprint?: string;
};
export type Job = { id: string; question: string; mode: string; model_profile?: string; waiting_type?: Output["type"]; owner_id: string; status: Status; output?: Output; created_at: string };
export type RunEvent = { id: number; kind: string; created_at: string; payload: { node?: string; sql?: string; tables?: string[]; action?: string; actor?: string; error_code?: string; feedback?: string; node_ms?: number; model_call?: { model: string; stage: string; elapsed_ms?: number; total_tokens?: number }; candidates?: { candidate?: number; attempt?: number; sql?: string; status: string; error?: string; warnings?: string[] }[] } };
export type Catalog = {
  source: string; schema: string; metrics: Record<string, string>;
  tables: { name: string; description?: string; columns: { name: string; type: string; nullable: boolean; description?: string }[] }[];
  relationships: { source: string; target: string; definition: string }[];
};

export async function api<T>(token: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { Authorization: 'Bearer ' + token, ...(init?.body ? { 'Content-Type': 'application/json' } : {}), ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : 'Request failed (' + response.status + ').');
  }
  return (response.headers.get('content-type')?.includes('application/json') ? await response.json() : await response.text()) as T;
}

export async function streamEvents(token: string, id: string, signal: AbortSignal, receive: (event: RunEvent) => void, connection: (message: string) => void) {
  let cursor = 0;
  while (!signal.aborted) {
    try {
      const res = await fetch('/api/jobs/' + id + '/events', {
        headers: { Authorization: 'Bearer ' + token, 'Last-Event-ID': String(cursor) }, signal,
      });
      if (res.status === 401 || res.status === 404) {
        connection('This run is unavailable.');
        return;
      }
      if (!res.ok || !res.body) throw new Error('Stream unavailable');
      connection('');
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = '';
      while (!signal.aborted) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += value;
        let boundary = buffer.indexOf('\n\n');
        while (boundary >= 0) {
          const data = buffer.slice(0, boundary).split('\n').find(line => line.startsWith('data: '));
          buffer = buffer.slice(boundary + 2);
          if (data) {
            const event = JSON.parse(data.slice(6)) as RunEvent;
            cursor = event.id;
            receive(event);
            if (['completed', 'failed', 'cancelled'].includes(event.kind)) {
              await reader.cancel();
              return;
            }
          }
          boundary = buffer.indexOf('\n\n');
        }
      }
    } catch {
      if (signal.aborted) return;
    }
    if (!signal.aborted) {
      connection('Reconnecting to run events…');
      await new Promise(resolve => setTimeout(resolve, 1000));
    }
  }
}
