"use client";

// Wraps the app in CopilotKit so chat components can reach the runtime.
// CopilotKitProvider, not CopilotKit: that one ignores renderCustomMessages.
import { CopilotKitProvider } from "@copilotkit/react-core/v2";
import "@copilotkit/react-core/v2/styles.css";
import { customMessageRenderers } from "./agent-status";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <CopilotKitProvider
      runtimeUrl="/api/copilotkit"
      useSingleEndpoint={false}
      renderCustomMessages={customMessageRenderers}
      enableInspector={false} // a developer tool that sends telemetry from the browser
    >
      {children}
    </CopilotKitProvider>
  );
}
