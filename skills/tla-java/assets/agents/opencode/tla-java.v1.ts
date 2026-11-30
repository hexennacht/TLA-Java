// tla-java gate for OpenCode 1.x (EXPERIMENTAL: written from the OpenCode 1 plugin docs, not
// run against a live OpenCode). For OpenCode 2.x use tla-java.ts instead.
// Install: .opencode/plugins/tla-java.ts (project) or ~/.config/opencode/plugins/tla-java.ts (user).
//
// - tool.execute.before records the edited file; tool.execute.after appends a law note to the
//   tool output.
// - On `session.idle`: runs the full verification and, if a law is DEFEATED/UNPROVEN, sends the
//   report as a new prompt (OpenCode cannot block a stop). law_gate.py stops re-prompting after
//   LAW_GATE_MAX_BLOCKS attempts (default 3).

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

export const TlaJavaPlugin = async ({ client, directory }: any) => {
  const cwd: string = directory ?? process.cwd()
  const pending = new Map<string, { file?: string; text: string }>()

  return {
    "tool.execute.before": async (input: any, output: any) => {
      if (input.tool !== "edit" && input.tool !== "write") return
      const a = output?.args ?? {}
      pending.set(input.callID, { file: a.filePath ?? a.path, text: a.content ?? a.newString ?? "" })
    },
    "tool.execute.after": async (input: any, output: any) => {
      const edit = pending.get(input.callID)
      if (!edit) return
      pending.delete(input.callID)
      const r = runGate(cwd, "edit", { session_id: input.sessionID, file_path: edit.file, new_text: edit.text })
      if (r?.action === "note" && r.message && typeof output?.output === "string") {
        output.output += `\n\n${r.message}`
      }
    },
    event: async ({ event }: any) => {
      if (event?.type !== "session.idle") return
      const sessionID = event.properties?.sessionID
      if (!sessionID) return
      const r = runGate(cwd, "stop", { session_id: sessionID })
      if ((r?.action === "block" || r?.action === "warn") && r.message) {
        await client.session.prompt({ path: { id: sessionID }, body: { parts: [{ type: "text", text: r.message }] } })
      }
    },
  }
}
