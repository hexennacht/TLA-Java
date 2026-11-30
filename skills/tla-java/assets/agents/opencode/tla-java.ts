// tla-java gate for OpenCode 2.x (EXPERIMENTAL: written from the OpenCode 2 plugin docs, not
// run against a live OpenCode). For OpenCode 1.x use tla-java.v1.ts instead.
// Install: .opencode/plugins/tla-java.ts (project) or ~/.config/opencode/plugins/tla-java.ts (user).
//
// - After an edit/write tool call: adds a synthetic note with the laws that govern the file.
// - When the session goes idle: runs the full verification. OpenCode cannot block a stop, so a
//   DEFEATED/UNPROVEN result is sent as a new prompt. law_gate.py stops re-prompting after
//   LAW_GATE_MAX_BLOCKS attempts (default 3).
// OpenCode has no plan gate event; the idle gate also runs TLC on the design.

import { Plugin } from "@opencode/plugin"
import { spawnSync } from "node:child_process"
import { existsSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"

type GateReply = { action: string; message: string } | null

function findGate(cwd: string): string | null {
  const dirs = [
    join(cwd, ".opencode", "skills", "tla-java"),
    join(cwd, ".agents", "skills", "tla-java"),
    join(cwd, ".claude", "skills", "tla-java"),
    join(homedir(), ".config", "opencode", "skills", "tla-java"),
    join(homedir(), ".agents", "skills", "tla-java"),
    join(homedir(), ".claude", "skills", "tla-java"),
  ]
  for (const d of dirs) {
    const p = join(d, "scripts", "law_gate.py")
    if (existsSync(p)) return p
  }
  return null
}

function runGate(cwd: string, mode: "edit" | "stop", payload: Record<string, unknown>): GateReply {
  const gate = findGate(cwd)
  if (!gate) return null
  const python = process.platform === "win32" ? "python" : "python3"
  const r = spawnSync(python, ["-I", gate, mode, "--agent", "generic"], {
    input: JSON.stringify({ cwd, ...payload }),
    encoding: "utf8",
    timeout: mode === "stop" ? 900_000 : 30_000,
  })
  if (r.status !== 0 || !r.stdout) return null
  try {
    return JSON.parse(r.stdout.trim().split("\n").pop() ?? "null")
  } catch {
    return null
  }
}

export default Plugin.define({
  id: "tla-java",
  async setup(ctx: any) {
    const cwd: string = ctx.location?.directory ?? process.cwd()

    await ctx.tool.hook("execute.after", async (e: any) => {
      if (e.tool !== "edit" && e.tool !== "write") return
      const input = e.input ?? {}
      const file = input.path ?? input.filePath
      const text = input.content ?? input.newString ?? input.new_string ?? ""
      const r = runGate(cwd, "edit", { session_id: e.sessionID, file_path: file, new_text: text })
      if (r?.action === "note" && r.message) {
        await ctx.session.synthetic({ sessionID: e.sessionID, text: r.message })
      }
    })

    const abort = new AbortController()
    void (async () => {
      for await (const ev of ctx.event.subscribe({ types: ["session.status"], signal: abort.signal })) {
        const status = ev.status ?? ev.properties?.status
        const sessionID = ev.sessionID ?? ev.properties?.sessionID
        if (status?.type !== "idle" || !sessionID) continue
        const r = runGate(cwd, "stop", { session_id: sessionID })
        if ((r?.action === "block" || r?.action === "warn") && r.message) {
          await ctx.session.prompt({ sessionID, text: r.message })
        }
      }
    })()
    return () => abort.abort()
  },
})
