from urllib.parse import quote, urlencode

from app.automation.ops import OpError
from app.automation.views import local
from app.automation.views.bim import _doc

TABLES = {
    "building_types": ("Element types", "building/types", {
        "list": ("GET", ""), "add": ("POST", ""), "edit": ("PATCH", "/{id}"), "duplicate": ("POST", "/{id}/duplicate"), "remove": ("DELETE", "/{id}?into"), "assign": ("POST", "/assign"), "reset": ("POST", "/reset"), "starters": ("POST", "/starters"), "collect": ("POST", "/collect")},
        "Named types of walls, slabs, roofs, ceilings, doors, windows, columns, beams, stairs, railings and curtain walls; change a type and every element of it follows. what 'list'; 'add' ({kind, name, layers [{material, thickness, function structure|substrate|insulation|membrane|finish, k, rho, cp}], width, height, material, fire, u_value, shgc}); 'edit' ({id, ...the values to change}); 'duplicate' ({id, name}); 'assign' ({elements, type}); 'reset' ({elements}) drops the values elements hold of their own; 'remove' ({id, into another type id}); 'starters' loads common types; 'collect' makes types from the elements there are."),
    "building_edit": ("Change the building", "building", {
        "element": ("PATCH", "/elements/{id}"), "delete": ("POST", "/elements/delete"), "move": ("POST", "/move"), "attach": ("POST", "/attach"), "stair_opening": ("POST", "/stair-opening"), "ceilings": ("POST", "/ceilings"), "room_at": ("POST", "/rooms/at"), "roof_edges": ("GET", "/roofs/{id}/edges"), "wall_profile": ("GET", "/walls/{id}/profile"),
        "objects": ("GET", "/objects"), "object_file": ("POST", "/objects"), "zones": ("GET", "/zones"), "zone": ("POST", "/zones"), "zone_edit": ("PATCH", "/zones/{id}"), "zone_remove": ("DELETE", "/zones/{id}")},
        "Change elements that are in the building model already. what 'element' ({id, ...fields: walls start, end, height, thickness, layers, shape [[along, up], ...] for a profile; roofs slope, edges; stairs shape, waist; spaces finishes {floor, base, wall, ceiling}, department}); 'delete' ({ids}); 'move' ({elements, dx, dy, copy}), walls that meet stay joined; 'attach' ({elements, target roof or slab id (or empty to find it), end top|base, detach}); 'stair_opening' ({stair}); 'ceilings' ({storey or spaces, height}); 'room_at' ({storey, at, name}) makes a room that follows its walls; 'roof_edges' and 'wall_profile' ({id}) read what can be edited; 'objects' lists furniture and fittings with their sizes; 'object_file' ({path .obj or .stl, name, unit}) adds one; 'zones', 'zone' ({name, kind, spaces}), 'zone_edit' ({id, add, take, name}), 'zone_remove' ({id})."),
    "bim_links": ("Place linked models", "bim", {
        "list": ("GET", "/links"), "survey": ("POST", "/survey"), "position": ("POST", "/positions/{name}"), "coordinates": ("POST", "/coordinates"), "place": ("POST", "/models/{model}/position"), "monitor": ("GET", "/models/{model}/monitor"), "monitor_act": ("POST", "/models/{model}/monitor"), "export": ("POST", "/shared-export")},
        "Linked IFC models with shared coordinates and true north. what 'list'; 'survey' ({E, N, H in metres, turn degrees from project north to true north, crs} or {from: model id} to take over a link's); 'position' ({name, use, remove}) saves or uses a named position; 'coordinates' ({point [mm]} or {shared [m]}) converts; 'place' ({model, mode origin|shared|manual, at [mm], by [mm], turn}); 'monitor_act' ({model, action copy|accept|ignore|stop, guids, what [storey, grid]}) copies and watches levels and grids; 'monitor' ({model}) reports what moved, came or went; 'export' ({path}) writes the building with its shared coordinates."),
    "systems_network": ("Duct and pipe networks", "systems", {
        "show": ("GET", "/network/{system}"), "size": ("POST", "/network/{system}/size"), "fall": ("POST", "/network/{system}/fall"), "route": ("POST", "/route"), "connect": ("POST", "/connect"), "clashes": ("GET", "/clashes?system"), "holes": ("POST", "/holes"), "move": ("POST", "/move"), "run_edit": ("PATCH", "/runs/{id}"), "equipment_edit": ("PATCH", "/equipment/{id}"), "system_edit": ("PATCH", "/systems/{id}"),
        "run_remove": ("DELETE", "/runs/{id}"), "equipment_remove": ("DELETE", "/equipment/{id}")},
        "Work with connected ducts and pipes made by systems_edit. Runs join where their ends meet, end on another run or end in equipment. what 'show' ({system}) gives flow, velocity, friction and fitting loss of each section, the loss to each terminal, the critical one, what to balance, and problems; 'size' ({system, rate Pa/m, vmax, aspect}) splits at branches and sizes every run from its summed flow; 'route' ({system, kind, d or w and h or dn, from, to as equipment ids or [x,y,z], walls cross|avoid, clearance, low, high, preview}) finds a way around structure; 'connect' ({ids}) joins loose equipment to the nearest run; 'fall' ({system, slope percent}) lays drainage up from its outlet; 'clashes' ({system}); 'holes' ({system, clearance}) cuts openings in walls and slabs; 'move' ({ids, by}); 'run_edit' ({id, size, insulation {thickness, material, k}, path}); 'equipment_edit' ({id, flow, drop Pa, k, at}); 'system_edit' ({id, temperature, use, fill, bends short|long, k {fitting id: loss coefficient}}); 'run_remove', 'equipment_remove' ({id})."),
    "electrical_edit": ("Wire the building", "electrical", {
        "show": ("GET", ""), "panel": ("POST", "/panels"), "device": ("POST", "/devices"), "circuit": ("POST", "/circuits"), "way": ("POST", "/ways"), "table": ("POST", "/tables"), "wire": ("POST", "/wire"), "lay": ("POST", "/lay"), "size": ("POST", "/size"), "balance": ("POST", "/balance"), "settings": ("POST", "/settings"), "move": ("POST", "/move"), "edit": ("PATCH", "/{in}/{id}"), "remove": ("DELETE", "/{in}/{id}")},
        "Panels, circuits, devices, conduit and cable tray; millimetres, watts, amperes. what 'show' returns everything with the load schedule by phase, voltage drop, conduit fill and problems; 'panel' ({name, at, phases, main, fed_by, cable {size, material, insulation}}); 'device' ({kind socket|light|switch|appliance|heater|motor|data|charger, at, load, pf, circuit}); 'circuit' ({panel, name, devices, phases, breaker, cable}); 'wire' ({circuit, devices}); 'lay' ({circuit, d}) routes conduit around structure; 'way' ({kind conduit|tray, path, d or w and h, circuits}); 'table' ({name, rows [[mm2, amps two loaded, amps three loaded, outside diameter]]}) holds currents from the user's own standard; 'size' ({circuits or panel, table, fault, seconds}) sizes breakers and cables; without a table the current a cable may carry is not checked, so say so; 'balance' ({panel}); 'settings' ({voltage, phase_voltage, drop_light, drop_power, demand {kind: factor}}); 'move' ({ids, by}); 'edit' and 'remove' ({in panels|devices|circuits|ways|tables, id, ...})."),
    "perform_envelope": ("Constructions and heating systems", "perform", {
        "construction": ("POST", "/constructions/{surface}"), "system": ("POST", "/systems"), "zones": ("POST", "/zones"), "heat": ("POST", "/heat"), "idf": ("POST", "/idf")},
        "What the energy model is built from. what 'construction' ({surface ExteriorWall|Roof|SlabOnGrade|InteriorWall|InteriorFloor|Ceiling|UndergroundWall|RaisedFloor, name, layers from the outside in, or no layers to go back to the element types}); 'system' ({id, type ideal|heat pump|fan coil|radiators|electric|none, heating, cooling, cop, efficiency, fuel, zones, remove}); 'zones' ({system, zones}) gives rooms a system; 'heat' ({outside, ground, changes}) is a steady heat loss per room with what flows between rooms; 'idf' ({path .idf}) writes the EnergyPlus input."),
}


def _fill(tail: str, vals: dict) -> str:
    tail, _, ask = tail.partition("?")
    parts = []
    for bit in tail.split("/"):
        if bit.startswith("{"):
            key = bit[1:-1]
            if not vals.get(key):
                raise OpError("Give %s." % key)
            bit = quote(str(vals.pop(key)), safe="")
        parts.append(bit)
    out = "/".join(parts)
    query = {k: str(vals[k]) for k in ask.split("&") if k and vals.get(k)}
    return out + ("?" + urlencode(query) if query else "")


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    out = []
    for name, (title, base, table, text) in TABLES.items():
        def run(a, base=base, table=table):
            doc = _doc(a)
            what = str(a.get("what") or "")
            if what not in table:
                raise OpError("what is %s." % ", ".join(table))
            method, tail = table[what]
            vals = dict(a.get("values") or {})
            path = "/api/docs/%s/%s%s" % (doc.id, base, _fill(tail, vals))
            return _result(local.json_of(method, path) if method in ("GET", "DELETE") else local.json_of(method, path, body=vals))

        out.append((name, text, _obj({"what": {"type": "string", "enum": list(table)}, "values": {"type": "object"}, "document": DOC}, ["what"]), _ann(title, readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), run))
    return out
