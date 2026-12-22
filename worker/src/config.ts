import "dotenv/config";

const env = (name: string, fallback = "") => process.env[name] ?? fallback;

export const config = {
  concurrency: Number(env("WORKER_CONCURRENCY", "8")), // most jobs just wait on upstream GPUs
  pollMs: Number(env("WORKER_POLL_MS", "1000")),
  jobTimeoutMs: Number(env("JOB_TIMEOUT_MS", String(15 * 60_000))),

  supabaseUrl: env("SUPABASE_URL"),
  supabaseServiceKey: env("SUPABASE_SERVICE_ROLE_KEY"),

  // Any S3-compatible storage (Supabase Storage, Cloudflare R2, AWS S3)
  storage: {
    endpoint: env("STORAGE_ENDPOINT"),
    region: env("STORAGE_REGION", "auto"),
    accessKeyId: env("STORAGE_ACCESS_KEY_ID"),
    secretAccessKey: env("STORAGE_SECRET_ACCESS_KEY"),
    sessionToken: env("STORAGE_SESSION_TOKEN"), // Supabase: service role key
    bucket: env("STORAGE_BUCKET", "outputs"),
    publicUrl: env("STORAGE_PUBLIC_URL"),
  },
  maxOutputBytes: Number(env("MAX_OUTPUT_BYTES", String(500 * 1024 * 1024))),

  // Providers (leave a key empty to disable that provider)
  falKey: env("FAL_KEY"),
  runpodKey: env("RUNPOD_API_KEY"),
};
