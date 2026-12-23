"use client";

// Full-height chat page connected to the "default" agent (our ADK backend).
import { CopilotChat } from "@copilotkit/react-core/v2";

export default function Home() {
  return (
    <main className="flex h-screen flex-col">
      <CopilotChat agentId="default" className="flex-1 min-h-0" />
    </main>
  );
}
