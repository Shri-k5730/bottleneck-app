import os, sys

_model = None
_tok = None

def _try_load():
    """Load TinyLlama strictly from local disk, with clear diagnostics."""
    global _model, _tok
    if _model is not None and _tok is not None:
        return True
    path = os.getenv("TINYLLAMA_HOME", "")
    if not path:
        print("[LLM] TINYLLAMA_HOME not set", file=sys.stderr); return False
    try:
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except Exception as e:
        print(f"[LLM] transformers import failed: {e}", file=sys.stderr)
        return False
    try:
        # Prefer tokenizer.json (no sentencepiece needed)
        _tok = AutoTokenizer.from_pretrained(path, local_files_only=True, use_fast=True)
        _model = AutoModelForCausalLM.from_pretrained(path, local_files_only=True)
        print(f"[LLM] loaded model/tokenizer from {path}", file=sys.stderr)
        return True
    except Exception as e:
        print(f"[LLM] load failed: {e}", file=sys.stderr)
        _model = None; _tok = None
        return False

def generate(prompt: str, max_new_tokens: int = 180) -> str:
    if os.getenv("LLM_MODE", "").lower() == "off":
        return ""
    if not _try_load():
        return ""
    try:
        import torch
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        _model.to(dev)
        inputs = _tok(prompt, return_tensors="pt").to(dev)
        out = _model.generate(
            **inputs,
            max_new_tokens=min(max_new_tokens, 160),
            do_sample=True, temperature=0.4, top_p=0.9,
            eos_token_id=_tok.eos_token_id,
        )
        text = _tok.decode(out[0], skip_special_tokens=True)
        return text[len(prompt):].strip()
    except Exception as e:
        print(f"[LLM] gen failed: {e}", file=sys.stderr)
        return ""
