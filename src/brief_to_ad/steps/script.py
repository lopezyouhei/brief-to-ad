from brief_to_ad.models import Script
from brief_to_ad.providers.writer import ScriptError, check_script, write_script
from brief_to_ad.steps.context import Context


def make_script(ctx: Context) -> Script:
    if ctx.spec.script is None:
        return write_script(ctx.spec, ctx.settings, ctx.budget)
    path = ctx.settings.asset(ctx.spec.script)
    script = Script.model_validate_json(path.read_text(encoding="utf-8"))
    if problem := check_script(script, ctx.spec):
        raise ScriptError(f"{path.name}: {problem}")
    return script
