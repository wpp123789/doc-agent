"use client";

// Introduction, upload bar (only if turned on) and a full-height chat connected to the "default" agent (our ADK backend).
import { CopilotChat } from "@copilotkit/react-core/v2";
import { AgentStatusProvider, StatusCursor } from "./agent-status";
import { DemoIntro } from "./demo-intro";
import { UploadButton } from "./upload-button";

// Set at build time. The backend has its own switch, ENABLE_UPLOAD: this only hides the button.
const ENABLE_UPLOAD = process.env.NEXT_PUBLIC_ENABLE_UPLOAD === "true";

export default function Home() {
  return (
    <main className="flex h-screen flex-col">
      <DemoIntro />
      {ENABLE_UPLOAD && <UploadButton />}
      <AgentStatusProvider>
        <CopilotChat
          agentId="default"
          className="flex-1 min-h-0"
          messageView={{ cursor: StatusCursor }}
        />
      </AgentStatusProvider>
    </main>
  );
}
