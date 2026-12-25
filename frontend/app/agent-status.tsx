"use client";

// Status and verification badge. The backend sends both as AG-UI shared state:
// { status: string, verification: Verification | null }
import {
  useAgent,
  type CopilotChatMessageView,
  type ReactCustomMessageRenderer,
} from "@copilotkit/react-core/v2";
import { createContext, useContext, type ComponentProps, type ReactNode } from "react";

type Verification = {
  action: "verified" | "corrected" | "abstained" | "skipped" | "failed";
  supported: number;
  total: number;
};

const StatusContext = createContext("");

// Wrap the chat in this. It has to be mounted before a run starts: AG-UI only notifies
// subscribers that existed at the start, and StatusCursor appears after that.
export function AgentStatusProvider({ children }: { children: ReactNode }) {
  const { agent } = useAgent({ agentId: "default" });
  return <StatusContext value={agent.state?.status ?? ""}>{children}</StatusContext>;
}

// Replaces CopilotChat's loading dot with what the agent is doing right now.
export function StatusCursor(props: ComponentProps<typeof CopilotChatMessageView.Cursor>) {
  const status = useContext(StatusContext);
  return (
    <div role="status" {...props} className="animate-pulse text-sm text-gray-500">
      {status || "Thinking..."}
    </div>
  );
}

function badge({ action, supported, total }: Verification) {
  const claims = `${supported}/${total} claims`;
  switch (action) {
    case "verified":
      return { text: `✓ Verified: ${claims}`, color: "bg-green-100 text-green-800" };
    case "corrected":
      return { text: `Corrected: ${claims} supported`, color: "bg-amber-100 text-amber-800" };
    case "abstained":
      return { text: "Could not verify", color: "bg-red-100 text-red-800" };
    default:
      return null; // nothing to verify, e.g. a greeting
  }
}

type RendererProps = ComponentProps<NonNullable<ReactCustomMessageRenderer["render"]>>;

// Shown under the last message of each answer. stateSnapshot is the state of that run.
function VerificationBadge(props: RendererProps) {
  const { message, position, messageIndexInRun, numberOfMessagesInRun, stateSnapshot } = props;
  const isLast = messageIndexInRun === numberOfMessagesInRun - 1;
  if (position !== "after" || message.role !== "assistant" || !isLast) return null;

  const verification = stateSnapshot?.verification as Verification | null | undefined;
  const result = verification && badge(verification);
  if (!result) return null;
  return (
    <div className="mt-1">
      <span className={`rounded-full px-2.5 py-0.5 text-xs ${result.color}`}>{result.text}</span>
    </div>
  );
}

// Defined once, outside the components: CopilotKit wants a stable array.
export const customMessageRenderers: ReactCustomMessageRenderer[] = [
  { render: VerificationBadge },
];
