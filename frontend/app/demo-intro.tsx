"use client";

// What visitors can ask, what they should know first, and three example questions.
import { useConfigureSuggestions } from "@copilotkit/react-core/v2";

const PAPERS = [
  { title: "Attention Is All You Need", url: "https://arxiv.org/abs/1706.03762" },
  { title: "BERT", url: "https://arxiv.org/abs/1810.04805" },
];

const EXAMPLES = [
  "How many attention heads does the base Transformer use?",
  "What are BERT's two pre-training tasks?",
  "How does BERT differ from the original Transformer?",
];

export function DemoIntro() {
  // Buttons above the input. Clicking one sends the question.
  useConfigureSuggestions({
    suggestions: EXAMPLES.map((question) => ({ title: question, message: question })),
    available: "before-first-message",
  });

  return (
    <header className="space-y-1 border-b p-3 text-sm">
      <h1 className="font-semibold">Doc Agent</h1>
      <p>
        Ask about two papers:{" "}
        {PAPERS.map(({ title, url }, i) => (
          <span key={url}>
            {i > 0 && " and "}
            <a className="underline" href={url} target="_blank" rel="noreferrer">
              {title}
            </a>
          </span>
        ))}
        . The agent can also search the web, and checks its answers against the sources.
      </p>
      <p className="text-gray-600">
        Please don&apos;t enter sensitive information. The first answer can take up to 2 minutes
        while the server starts.
      </p>
    </header>
  );
}
