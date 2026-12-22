// Models that run inside the worker itself (CPU, no GPU bill). model.upstream_id = handler name.
import { spawn } from "child_process";
import { readFile } from "fs/promises";
import { join } from "path";
import { downloadTo, upload, UserError } from "../storage.js";
import type { Provider, RunContext } from "./types.js";

function ffmpeg(args: string[], signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const p = spawn("ffmpeg", ["-hide_banner", "-loglevel", "error", "-y", ...args], { stdio: ["ignore", "ignore", "pipe"] });
    let err = "";
    p.stderr.on("data", (d) => { err = (err + d).slice(-4000); });
    const kill = () => p.kill("SIGKILL");
    signal.addEventListener("abort", kill, { once: true });
    p.on("error", reject);
    p.on("close", (code) => {
      signal.removeEventListener("abort", kill);
      if (code === 0) resolve();
      else reject(new Error(`ffmpeg exited ${code}: ${err.split("\n").slice(-4).join(" ")}`));
    });
  });
}

const SIZES = { "9:16": [1080, 1920], "1:1": [1080, 1080], "16:9": [1920, 1080] } as const;

/** Still image → slow zoom MP4. */
async function kenBurns(input: Record<string, unknown>, ctx: RunContext) {
  const duration = Number(input.duration ?? 5);
  const zoom = Number(input.zoom ?? 1.08);
  const [w, h] = SIZES[(input.aspect_ratio as keyof typeof SIZES) ?? "9:16"];
  const src = await downloadTo(String(input.image_url), join(ctx.dir, "source"));
  const out = join(ctx.dir, "out.mp4");
  const frames = Math.round(duration * 30);
  const step = ((zoom - 1) / frames).toFixed(6);
  try {
    await ffmpeg([
      "-i", src,
      "-vf",
      `scale=${w * 2}:${h * 2}:force_original_aspect_ratio=increase,crop=${w * 2}:${h * 2},` +
        `zoompan=z='min(zoom+${step},${zoom})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=${frames}:s=${w}x${h}:fps=30,format=yuv420p`,
      "-frames:v", String(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-movflags", "+faststart", "-an",
      out,
    ], ctx.signal);
  } catch (e) {
    if (ctx.signal.aborted) throw e;
    ctx.log((e as Error).message);
    throw new UserError("Could not read the image. Use a JPG, PNG or WEBP URL.");
  }
  const url = await upload(`outputs/${ctx.requestId}/video.mp4`, await readFile(out), "video/mp4");
  return { video: { url, content_type: "video/mp4", file_name: "video.mp4", width: w, height: h, duration } };
}

const HANDLERS: Record<string, (input: Record<string, unknown>, ctx: RunContext) => Promise<Record<string, unknown>>> = {
  "ken-burns": kenBurns,
};

export const localProvider: Provider = {
  async run(model, input, ctx) {
    const handler = HANDLERS[model.upstream_id];
    if (!handler) throw new Error(`No local handler "${model.upstream_id}"`);
    return handler(input, ctx);
  },
};
