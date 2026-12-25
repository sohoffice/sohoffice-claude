import * as fs from 'fs';
import * as os from 'os';
import * as path from 'path';

// A project's agent sessions, declared in <workspace folder>/.claude/sessions.json:
// {
//   "project": "myapp",
//   "sessions": [
//     { "role": "orchestrator", "skills": ["orchestrator"], "remoteControl": true, "model": "opus", "effort": "medium" },
//     { "role": "UI developer", "parent": "orchestrator", "description": "owning the client apps", "skills": ["way-of-working", "task-execution"] }
//   ]
// }
// "parent" names the role of the session this one works under; the view shows it indented below that session.
// The session name is "<project> <role>"; the system prompt and stand-up message come from the templates below.
// "skill": "<name>" is accepted for a single skill. Without skills, the project's CLAUDE.md defines the role.
// "model" and "effort" are passed to claude as --model and --effort; without them the session takes the CLI's defaults.
// "machine" names the machine the session runs on (see thisMachine); sessions of other machines are left out.
export interface SessionSpec {
  role: string;
  skills: string[];
  description?: string;
  remoteControl?: boolean;
  parent?: string;
  model?: string;
  effort?: string;
}

interface RawSpec {
  machine?: string;
  role?: string;
  skill?: string;
  skills?: string[];
  description?: string;
  remoteControl?: boolean;
  parent?: string;
  model?: string;
  effort?: string;
}

export interface Manifest {
  project: string;
  sessions: SessionSpec[];
}

export const MANIFEST_PATH = path.join('.claude', 'sessions.json');

export const STAND_UP =
  "Stand up: load your role's instructions as your system prompt says, confirm your role in one or two lines, " +
  'then wait for instructions. Do not start any work yet.';

// This machine's label, as run-deck-up reads it: $SOHOFFICE_MACHINE, else the first line of
// ${XDG_CONFIG_HOME:-~/.config}/sohoffice-claude/machine, else none.
export function thisMachine(): string | undefined {
  let label = (process.env.SOHOFFICE_MACHINE ?? '').trim();
  if (!label) {
    const config = process.env.XDG_CONFIG_HOME || path.join(os.homedir(), '.config');
    try {
      label = (fs.readFileSync(path.join(config, 'sohoffice-claude', 'machine'), 'utf8').trim().split('\n')[0] ?? '').trim();
    } catch {
      label = '';
    }
  }
  return label || undefined;
}

export function readManifest(folder: string): Manifest | undefined {
  const file = path.join(folder, MANIFEST_PATH);
  if (!fs.existsSync(file)) return undefined;
  const json = JSON.parse(fs.readFileSync(file, 'utf8')) as { project?: string; sessions?: RawSpec[] };
  const project = json.project || path.basename(folder);
  const sessions: SessionSpec[] = [];
  const machine = thisMachine();
  for (const s of json.sessions ?? []) {
    // A session of another machine is started there, not here: a session with no "machine" runs on a machine with no label.
    if ((s?.machine || undefined) !== machine) continue;
    const skills = (s?.skills ?? (s?.skill ? [s.skill] : [])).filter(Boolean);
    // A session with no role cannot be named: skip it.
    if (!s?.role) continue;
    sessions.push({ role: s.role, skills, description: s.description, remoteControl: s.remoteControl, parent: s.parent, model: s.model, effort: s.effort });
  }
  return { project, sessions };
}

export function sessionName(manifest: Manifest, spec: SessionSpec): string {
  return `${manifest.project} ${spec.role}`;
}

// The first skill defines the role; the others load after it, in order. Without skills, the project's CLAUDE.md does.
export function systemPrompt(manifest: Manifest, spec: SessionSpec): string {
  const description = spec.description ? `, ${spec.description}` : '';
  const youAre = `You are the ${spec.role} of the ${manifest.project} project${description}. `;
  if (!spec.skills.length) return youAre + 'Follow the project CLAUDE.md, which defines your role.';
  const [first, ...rest] = spec.skills;
  return youAre +
    'At session start, and whenever their content is no longer in your context (for example after a compaction), ' +
    `follow the project CLAUDE.md and invoke the ${first} skill, which defines your role` +
    rest.map(s => `, and the ${s} skill`).join('') + '.';
}

// Claude Code keeps transcripts in ~/.claude/projects/<cwd with non-alphanumerics as "-">/<session id>.jsonl.
export function transcriptDir(cwd: string): string {
  return path.join(os.homedir(), '.claude', 'projects', cwd.replace(/[^a-zA-Z0-9]/g, '-'));
}

const TITLE = /"type":"custom-title".*?"customTitle":"((?:[^"\\]|\\.)*)"/g;

// The latest title a transcript was given (by --name or /rename), if any.
export function latestTitle(text: string): string | undefined {
  let title: string | undefined;
  for (const m of text.matchAll(TITLE)) title = JSON.parse(`"${m[1]}"`) as string;
  return title;
}

// The newest conversation in the folder whose latest title is the name;
// "claude --resume <name>" fails when several conversations share it.
export function latestSessionId(cwd: string, name: string): string | undefined {
  const dir = transcriptDir(cwd);
  let files: { file: string; mtime: number }[];
  try {
    files = fs.readdirSync(dir)
      .filter(f => f.endsWith('.jsonl'))
      .map(f => ({ file: path.join(dir, f), mtime: fs.statSync(path.join(dir, f)).mtimeMs }))
      .sort((a, b) => b.mtime - a.mtime);
  } catch {
    return undefined;
  }
  for (const { file } of files) {
    try {
      if (latestTitle(fs.readFileSync(file, 'utf8')) === name) return path.basename(file, '.jsonl');
    } catch {
      // Unreadable transcript: skip it.
    }
  }
  return undefined;
}

// The claude arguments that resume the session's latest conversation, or start a new one with the stand-up message.
export function claudeArgs(manifest: Manifest, spec: SessionSpec, resumeId: string | undefined): string[] {
  const name = sessionName(manifest, spec);
  const args = ['--name', name, '--append-system-prompt', systemPrompt(manifest, spec)];
  // Remote Control lets the owner drive the session from claude.ai/code or the Claude app.
  if (spec.remoteControl) args.push('--remote-control', name);
  // Given on a resume too, so a changed model or effort takes effect at the next start.
  if (spec.model) args.push('--model', spec.model);
  if (spec.effort) args.push('--effort', spec.effort);
  return resumeId ? ['--resume', resumeId, ...args] : [...args, STAND_UP];
}
