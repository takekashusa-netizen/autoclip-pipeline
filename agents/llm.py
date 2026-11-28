"""Optional Claude brain for the lead agent and the Judge's second opinion.

  - structured output: a forced tool call whose input_schema is the contract in schemas.py, so the
    answer is JSON in the agreed shape; it is still validated by the caller and ignored if wrong
  - prompt caching on the fixed system prompt (brand rules + role), so repeat calls cost less
  - routing via lib/ai_router.py: cheap model for bulk work, strongest model only for picks and QA
  - every call's token usage is returned so the board can report tokens per approved clip
The crew always has a rule-based path: offline, no key, or CREW_NO_LLM=1 never calls the API."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
PROMPT_VERSION = "crew-v1"
BRAND_RULES = ("TakeKash clips long videos (streams, podcasts, YouTube) into short, high-impact vertical clips. "
               "Never invent what was said. Never cut a speaker so it changes their meaning. No hate, no harassment, "
               "no claims about real people that the clip does not show. Clips must make sense with zero prior context.")


def available():
    return bool(os.environ.get("ANTHROPIC_API_KEY")) and os.environ.get("TAKEKASH_OFFLINE") != "1" \
        and os.environ.get("CREW_NO_LLM") != "1"


def ask(task, role, prompt, schema, max_tokens=1500):
    """-> (answer dict or None, usage dict)"""
    if not available():
        return None, {}
    try:
        import anthropic
        import ai_router
        model = ai_router.model_for_task(task)
        r = anthropic.Anthropic().messages.create(
            model=model, max_tokens=max_tokens,
            system=[{"type": "text", "text": f"{role}\n\nBrand rules: {BRAND_RULES}", "cache_control": {"type": "ephemeral"}}],
            tools=[{"name": "answer", "description": "Return the answer in exactly this shape.", "input_schema": schema}],
            tool_choice={"type": "tool", "name": "answer"},
            messages=[{"role": "user", "content": prompt}])
        u = getattr(r, "usage", None)
        usage = {"model": model, "in": getattr(u, "input_tokens", 0), "out": getattr(u, "output_tokens", 0),
                 "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0}
        for b in r.content:
            if getattr(b, "type", "") == "tool_use":
                return dict(b.input), usage
        return None, usage
    except Exception:
        return None, {}
