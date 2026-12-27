// CopilotKit runtime: receives requests from the chat UI and forwards
// them to the ADK backend over the AG-UI protocol.
import "../../../disable-telemetry"; // must stay the first import
import { HttpAgent } from "@ag-ui/client";
import {
  CopilotRuntime,
  InMemoryAgentRunner,
  createCopilotEndpoint,
} from "@copilotkit/runtime/v2";
import { handle } from "hono/vercel";
import { ADK_AG_UI_URL, BACKEND_SHARED_SECRET, visitorIp } from "../../../server-config";

// Seconds: a sleeping backend needs about one minute to start, an answer up to one more.
export const maxDuration = 300;

const runtime = new CopilotRuntime({
  // "default" is the agent id the chat UI talks to. Created per request, for the visitor's IP.
  agents: ({ request }) => ({
    default: new HttpAgent({
      url: ADK_AG_UI_URL,
      headers: {
        Authorization: `Bearer ${BACKEND_SHARED_SECRET}`,
        "X-Visitor-IP": visitorIp(request),
      },
    }),
  }),
  // Don't pass on any header from the browser (by default, CopilotKit forwards "x-..." headers).
  forwardHeaders: { deny: ["authorization"], denyPrefixes: ["x-"] },
  runner: new InMemoryAgentRunner(),
});

// A Hono app that serves every /api/copilotkit/* path.
const app = createCopilotEndpoint({ runtime, basePath: "/api/copilotkit" });

export const GET = handle(app);
export const POST = handle(app);
export const PATCH = handle(app);
export const DELETE = handle(app);
