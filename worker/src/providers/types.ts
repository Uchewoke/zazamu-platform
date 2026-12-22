import type { ModelRow } from "../db.js";

export type RunContext = {
  requestId: string;
  dir: string;                              // private temp folder for this job
  log: (msg: string) => void;
  setUpstreamId: (id: string) => Promise<void>;
  signal: AbortSignal;                      // fires on job timeout
};

export interface Provider {
  /** Run the model and return its output JSON (URLs inside are re-hosted afterwards). */
  run(model: ModelRow, input: Record<string, unknown>, ctx: RunContext): Promise<Record<string, unknown>>;
}

export const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const t = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => { clearTimeout(t); reject(new Error("Request timed out")); }, { once: true });
  });
