"use client";

import { useEffect, useState } from "react";
import {
  api,
  type MCPServer,
  type MCPServerInput,
  type MCPTransport,
} from "@/lib/api";

function statusBadge(status: MCPServer["status"]) {
  return (
    {
      ready: "badge-completed",
      error: "badge-error",
      disabled: "badge-cancelled",
      unloaded: "badge-pending",
    } as Record<string, string>
  )[status] ?? "";
}

const EMPTY_FORM: MCPServerInput = {
  name: "",
  transport: "stdio",
  command: "",
  args: [],
  url: "",
  env: {},
  enabled: true,
  description: "",
};

export default function McpPage() {
  const [servers, setServers] = useState<MCPServer[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [editingName, setEditingName] = useState<string | null>(null);
  const [form, setForm] = useState<MCPServerInput>(EMPTY_FORM);
  const [argsText, setArgsText] = useState("");
  const [envText, setEnvText] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  async function refresh() {
    try {
      setServers(await api.listMcpServers());
      setLoadError(null);
    } catch (e) {
      setLoadError(String(e));
    }
  }
  useEffect(() => {
    refresh();
  }, []);

  function startCreate() {
    setEditingName(null);
    setForm(EMPTY_FORM);
    setArgsText("");
    setEnvText("");
    setFormError(null);
    setShowForm(true);
  }

  function startEdit(s: MCPServer) {
    setEditingName(s.name);
    setForm({
      name: s.name,
      transport: s.transport,
      command: s.command ?? "",
      args: s.args,
      url: s.url ?? "",
      env: s.env,
      enabled: s.enabled,
      description: s.description ?? "",
    });
    setArgsText(s.args.join(" "));
    setEnvText(
      Object.entries(s.env)
        .map(([k, v]) => `${k}=${v}`)
        .join("\n"),
    );
    setFormError(null);
    setShowForm(true);
  }

  async function submit() {
    setFormError(null);
    setSubmitting(true);
    try {
      const args = argsText.trim()
        ? argsText
            .trim()
            .split(/\s+/)
            .filter(Boolean)
        : [];
      const env: Record<string, string> = {};
      for (const line of envText.split("\n")) {
        const t = line.trim();
        if (!t) continue;
        const eq = t.indexOf("=");
        if (eq <= 0) continue;
        env[t.slice(0, eq).trim()] = t.slice(eq + 1).trim();
      }
      const body: MCPServerInput = { ...form, args, env };
      if (editingName) {
        await api.updateMcpServer(editingName, body);
      } else {
        await api.createMcpServer(body);
      }
      setShowForm(false);
      await refresh();
    } catch (e) {
      setFormError(String(e));
    } finally {
      setSubmitting(false);
    }
  }

  async function remove(name: string) {
    if (!confirm(`Delete MCP server '${name}'?`)) return;
    await api.deleteMcpServer(name);
    await refresh();
  }
  async function refreshOne(name: string) {
    await api.refreshMcpServer(name);
    await refresh();
  }

  return (
    <section className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold">MCP servers</h1>
          <p className="text-sm text-muted">
            Configure external Model Context Protocol servers. Tools are namespaced as
            <code className="ml-1 font-mono text-xs">mcp.{"{server}"}.{"{tool}"}</code>
            and selectable from any agent's <code className="font-mono text-xs">tools:</code> list.
          </p>
        </div>
        <button className="btn btn-primary" onClick={startCreate}>
          Add server
        </button>
      </div>

      {loadError ? <div className="card border-err/40 p-3 text-sm text-err">{loadError}</div> : null}

      {showForm ? (
        <div className="card space-y-3 p-5">
          <h2 className="text-sm font-semibold">
            {editingName ? `Edit '${editingName}'` : "New MCP server"}
          </h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label mb-1 block">Name</label>
              <input
                className="input"
                value={form.name}
                disabled={!!editingName}
                onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                placeholder="e.g. filesystem"
              />
            </div>
            <div>
              <label className="label mb-1 block">Transport</label>
              <select
                className="input"
                value={form.transport}
                onChange={(e) =>
                  setForm((f) => ({ ...f, transport: e.target.value as MCPTransport }))
                }
              >
                <option value="stdio">stdio (subprocess)</option>
                <option value="sse">SSE (server-sent events)</option>
                <option value="streamable_http">streamable HTTP</option>
              </select>
            </div>
            {form.transport === "stdio" ? (
              <>
                <div className="sm:col-span-2">
                  <label className="label mb-1 block">Command</label>
                  <input
                    className="input font-mono"
                    placeholder="npx"
                    value={form.command ?? ""}
                    onChange={(e) => setForm((f) => ({ ...f, command: e.target.value }))}
                  />
                </div>
                <div className="sm:col-span-2">
                  <label className="label mb-1 block">Args (whitespace-separated)</label>
                  <input
                    className="input font-mono"
                    placeholder="-y @modelcontextprotocol/server-filesystem /tmp"
                    value={argsText}
                    onChange={(e) => setArgsText(e.target.value)}
                  />
                </div>
              </>
            ) : (
              <div className="sm:col-span-2">
                <label className="label mb-1 block">URL</label>
                <input
                  className="input font-mono"
                  placeholder="http://localhost:3001/mcp"
                  value={form.url ?? ""}
                  onChange={(e) => setForm((f) => ({ ...f, url: e.target.value }))}
                />
              </div>
            )}
            <div className="sm:col-span-2">
              <label className="label mb-1 block">Env (KEY=VALUE per line)</label>
              <textarea
                className="input min-h-[80px] font-mono"
                placeholder={"GITHUB_TOKEN=ghp_…"}
                value={envText}
                onChange={(e) => setEnvText(e.target.value)}
              />
              <p className="mt-1 text-xs text-muted">
                Stored in plaintext in the SQLite DB. Don't put secrets here for shared deployments.
              </p>
            </div>
            <div className="sm:col-span-2">
              <label className="label mb-1 block">Description (optional)</label>
              <input
                className="input"
                value={form.description ?? ""}
                onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
              />
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={form.enabled ?? true}
                onChange={(e) => setForm((f) => ({ ...f, enabled: e.target.checked }))}
              />
              Enabled
            </label>
          </div>
          {formError ? <div className="text-sm text-err">{formError}</div> : null}
          <div className="flex justify-end gap-2">
            <button className="btn" onClick={() => setShowForm(false)} disabled={submitting}>
              Cancel
            </button>
            <button className="btn btn-primary" onClick={submit} disabled={submitting}>
              {submitting ? "Saving…" : editingName ? "Save" : "Create"}
            </button>
          </div>
        </div>
      ) : null}

      {servers === null ? (
        <div className="card p-6 text-sm text-muted">loading…</div>
      ) : servers.length === 0 ? (
        <div className="card p-6 text-sm text-muted">
          No MCP servers configured. Click "Add server" to register one.
          <br />
          Try the official filesystem server:
          <code className="mt-2 block font-mono text-xs">
            command: npx
            <br />
            args: -y @modelcontextprotocol/server-filesystem /tmp
          </code>
        </div>
      ) : (
        <ul className="space-y-3">
          {servers.map((s) => (
            <ServerCard
              key={s.name}
              server={s}
              onEdit={() => startEdit(s)}
              onDelete={() => remove(s.name)}
              onRefresh={() => refreshOne(s.name)}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

function ServerCard({
  server,
  onEdit,
  onDelete,
  onRefresh,
}: {
  server: MCPServer;
  onEdit: () => void;
  onDelete: () => void;
  onRefresh: () => void;
}) {
  const [showTools, setShowTools] = useState(false);
  return (
    <li className="card p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="font-medium">{server.name}</h3>
            <span className={`badge ${statusBadge(server.status)}`}>{server.status}</span>
            <span className="badge text-xs">{server.transport}</span>
            {server.tool_count > 0 ? (
              <button className="badge text-xs" onClick={() => setShowTools((s) => !s)}>
                {showTools ? "▼" : "▶"} {server.tool_count} tools
              </button>
            ) : null}
          </div>
          {server.description ? (
            <p className="mt-1 text-sm text-muted">{server.description}</p>
          ) : null}
          <p className="mt-1 font-mono text-xs text-muted">
            {server.transport === "stdio"
              ? `${server.command ?? ""} ${server.args.join(" ")}`.trim()
              : server.url}
          </p>
          {server.error ? (
            <p className="mt-2 text-xs text-err">error: {server.error}</p>
          ) : null}
        </div>
        <div className="flex gap-2">
          <button className="btn text-xs" onClick={onRefresh}>
            Refresh
          </button>
          <button className="btn text-xs" onClick={onEdit}>
            Edit
          </button>
          <button className="btn text-xs" onClick={onDelete}>
            Delete
          </button>
        </div>
      </div>
      {showTools && server.tools.length > 0 ? (
        <ul className="mt-3 space-y-1.5 text-xs">
          {server.tools.map((t) => (
            <li key={t.name} className="rounded border border-border bg-bg px-2 py-1.5">
              <div className="flex items-baseline justify-between gap-2">
                <code className="font-mono">{t.namespaced}</code>
              </div>
              {t.description ? <p className="mt-1 text-muted">{t.description}</p> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </li>
  );
}
