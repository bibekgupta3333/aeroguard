import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { ApiClient } from "./services/api";
import { RunSocketClient } from "./services/runSocket";
import "./styles.css";

const apiBase = import.meta.env.VITE_API_BASE_URL || "";
const api = new ApiClient(apiBase.replace(/\/$/, ""));
const socket = new RunSocketClient(
  new URL(apiBase || window.location.origin, window.location.origin),
);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App api={api} socket={socket} />
  </StrictMode>,
);
