"use client";

// Upload bar plus a full-height chat connected to the "default" agent (our ADK backend).
import { CopilotChat } from "@copilotkit/react-core/v2";
import { UploadButton } from "./upload-button";

export default function Home() {
  return (
    <main className="flex h-screen flex-col">
      <UploadButton />
      <CopilotChat agentId="default" className="flex-1 min-h-0" />
    </main>
  );
}
