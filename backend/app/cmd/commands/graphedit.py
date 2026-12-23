import copy

from app.cmd.commands.graph import graph_exec, pick, run
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.graph import edits, model, registry, store


def change(ctx, args, ops) -> dict:
    rec = pick(ctx, args.get("graph"))
    g = run(model.Graph.from_definition, copy.deepcopy(rec["definition"]), rec["id"])
    if g.readonly:
        raise CommandError("This graph was written by a newer version of formCAD and cannot be changed here.")
    out = run(edits.apply, g, ops)
    run(store.update, ctx.d, rec["id"], g.to_definition())
    return {"id": rec["id"], "label": rec["label"], "results": out}


def names(ctx, args) -> list:
    rec = pick(ctx, args.get("graph"))
    return [{"id": n.get("id"), "type": n.get("type"), "name": n.get("nickname") or n.get("type")} for n in rec["definition"].get("nodes") or []]


def split(text) -> list:
    return [w for w in str(text or "").replace(",", " ").split() if w]


@command("graphnew", group="tools", label="New Graph", description="Add an empty node graph to this document and open it.", menu="Tools > New Graph", repeatable=False)
def graphnew(ctx):
    n = yield ctx.text("Name of the graph", "")
    ctx.say(graphnew_exec(ctx, {"name": n.value if n.kind == "text" else ""})["message"])


@executes("graphnew")
def graphnew_exec(ctx, args):
    return graph_exec(ctx, {"new": True, "name": args.get("name") or ""})


@command("graphnode", group="tools", label="Add Node", description="Add a node to the graph by its type.", menu="Tools > Add Node")
def graphnode(ctx):
    r = yield ctx.text("Node type, or part of its name")
    if r.kind == "text":
        ctx.say(graphnode_exec(ctx, {"type": r.value})["message"])


def type_named(word) -> str:
    known = {t["id"]: str(t.get("name") or t["id"]) for t in registry.catalogue()}
    key = str(word or "").strip()
    if key in known:
        return key
    low = key.casefold()
    exact = [t for t, name in known.items() if name.casefold() == low]
    hit = exact or [t for t, name in known.items() if low and (low in t.casefold() or low in name.casefold())]
    if not hit:
        raise CommandError("There is no node type %s." % key)
    if len(hit) > 1 and not exact:
        raise CommandError("Several node types match: %s." % ", ".join(sorted(hit)[:8]))
    return hit[0]


@executes("graphnode")
def graphnode_exec(ctx, args):
    kind = type_named(args.get("type"))
    if not store.records(ctx.d):
        graph_exec(ctx, {"new": True})
    have = len(names(ctx, args))
    op = {"op": "add_node", "type": kind, "x": args.get("x", 40 + 40 * (have % 8)), "y": args.get("y", 40 + 60 * have)}
    if args.get("settings"):
        op["settings"] = args["settings"]
    out = change(ctx, args, [op])
    nid = (out["results"][0] or {}).get("id")
    return {**out, "node": nid, "message": "Node %s added as %s." % (kind, nid)}


def ends(ctx, args):
    a, b = args.get("from"), args.get("to")
    if not a or not b:
        raise CommandError("Give from and to as node:port.")
    return a, b


def ask_ends(ctx):
    for row in names(ctx, {}):
        ctx.say("%s  %s" % (row["id"], row["name"]))
    a = yield ctx.text("Output (node:port)")
    if a.kind != "text":
        return None
    b = yield ctx.text("Input (node:port)")
    return (a.value, b.value) if b.kind == "text" else None


@command("graphconnect", group="tools", label="Connect Nodes", description="Join an output of one node to an input of another.", menu="Tools > Connect Nodes")
def graphconnect(ctx):
    got = yield from ask_ends(ctx)
    if got:
        ctx.say(graphconnect_exec(ctx, {"from": got[0], "to": got[1]})["message"])


@executes("graphconnect")
def graphconnect_exec(ctx, args):
    a, b = ends(ctx, args)
    return {**change(ctx, args, [{"op": "connect", "from": a, "to": b, "mode": args.get("mode") or "replace"}]), "message": "%s joined to %s." % (a, b)}


