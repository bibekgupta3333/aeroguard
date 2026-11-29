import { parseRunMessage, type RunMessage } from "./contract";

export type Connection = "idle" | "connecting" | "connected" | "disconnected";

type SocketEvents = {
  onConnection: (status: Connection) => void;
  onMessage: (message: RunMessage) => void;
  onProtocolError: () => void;
};

export class RunSocketClient {
  constructor(
    private readonly base: URL,
    private readonly open = (url: URL) => new WebSocket(url),
  ) {}

  connect(runId: string, events: SocketEvents) {
    const url = new URL(`/ws/run/${encodeURIComponent(runId)}`, this.base);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    events.onConnection("connecting");
    let socket: WebSocket;
    try {
      socket = this.open(url);
    } catch {
      events.onConnection("disconnected");
      return () => {};
    }

    let disposed = false;
    socket.onopen = () => events.onConnection("connected");
    socket.onclose = () => {
      if (!disposed) events.onConnection("disconnected");
    };
    socket.onerror = () => events.onConnection("disconnected");
    socket.onmessage = ({ data }) => {
      let message: RunMessage;
      try {
        if (typeof data !== "string") throw new Error("Expected a text frame");
        message = parseRunMessage(JSON.parse(data));
      } catch {
        events.onProtocolError();
        return;
      }
      events.onMessage(message);
    };
    return () => {
      disposed = true;
      socket.onopen = socket.onclose = socket.onerror = socket.onmessage = null;
      socket.close();
    };
  }
}
