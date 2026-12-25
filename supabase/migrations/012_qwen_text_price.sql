-- Qwen text pricing: $0.002 -> $0.01 per 1,000 tokens.
-- Measured on RunPod with plain transformers generate: ~24 output tokens/s, so a full 1,000 tokens takes
-- ~42 s of GPU time. cost_usd is an estimate at roughly $0.00016/s for a 16 GB GPU; replace it with the
-- real per-second rate. Revisit if the worker moves to vLLM (several times faster).
update public.models set price_usd = 0.01, cost_usd = 0.007 where id = 'zazamu/qwen-text';