@command("graphdisconnect", group="tools", label="Disconnect Nodes", description="Take away the wire between two ports.", menu="Tools > Disconnect Nodes")
def graphdisconnect(ctx):
    got = yield from ask_ends(ctx)
    if got:
        ctx.say(graphdisconnect_exec(ctx, {"from": got[0], "to": got[1]})["message"])


@executes("graphdisconnect")
def graphdisconnect_exec(ctx, args):
    if args.get("wire"):
        return {**change(ctx, args, [{"op": "disconnect", "id": args["wire"]}]), "message": "Wire removed."}
    a, b = ends(ctx, args)
    return {**change(ctx, args, [{"op": "disconnect", "from": a, "to": b}]), "message": "%s no longer feeds %s." % (a, b)}


def inputs(ctx, args) -> list:
    rec = pick(ctx, args.get("graph"))
    g = run(model.Graph.from_definition, copy.deepcopy(rec["definition"]), rec["id"])
    fed = {w.dst for w in g.wires.values()}
    out = []
    for n in g.nodes.values():
        for p in n.ins:
            if p.id not in fed and p.persistent is not None:
                out.append({"port": "%s:%s" % (n.id, p.name), "node": n.id, "name": "%s %s" % (n.nickname or n.type, p.name), "value": p.persistent.get("tree") if isinstance(p.persistent, dict) else None})
    return out


@command("graphparams", group="tools", label="Graph Parameters", description="List the values a graph starts from, or set one.", menu="Tools > Graph Parameters")
def graphparams(ctx):
    rows = inputs(ctx, {})
    for r in rows:
        ctx.say("%s  %s" % (r["port"], r["name"]))
    if not rows:
        ctx.say("This graph has no typed values yet.")
        return
    p = yield ctx.text("Value to change (node:port, Enter for none)", "")
    if p.kind != "text" or not str(p.value).strip():
        return
    v = yield ctx.text("New value")
    if v.kind == "text":
        ctx.say(graphparams_exec(ctx, {"port": p.value, "value": number_or_text(v.value)})["message"])


def number_or_text(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return v


@executes("graphparams")
def graphparams_exec(ctx, args):
    if not args.get("port"):
        return {"parameters": inputs(ctx, args), "message": "%d values." % len(inputs(ctx, args))}
    nid, _sep, port = str(args["port"]).partition(":")
    return {**change(ctx, args, [{"op": "set", "id": nid, "persistent": {"port": port, "value": args.get("value")}}]), "message": "%s is %s." % (args["port"], args.get("value"))}


@command("graphgroup", group="tools", label="Group Nodes", description="Put nodes in a named group on the canvas.", menu="Tools > Group Nodes")
def graphgroup(ctx):
    for row in names(ctx, {}):
        ctx.say("%s  %s" % (row["id"], row["name"]))
    r = yield ctx.text("Node ids")
    if r.kind == "text":
        ctx.say(graphgroup_exec(ctx, {"nodes": split(r.value)})["message"])


@executes("graphgroup")
def graphgroup_exec(ctx, args):
    want = args.get("nodes") or [r["id"] for r in names(ctx, args)]
    have = {r["id"] for r in names(ctx, args)}
    bad = [n for n in want if n not in have]
    if bad or not want:
        raise CommandError("There is no node %s." % bad[0] if bad else "The graph has no nodes yet.")
    out = change(ctx, args, [{"op": "group", "members": want, "name": str(args.get("name") or "Group")}])
    return {**out, "group": (out["results"][0] or {}).get("id"), "message": "%d nodes grouped." % len(want)}


@command("graphungroup", group="tools", label="Ungroup Nodes", description="Take a group of nodes apart; the nodes stay.", menu="Tools > Ungroup Nodes")
def graphungroup(ctx):
    r = yield ctx.text("Group id (Enter for the last one)", "")
    ctx.say(graphungroup_exec(ctx, {"group": r.value if r.kind == "text" else ""})["message"])


@executes("graphungroup")
def graphungroup_exec(ctx, args):
    rec = pick(ctx, args.get("graph"))
    groups = [g.get("id") for g in rec["definition"].get("groups") or []]
    gid = str(args.get("group") or (groups[-1] if groups else ""))
    if not gid:
        raise CommandError("The graph has no groups.")
    return {**change(ctx, args, [{"op": "ungroup", "id": gid}]), "message": "Group taken apart."}
