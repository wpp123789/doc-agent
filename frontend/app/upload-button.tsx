"use client";

// "Upload PDF" button: posts the file to the backend /upload endpoint.
import { useState, type ChangeEvent } from "react";

// The default is only for development: next.config.ts stops a production build without this URL.
const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

export function UploadButton() {
  const [uploading, setUploading] = useState(false);
  const [status, setStatus] = useState("");

  async function handleChange(event: ChangeEvent<HTMLInputElement>) {
    const input = event.target;
    const file = input.files?.[0];
    if (!file) return;

    setUploading(true);
    setStatus("Uploading...");
    try {
      const body = new FormData();
      body.append("file", file);
      const response = await fetch(`${BACKEND_URL}/upload`, { method: "POST", body });
      const data = await response.json();
      setStatus(response.ok ? `Done: ${data.chunks} chunks` : `Error: ${data.detail}`);
    } catch {
      setStatus("Error: could not reach the backend");
    } finally {
      setUploading(false);
      input.value = ""; // allow choosing the same file again
    }
  }

  return (
    <div className="flex items-center gap-3 border-b p-3 text-sm">
      <label className="cursor-pointer rounded bg-black px-3 py-1.5 text-white focus-within:ring-2 has-disabled:opacity-50">
        Upload PDF
        <input
          type="file"
          accept="application/pdf"
          className="sr-only"
          disabled={uploading}
          onChange={handleChange}
        />
      </label>
      <span role="status">{status}</span>
    </div>
  );
}
