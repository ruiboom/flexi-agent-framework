import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Flexi-Agent",
  description: "Local-first agentic workflows on Ollama",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="min-h-dvh">
        <div className="mx-auto flex min-h-dvh max-w-[1400px] flex-col">
          <header className="flex items-center justify-between border-b border-border px-6 py-3">
            <Link href="/" className="flex items-center gap-2 text-sm font-semibold">
              <span className="inline-block h-2 w-2 rounded-full bg-accent" />
              Flexi-Agent
            </Link>
            <nav className="flex items-center gap-1 text-sm">
              <Link href="/workflows" className="rounded-md px-3 py-1.5 hover:bg-surface">Workflows</Link>
              <Link href="/agents" className="rounded-md px-3 py-1.5 hover:bg-surface">Agents</Link>
              <Link href="/agentsets" className="rounded-md px-3 py-1.5 hover:bg-surface">Agent Sets</Link>
              <Link href="/runs" className="rounded-md px-3 py-1.5 hover:bg-surface">Runs</Link>
              <Link href="/mcp" className="rounded-md px-3 py-1.5 hover:bg-surface">MCP</Link>
              <Link href="/runs/new" className="btn btn-primary ml-2">New run</Link>
            </nav>
          </header>
          <main className="flex-1 px-6 py-6">{children}</main>
          <footer className="px-6 py-3 text-xs text-muted">
            local Ollama · single SQLite at <code className="font-mono">data/flexi.db</code>
          </footer>
        </div>
      </body>
    </html>
  );
}
