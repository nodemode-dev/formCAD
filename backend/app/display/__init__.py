import json

from app.display import wire
from app.display.resolve import Context
from app.display.state import session_values, space_key, state_for
from app.doc.fastcopy import no_collect
from app.sheetset import fields as sheet_fields


class NoSuchSpace(Exception):
    pass


def _flag(v):
    return "true" if v else "false"


def build(doc, since=None, space="model", packed=False):
    """The scene as JSON, or as numbers (see `wire`) when the caller reads that and the scene is large."""
    key = space_key(doc, space)
    if key is None:
        key = space_key(doc, doc.tab)
        since = None
    if key is None:
        raise NoSuchSpace(str(space))
    state = state_for(doc, key)
    with no_collect(), sheet_fields.at(key):
        state.update(doc)
        full, items, removed = state.collect(doc, None if since is None else int(since))
    ctx = Context(doc, session_values())
    layers = json.dumps(ctx.layer_summary(), separators=(",", ":"), ensure_ascii=False)
    ext = json.dumps(state.ext) if state.ext else "null"
    shown = key.split(":", 1)[1] if ":" in key else "model"
    trd = session_values_flag("TRANSPARENCYDISPLAY")
    head = '"rev":%d,"full":%s,"space":%s,"removed":%s' % (doc.rev, _flag(full), json.dumps(shown), json.dumps(removed))
    tail = ',"layers":%s,"extents":%s,"lwdisplay":%s,"trdisplay":%s' % (layers, ext, _flag(ctx.lwdisplay), _flag(trd))
    if key.startswith("layout:"):
        from app.display import layout_view

        tail += ',"layout":' + layout_view.build_json(doc, key)
    if packed and len(items) >= wire.WORTH:
        with no_collect():
            return wire.pack(items, ",%s%s" % (head, tail))
    return ("{%s,\"items\":[%s]%s}" % (head, ",".join([en.js for en in items]), tail)).encode("utf-8")


def session_values_flag(name):
    try:
        from app.sysvars import registry as sv

        return bool(sv.session_value(name))
    except Exception:
        return True


def build_items(doc, since=None, space="model"):
    return json.loads(build(doc, since, space))
