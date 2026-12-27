import type { Metadata } from "next";
import { Suspense } from "react";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "Doc Agent",
  description: "Document Q&A agent built with Google ADK and CopilotKit",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="h-full">
      <body className="h-full antialiased">
        {/* CopilotKit reads the time while rendering, so it can't be prerendered. */}
        <Suspense fallback={<p className="p-3 text-sm">Loading...</p>}>
          <Providers>{children}</Providers>
        </Suspense>
      </body>
    </html>
  );
}
