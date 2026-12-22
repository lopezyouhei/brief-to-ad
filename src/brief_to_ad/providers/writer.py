import anthropic

from brief_to_ad.budget import Budget
from brief_to_ad.config import Settings
from brief_to_ad.models import JobSpec, Script

# USD per million tokens, input and output
PRICES = {
    "claude-opus-5-6": (4.0, 20.0),
    "claude-sonnet-5-6": (2.0, 10.0),
    "claude-haiku-5-5": (0.1, 0.5),
}
WORDS_PER_SECOND = 2.4

SYSTEM = """You write short video ads for social feeds. You get a brief and return the script.

The ad is one hook, then the body, then the call to action. You write several hooks, and each one \
opens the same body, so every hook must lead naturally into the first body line.

- A hook makes its point in the first two seconds. Make the hooks different in kind, for example a \
question, a surprising fact and a relatable moment.
- Write for the ear: short sentences, plain words, no hashtags or emoji in spoken lines.
- Claim only what the brief says. Never invent numbers, reviews, awards or health effects.
- Every shot is one continuous picture with one simple movement and no text on screen. Don't \
repeat a picture.
- Set shows_product for the CTA shot and at least one body shot. Leave it off for the hooks unless \
the hook is about the product itself."""


class ScriptError(RuntimeError):
    pass


def write_script(
    spec: JobSpec,
    settings: Settings,
    budget: Budget,
    client: anthropic.Anthropic | None = None,
) -> Script:
    client = client or anthropic.Anthropic(api_key=settings.anthropic_api_key)
    messages: list[dict] = [{"role": "user", "content": prompt(spec)}]

    problem = None
    for _ in range(2):
        budget.check(0.10)
        response = client.beta.messages.parse(
            model=settings.claude_model,
            max_tokens=16000,
            system=SYSTEM,
            messages=messages,
            output_format=Script,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        price_in, price_out = PRICES.get(settings.claude_model, PRICES["claude-opus-5-6"])
        usage = response.usage
        usd = (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1_000_000
        budget.record("anthropic", settings.claude_model, usd)

        if response.stop_reason != "end_turn" or response.parsed_output is None:
            raise ScriptError(f"Claude returned no script ({response.stop_reason})")
        problem = check_script(response.parsed_output, spec)
        if problem is None:
            return response.parsed_output
        messages = [
            {
                "role": "user",
                "content": f"{prompt(spec)}\n\nYour last draft had a problem: {problem}",
            }
        ]
    raise ScriptError(problem)


def prompt(spec: JobSpec) -> str:
    words = round(spec.duration_s * WORDS_PER_SECOND)
    return f"""Product: {spec.product_name}
What it is: {spec.product_description}
Audience: {spec.audience}
Key message: {spec.key_message}
Call to action: {spec.cta}
Tone: {spec.tone}
Language: {spec.language}

Write {spec.hook_count} hooks, two to four body shots and one CTA shot. One hook, the body and the \
CTA together should be about {words} words, which takes {spec.duration_s} seconds to say."""


def check_script(script: Script, spec: JobSpec) -> str | None:
    """What a schema can't express. Returns the problem, or None if the script is usable."""
    if len(script.hooks) != spec.hook_count:
        return f"it has {len(script.hooks)} hooks and the brief asks for {spec.hook_count}."
    if not script.body:
        return "it has no body shots."
    # The overlay layout puts the packshot on top of every shot.
    in_frame = any(shot.shows_product for shot in script.shared_shots().values())
    if not in_frame and spec.layout != "overlay":
        return "the product is never in frame."
    target = spec.duration_s * WORDS_PER_SECOND
    for name, shots in script.variants().items():
        words = sum(len(shot.line.split()) for shot in shots.values())
        if not 0.65 * target <= words <= 1.25 * target:
            return f"with {name} it is {words} words long, and it should be about {target:.0f}."
    return None
