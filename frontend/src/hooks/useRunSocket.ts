import { useEffect, useState } from "react";
import type { RunSocketClient } from "../services/runSocket";
import { useRunStore } from "../store/runStore";

export function useRunSocket(client: RunSocketClient) {
  const run = useRunStore((state) => state.run);
  const ended = useRunStore((state) => state.ended);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!run || run.replay || ended) return;
    return client.connect(run.id, {
      onConnection: (status) => useRunStore.getState().setConnection(status),
      onMessage: (message) => useRunStore.getState().ingest(run.id, message),
      onProtocolError: () => useRunStore.getState().setProtocolError(),
    });
  }, [client, run, ended, attempt]);

  return () => {
    useRunStore.getState().resetStream();
    setAttempt((count) => count + 1);
  };
}
