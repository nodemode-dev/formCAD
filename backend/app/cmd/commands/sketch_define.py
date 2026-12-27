from app.cmd import constraint_flow as F
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.param import define as D
from app.param import store as S


def sketch_name(ctx, name=None) -> str:
    space = str(ctx.doc.current_space or "")
    name = name or (space[7:] if space.startswith("sketch:") else "")
    if name:
        return name
    rows = S.sketches(ctx.d)
    if len(rows) == 1:
        return rows[0]["name"]
    raise CommandError("Open a sketch first." if rows else "There is no sketch.")


def run(ctx, name=None) -> dict:
    res = F.guard_call(ctx, D.define, sketch_name(ctx, name))
    if res["dimensions"]:
        ctx.say("Dimensions added: %s." % ", ".join(res["dimensions"]))
    if res["dof"] == 0:
        ctx.say("%s is fully defined: nothing in it can move." % res["sketch"])
    else:
        ctx.say("%s can still move in %d way%s. Dimension or fix what is left." % (res["sketch"], res["dof"], "" if res["dof"] == 1 else "s"))
    return res


@command("sketchdefine", aliases=("fullydefine",), group="constraints", label="Size the Rest", description="Add the dimensions an open sketch still lacks, so that nothing in it can move.", menu="Parametric > Size the Rest")
def sketchdefine(ctx):
    run(ctx)
    return
    yield


@executes("sketchdefine")
def sketchdefine_exec(ctx, args):
    return run(ctx, args.get("sketch") or args.get("name"))
