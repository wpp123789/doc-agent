// CopilotKit runtime: receives requests from the chat UI and forwards
// them to the ADK backend over the AG-UI protocol.
import { HttpAgent } from "@ag-ui/client";
import {
  CopilotRuntime,
  InMemoryAgentRunner,
  createCopilotEndpoint,
} from "@copilotkit/runtime/v2";
import { handle } from "hono/vercel";

// Where the Python backend's AG-UI endpoint lives.
const ADK_AG_UI_URL = process.env.ADK_AG_UI_URL ?? "http://localhost:8000/ag-ui";

const runtime = new CopilotRuntime({
  // "default" is the agent id the chat UI talks to.
  agents: { default: new HttpAgent({ url: ADK_AG_UI_URL }) },
  runner: new InMemoryAgentRunner(),
});

// A Hono app that serves every /api/copilotkit/* path.
const app = createCopilotEndpoint({ runtime, basePath: "/api/copilotkit" });

export const GET = handle(app);
export const POST = handle(app);
export const PATCH = handle(app);
export const DELETE = handle(app);
