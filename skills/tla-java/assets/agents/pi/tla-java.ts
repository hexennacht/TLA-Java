// tla-java gate for the Pi coding agent (badlogic/pi-mono).
// Install: .pi/extensions/tla-java.ts (project) or ~/.pi/agent/extensions/tla-java.ts (user).
//
// - After an `edit`/`write` tool call: appends the laws that govern the file to the tool result.
// - Before Pi settles (`agent_before_settle`): runs the full verification. If a law is DEFEATED
//   or UNPROVEN, it adds the report as a message and requests one more continuation.
// Pi has no plan mode, so there is no plan gate; the stop gate also runs TLC on the design.
// The checks live in law_gate.py (protocol: --agent generic).

import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

type GateReply = { action: string; message: string } | null;

function findGate(cwd: string): string | null {
  const dirs = [
    join(cwd, ".agents", "skills", "tla-java"),
    join(cwd, ".pi", "skills", "tla-java"),
    join(homedir(), ".agents", "skills", "tla-java"),
    join(homedir(), ".pi", "agent", "skills", "tla-java"),
  ];
  for (const d of dirs) {
    const p = join(d, "scripts", "law_gate.py");
    if (existsSync(p)) return p;
  }
  return null;
}

function runGate(mode: "edit" | "stop", payload: Record<string, unknown>): GateReply {
  const cwd = String(payload.cwd ?? process.cwd());
  const gate = findGate(cwd);
  if (!gate) return null;
  const python = process.platform === "win32" ? "python" : "python3";
  const r = spawnSync(python, ["-I", gate, mode, "--agent", "generic"], {
    input: JSON.stringify(payload),
    encoding: "utf8",
    timeout: mode === "stop" ? 900_000 : 30_000,
  });
  if (r.status !== 0 || !r.stdout) return null;
  try {
    return JSON.parse(r.stdout.trim().split("\n").pop() ?? "null");
  } catch {
    return null;
  }
}

export default function tlaJava(pi: any) {
  const session = `pi-${process.pid}`;

  pi.on("tool_result", async (event: any) => {
    if (event.toolName !== "edit" && event.toolName !== "write") return;
    const input = event.input ?? {};
    const newText =
      typeof input.content === "string"
        ? input.content
        : (input.edits ?? []).map((e: any) => e?.newText ?? "").join("\n");
    const r = runGate("edit", { cwd: process.cwd(), session_id: session, file_path: input.path, new_text: newText });
    if (r?.action === "note" && r.message) {
      return { content: [...(event.content ?? []), { type: "text", text: r.message }] };
    }
  });

  pi.on("agent_before_settle", async (event: any) => {
    const r = runGate("stop", { cwd: process.cwd(), session_id: session });
    if (r?.action === "block" && r.message) {
      return {
        entries: [
          ...(event.entries ?? []),
          { type: "custom_message", customType: "tla-java", content: r.message, display: true },
        ],
        continue: true,
      };
    }
    if (r?.action === "warn" && r.message) {
      return {
        entries: [
          ...(event.entries ?? []),
          { type: "custom_message", customType: "tla-java", content: r.message, display: true },
        ],
      };
    }
  });
}
