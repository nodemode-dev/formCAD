"""What the parameters of commands mean. Each line is name | kind | unit | words. A line under [command, command] counts for those commands only."""

import fnmatch
import functools

KINDS = {
    "t": "text", "n": "number", "w": "whole number", "y": "true or false", "p": "point [x, y] or [x, y, z]", "h": "handle (whole number)", "hs": "list of handles",
    "x": "", "l": "list", "lt": "list of texts", "lp": "list of points", "ln": "list of numbers", "o": "object", "v": "[x, y, z]", "f": "file path", "d": "folder path", "nt": "number or text",
}

TEXT = """
absolute|n|mm|The smallest tolerance the solids are kept to.
actions|l||The actions of the block, each with its type, parameter and objects.
add|hs||The objects whose area is added.
add_handles|hs||Boundary objects to add.
add_points|lp|L|Points inside further areas to fill.
alias|t||The short name to type.
align|y||Whether the copies turn with the path.
angular|n|D|The smallest angle the solids are kept to.
anonymous|y||Whether blocks without a name are listed too.
append|y||Whether the found objects are added to the selection.
approved|t||Who approved the revision.
arcs|y||Whether arcs get a centre mark too.
arrow|y||Whether the leader has an arrow head.
author|t||The name of the person who did it.
auto|y||Whether it is done by itself.
axis_angle|n|D|The direction of the rows.
base_point|p|L|The point of the original that is repeated.
base_radius|n|L|The radius at the bottom.
bends|l||The bends that get a relief, as smbends lists them.
boundary|hs||The objects that form the edge of the fill.
boundary_set|hs||The only objects looked at to find the edge.
breadth|n|L|The size of the second side.
bulge|n||How far a wall bows out, from -1 to 1; 0 is straight.
bulges|ln||How far each side bows out, one number per corner; 0 is straight.
by_layer|y||Whether colours and linetypes are set to follow the layer.
callouts|y||Whether holes get their notes.
camera|o||Where the view looks from, as eye, target and up.
cap|y||Whether the ends are closed, which makes a solid.
cc|lt||Who gets a copy.
ccw|y||Whether it turns counter-clockwise.
centered|y||Whether the gradient is centred.
centers|lp|L|The centres of several rings.
char|t||The symbol of the tolerance, such as position or flatness.
characteristic|t||The symbol of the tolerance, such as position or flatness.
check_only|y||Whether the result is only checked and not made.
class|t||The class of the check: critical, major or minor.
classification|o||The class of the element, as {system, code, title}.
clear|y||Whether what was set before is taken away.
clear_fixed|y||Whether the fixed face is forgotten.
clear_overrides|y||Whether changes of single copies are taken away.
code|t||The short sign it is known by.
col_width|n|L|The width of the columns.
cols|w||How many columns.
combine|y||Whether equal rows become one row with a count.
command|t||The command's name.
comment|t||A note on the parameter.
commit|y||Whether the new position stays.
comp|t||The component's id or name.
component|t||The component's id or name.
components|lt||The components to watch while it moves.
continuity|t||How smooth the join is.
control|lp|L|The control points, in order.
control_points|lp|L|The control points, in order.
content_first|y||Whether the text is placed before the arrow.
content_point|p|L|Where the text goes.
coord|t||Which movement of the joint, when it has more than one.
copies|w||How many copies.
course|t||The course's id.
cover|n|mm|The concrete over the bars.
cube|n|L|The side of a cube, instead of width, depth and height.
current|y||Whether it becomes the current one.
curvature_relative|n||The change of curvature that still counts as smooth.
curve_edges|l||Edges of bodies used as curves, each as {body, edge}.
cut|y||Whether it takes material away instead of adding it.
cuts|w||How many new edges.
date|t||The date, as 2026-12-31.
datum|p|L|The point that ordinates are measured from.
datums|lt||The datum letters, in order.
deep|y||Whether it also goes through what lies inside.
default|t||The value when none is given.
definition|t||The name of the object definition in the library.
deflection|n|mm|How far the flat pieces may lie from the surface.
degrees|n|D|The angle.
delete|y||Whether it is deleted.
desc|y||Whether the list runs backwards.
detach|y||Whether the PDF underlay goes after the import.
digits|w||How many digits the numbers have.
dimensions|y||Whether dimensions are drawn.
dimension|h||The dimension, by its handle.
dir|v||The direction.
discipline|t||The trade it belongs to.
displacement|p|L|How far the copies are moved.
display|y||Whether the display styles are included.
dist|n|mm|How far the parts move.
distance_tol|n|L|How near points must be to be joined.
angle_tol|n|D|How near to parallel or square lines must be.
distribute|y||Whether the notes are spread evenly.
doc|t||The id of an open document; the active one when left out.
dominant|w||The number of the viewport that stays.
draw_order|t||Whether the fill lies behind or before other objects.
drawing|n||The size in the drawing, as 50 in 1:50.
driving|y||Whether the dimension sets the size, and not only shows it.
dry_run|y||Whether it only tells what it would do.
due|t||The day it is due, as 2026-12-31.
duration|n|seconds|How long the motion lasts.
dx|n|L|How far to the right.
dy|n|L|How far up.
edgeMode|t||extend to use edges as if they were longer, or none.
enabled|y||Whether it is on.
end_tangent|v||The direction at the end.
start_tangent|v||The direction at the start.
enter|y||Whether the new sketch is opened at once.
exact|y||Whether the curves are exact and not fitted.
explodable|y||Whether the block may be broken apart.
expression|t||The calculation, such as 2*pi*5.
extension|n|L|How far the lines run past the object.
face_index|w||The number of the face on the body, counted from 0.
fade|w|percent|How pale the picture is, from 0 to 80.
family|t||The family of standard parts.
fence|lp|L|A line through the objects, by its points.
fit|lp|L|The points the curve runs through.
flat|y||Whether the unfolded sheet metal part is shown.
flip|y||Whether the other side is used.
folders|l||The folders to look in.
force|y||Whether to go on although something would be lost.
fps|n|pictures per second|How many pictures a second has.
freehand|lp|L|The points of a line drawn by hand.
function|t||The function, such as sum, average, count or equation.
fuzz|n|L|The largest gap that is closed.
fuzzy|n|mm|How far faces may be apart and still count as touching.
gauge|t||The wire's gauge.
grade|t||The steel grade, such as S355.
graph|t||The graph's id or name.
guid|t||The id of the element in the building model.
handle2|h||The second object.
hole|o||The round edge or hole face the part goes into, as {component, body, edge or face}.
hor|y||Whether the lines are level.
ids_path|f||The IDS file with the requirements.
ifc_class|t||The class in an IFC file, such as IfcFurniture.
ifclean|y||Whether only drawings without unsaved changes are closed.
in_turn|y||Whether the reviewers answer one after the other.
include_suppressed|y||Whether parts that are left out are counted.
inner_d|n|mm|The inside diameter.
inside|n|L|The inside diameter.
outside|n|L|The outside diameter.
instance|t||The component's id or path.
invert|y||Whether the inside is hidden instead of the outside.
jog_center|p|L|The centre to show instead of the true one.
jog_point|p|L|Where the bend of the line goes.
joint|t||The joint's id or name.
keep_curves|y||Whether the edge curves stay as curves.
keep_lock|y||Whether the file stays locked for you.
keep_manual|y||Whether names given by hand stay.
keep_tangents|y||Whether the directions at the ends stay.
kerf|n|mm|The width of the cut.
keynote|t||The keynote's code.
knots|t||How the points are spaced along the curve: chord, square root or uniform.
language|t||The language of the check, such as en or de.
late|y||Whether only overdue ones are listed.
leader|p|L|The end of the leader.
leader_clear|y||Whether the leader is taken away.
leader_side|t||The side the leader starts on: left or right.
lesson|t||The lesson's id.
letter|t||The letter shown beside it.
level_spacing|n|L|The distance between levels.
link|t||The link's id.
list|y||Whether it only lists what there is.
lower|n|mm|The smallest size allowed.
upper|n|mm|The largest size allowed.
make|y||Whether a missing layer is made.
mass|t||The id of the mass.
margin|n|L|The free space at the edge.
max_degree|w||The highest degree of the surface.
max_distance|n|mm|How far a curve may lie from the surface.
max_fuzzy|n|mm|The most that fuzzy is raised to when it is tried again.
max_points|w||The most points a curve may get.
max_step|n||The largest step between two checks.
maxh|n|mm|The largest size of a mesh piece.
maxh_mm|n|mm|The largest size of a mesh piece.
machine|t||The kind of machine.
manifestSha256|t||The fingerprint of the plugin that was agreed to.
mate|t||The mate's id.
mates|lt||The ids of the mates.
matrix|l||The position as a 4 by 4 matrix, 16 numbers row by row.
max|p|L|The upper right corner.
min|p|L|The lower left corner.
min_radius|n|mm|The smallest bend radius.
min_volume|n|mm3|The smallest overlap that is told.
min_width|n|mm|The thinnest line that is printed.
minor|n|L|The radius of the tube.
minus|n|mm|How much smaller it may be.
plus|n|mm|How much larger it may be.
modifier|t||The material condition, such as M or L.
modes|lt||The kinds of snap that may be used.
ms|w|milliseconds|How long to wait.
mullion|n|mm|The width of a mullion.
mult|w||How many times the knot counts.
multiple|lp|L|Points on the sides of further copies.
names|lt||The names of the things to work on.
nominal|n|mm|The size on the drawing.
note|t||A few words about it.
number|t||The number shown on it.
oblique|n|D|How far the letters lean.
offMissing|y||Whether layers that the state does not know are turned off.
createMissing|y||Whether missing layers are made.
restoreCurrent|y||Whether the current layer is set too.
old|t||The name it has now.
objects|hs||The objects to work on.
order|t||Which comes first.
origin_mode|t||Which corner or middle of the area the pattern starts at.
orient|t||How the viewports are arranged, such as vertical or horizontal.
orientation|t||The direction of the dimension: horizontal, vertical or aligned.
outcome|t||The id of the result to use.
overlaps|y||Whether lines that lie on each other are joined.
overlay|y||Whether it is an overlay, which other drawings do not take along.
overwrite|y||Whether an existing one is replaced.
page|w||The page, counted from 1.
pagesetup|o||The page setup, with paper, landscape, margins, area and scale.
paper|t||The paper's name, such as A3.
parallel|y||Whether the leaders become parallel.
pattern_spacing|n|L|The distance between the lines.
per_span|w||How many comb lines each piece of the curve has.
periodic|y||Whether the curve is closed without a corner.
picks|l||Objects whose sizes are used in the calculation.
pin_depth|n|mm|How deep the pins go.
pin_diameter|n|mm|The diameter of the pins.
pitch|n|mm|The rise of the thread in one turn.
pivot|p|L|The point it turns or grows about.
place|y||Whether it is put into the drawing at once.
plane_z|n|mm|The height of the board in the part.
plot_style|t||The plot style's name.
point2|p|L|The second point.
polar|n|D|The step of the polar angles.
port|t||The input's name.
post|t||The postprocessor of the machine, such as linuxcnc.
precision|w||How many decimals or pieces are used.
prefix|t||The text before each number.
suffix|t||The text after each number.
process|t||The cutting process's id.
projected|y||Whether the tolerance reaches out of the part.
prompt|t||The question asked for the value.
properties|o||The properties to set, by name.
purge|y||Whether the old block is removed.
purge_unused|y||Whether linetypes without a use are removed.
purpose|t||What it is sent for, such as for approval.
quadrant|p|L|A point in the angle to measure.
question|t||What is asked, in full words.
rail|h||The curve to sweep along.
rail2|h||A second curve to sweep along.
ramp|o||The colours and limits of the display.
rate|t||How much is inspected, such as 100%.
rail_edge|o||An edge to sweep along, as {body, edge}.
rail2_edge|o||An edge used as the second rail, as {body, edge}.
recover|y||Whether damaged parts are left out.
redraw|y||Whether the screen is drawn again.
reference|t||What it is compared with.
refine|y||Whether points are added until the match is close enough.
refresh|y||Whether the density is taken from the library again.
relative|y||Whether the paths are kept relative to the assembly.
relink|y||Whether the found file is used at once.
reload|y||Whether linetypes that are there already are loaded again.
replacement|t||The name of the block to use instead.
report|y||Whether the answer lists every step.
reset|y||Whether it goes back to how it was.
resolution|w|dots per inch|How fine the picture is.
retain|y||Whether the edge that was found stays as an object.
retry|y||Whether it is tried again with a larger tolerance when it fails.
rev|t||The letter or number of the revision.
revision|t||The letter or number of the revision.
reverse|y||Whether it runs the other way.
reverse_base|y||Whether the first curve is read backwards.
reverse_target|y||Whether the second curve is read backwards.
reviewer|t||The name of the reviewer.
reviewers|lt||The people who review it, in order.
rotate|v|D|The turn about x, y and z.
row_elevation|n|L|How much higher each row lies.
row_height|n|L|The height of the rows.
ruled|y||Whether the surface runs straight from curve to curve.
same_names|y||Whether layers with the same name are matched by themselves.
save|y||Whether changes are saved first.
schema|t||The IFC version, such as IFC4 or IFC2X3.
search|t||Only names with this text.
segments_major|w||How many pieces around the ring.
segments_minor|w||How many pieces around the tube.
height_segments|w||How many pieces from bottom to top.
profile_segments|w||How many pieces along the outline.
selectable|y||Whether a click on one object takes the whole group.
send|y||Whether it is sent at once and not kept as a draft.
separate|y||Whether each one becomes its own object or file.
separator|t||What stands between the columns: comma, semicolon or tab.
setup|t||The setup's id.
shadows|y||Whether shadows are shown.
sheet|t||The sheet's id, number or name.
sheets|l||The sheets to use.
shield|y||Whether the wires have a shield.
shift|y||Whether a sharp corner is made instead.
signed|y||Whether points inside count as negative.
single|y||Whether all lines become one text.
skip_locked|y||Whether objects on locked layers are left as they are.
slab|t||The id of the slab.
slab_thickness|n|mm|The thickness of the slabs.
smooth|y||Whether the sections are joined without corners.
soft|o||How the change fades out, as {radius, falloff}.
solid|y||Whether a closed result becomes a solid.
spans|w||How many pieces across.
spec|t||The section of the specification.
spline|y||Whether the leader is curved.
stamp|t||The answer on the stamp, such as approved.
status|t||The state it is in.
steps|w||How many steps.
storeys|w||How many storeys.
stretch|y||Whether the shape is stretched to the length of the second curve.
study|t||The study's id; the last one when left out.
suggestion|t||The answer that is suggested.
supplier|t||The firm that supplies it.
suppress|lt||What is left out.
surface|y||Whether a surface is made from the points.
swing|t||The side of the hinges: left or right.
symmetry|y||Whether the mirrored side changes too.
sync|y||Whether the blocks already placed change too.
tag|t||The attribute's name.
tail|t||The text at the end of the weld symbol.
tangents|l||The directions at the points.
tangent_flags|l||At which points the direction counts.
text_height|n|L|The height of the letters.
throughs|lp|L|The points the lines run through.
tile|w||The number of the viewport, counted from 0.
timeout|n|seconds|The longest time to wait.
times|w||How often the script runs.
tint|n||How light the second colour is, from 0 to 1.
title|t||The heading or name it is shown with.
tol|n|mm|The width of the tolerance.
top_radius|n|L|The radius at the top; 0 for a point.
trim|y||Whether the objects are cut back to the new corner.
turns|n||How many turns.
turn|t||The side a stair turns to: left or right.
types|lt||Only these kinds.
unify|y||Whether faces in one plane become one face.
update|y||Whether the state takes the present values of the layers.
variables|o||The values of the names used, by name.
vars|o||The dimension variables of the style, by name.
vault|t||The vault's id; the current one when left out.
vector|v|L|How far to go, and in which direction.
ver|y||Whether the lines are upright.
vertex|p|L|The corner of the angle.
via|lt||The nodes the wires pass, in order.
view|h||The view, by its handle.
views|l||The views to use.
vnormal|v||The direction the view looks from.
vup|v||The direction that is up in the view.
wait|y||Whether the answer comes only when it is finished.
wall_thickness|n|mm|The thickness of the walls.
weights|ln||The pull of each control point; 1 is normal.
whole_word|y||Whether only whole words are found.
match_case|y||Whether capital letters matter.
width_factor|n|times|How wide the letters are; 1 is normal.
workspace|t||The workspace to open.
x_point|p|L|A point on the new x axis.
zip|y||Whether the files are packed into one ZIP file.
zone|t||The shape of the tolerance zone, such as diameter.

color1|t||The first colour.
color2|t||The second colour.
compress|y||Whether the PDF is packed smaller.
extents|ln|L|The area, as [x1, y1, x2, y2].
font|t||The font file or font name.
big_font|t||The second font file, for Asian letters.
backwards|y||Whether the letters run from right to left.
upside_down|y||Whether the letters stand on their heads.
vertical|y||Whether the letters stand below each other.
hyperlinks|y||Whether links stay in the PDF.
landing|n|L|The length of the short level line at the text.
lineweights|y||Whether lines are printed in their widths.
max_triangles|w||The most triangles of the result.
merge_planar|y||Whether triangles in one plane become one face.
to_solid|y||Whether the result becomes a solid.
sigma|n||How strongly the surface is smoothed.
snap|y||Whether the snap to the grid is on.
style_table|t||The plot style table.
timestep|n|seconds|The time from one step of the calculation to the next.

[-dimstyle, dimstyle*]
a|t||The first dimension style.
b|t||The second dimension style.
new|t||The new name.
clear|y||Whether the changes of these dimensions are taken away.

[centermark, centerline, harness, holetable, viewbaseline, viewdim, viewordinate, joint, jointedit]
e|t||The id of the edge in the view.
t|t||The place on the edge: start, mid, end or center.

[harness]
a|t||The node the cable starts at.
b|t||The node the cable ends at.
allowance_from|n|mm|The extra length at the start.
allowance_to|n|mm|The extra length at the end.
od|n|mm|The outside diameter.
changes|o||The values to change, by name.
cores|l||The wires of the cable.
covering|n|mm|The thickness of the sleeve.
gauge|t||The wire's gauge.
net|t||The net the wire belongs to.
node|t||The node's id.
p|p|mm|The position of the node.
part|t||The part number of the connector.
pin|t||The pin's name.
pins|l||The pins of the connector.
trunk|l||The nodes of the main line in the flat drawing.
mode|t||How the wires run between the nodes.

[centermark, centerline]
a|p|L|The start of the first line.
b|p|L|The end of the first line.

[holetable, viewbaseline, viewordinate]
a|n|D|The angle on the edge.
what|t||Which edges are measured.
title|t||The heading of the table.
tags|y||Whether each hole gets its tag in the view.

[joint, jointedit]
a|o||The first place, as {component, body, face or edge}.
b|o||The second place, as {component, body, face or edge}.
as_built|y||Whether the parts stay where they are.
limits|o||The limits of the movement, as {min, max}.

[mate, mateedit]
first|o||The first place, as {component, body, face or edge}.
second|o||The second place, as {component, body, face or edge}.
about|o||The axis it turns about, for an angle.
opt|o||Further choices of this kind of mate.

[jointlink]
first|t||The first joint.
second|t||The second joint.
ratio|n|times|How far the second moves for each step of the first.
reverse|y||Whether the second moves the other way.

[mledit]
first|o||The first multiline, as {handle, point}.
second|o||The second multiline, as {handle, point}.
mline|h||The multiline.
tool|t||The kind of crossing or joint to make.

[graphrun]
first|w||How many results are shown.

[inspection]
actuals|ln|mm|The measured sizes, one per part.
changes|o||The values to change, by name.
form1|o||The head of the first form.
form2|o||The head of the second form.
qty|w||How often the size occurs.
source|o||What the check comes from.

[bphase]
add|t||The name of a phase to add.
remove|t||The id of a phase to remove.
phase|t||The phase it is built in.
demolished|t||The phase it is taken down in.
filter|t||What the plan shows: all, complete, before or changes.
now|t||The phase to work in.

[bworkset]
add|t||The name of a workset to add.
remove|t||The id of a workset to remove.
workset|t||The workset's id or name.

[broomtype]
remove|t||The id of a room type to remove.
rooms|lt||The ids of the rooms.
room_type|t||The room type's id.

[camtool]
remove|w||The number of the tool to remove.

[groupedit]
add|hs||The objects to add.
remove|hs||The objects to take out.
rename|t||The new name.

[layer.state]
add|lt||Layers to add to the state.
remove|lt||Layers to take out of the state.
rename|t||The new name.
data|o||The states to read, as they were exported.
props|lt||Which properties are restored, such as color and on.
format|t||The format of the data.
states|l||The states in the data.
names|lt||The names of the states.

[layer.filter]
parent|t||The filter it belongs under.
remove|t||The filter to remove.

[-view, view]
snapshot|y||Whether the layers are saved with it.

[appload]
paths|l||The files to load.

[arc]
direction|n|D|The direction at the start.

[bconnect, bobject, bramp, bseparator, bspace, bstair, bwall, bcolumn, bbeam, bslab, broof]
direction|n|D|The direction a stair climbs to.
material|t||What it is made of, such as Concrete or Steel.
grid|lt||The two grid lines it stands on, such as ["A", "1"].
shape|t||The shape of a stair: straight, l, u, winder, uwinder or spiral.
z2|n|mm|The height of the second end.
turn|t||The side a stair turns to: left or right.
frame|n|mm|The width of the frame.
leaves|w||How many leaves a door has.
d|n|mm|The depth of a section.
verts|lp|mm|The corners of a mesh.
tris|l||The triangles of a mesh, each by three corners.

[battman, count]
block|t||The block's name.

[breakline, divide, leader, measure, mleader]
block|t||The block to place.

[material, paintface]
material|t||The material's name.

[dimjogline, guideline3d, moldfitting, photomatch, sectionbox]
remove|y||Whether it is taken away.

[hatchedit]
remove|l||The edges to take out, by number.

[mleaderedit]
add|l||The leaders to add, each by its points.
remove|l||The leaders to take away, by number.

[partprops]
remove|lt||The names of the properties to take away.

[qdim]
remove|lp|L|Points to leave out.

[explodeview]
dir|nt||The direction: x, y, z or [x, y, z].
view|t||The name of the exploded view.

[export, import, idfexport]
options|o||Further settings of the format, by name.

[matchprop]
source|h||The object to copy from.

[partsketch]
source|o||The plane to draw on, when it is not named or given by face.

[mocoro]
ops|l||The changes in order: move, copy, rotate or scale with its values.

[pedit]
target|p|L|Where the corner goes.

[pngout, svgout]
layouts|lt||The layouts to print.
links|y||Whether links stay in the file.
margins|ln|mm|The margins left, bottom, right and top.

[printcheck, printcopies, printfill, sendtoslicer]
plate|t||The plate's id.

[qpmode, selectioncycling, transparencydisplay]
state|t||on or off; the other one when left out.

[requestlist]
set|t||The set of sheets.

[sheetset]
step|w||How much each number grows.

[simreport]
format|t||html or pdf.

[tabledit]
format|o||How the value is written.

[sketch, sketchstatus]
new|t||The new name.

[spell]
changes|o||The words to put right, as {wrong: right}.

[splinedit]
order|w||The new order of the curve.

[srfchamfer, srffillet, srfvarfillet, srfblend]
a|o||The first face or edge, as {body, face or edge}.
b|o||The second face or edge, as {body, face or edge}.
join|y||Whether the pieces are joined to one.
keep_a|p|L|A point on the part of the first face that stays.
keep_b|p|L|A point on the part of the second face that stays.

[srfcontour]
join|y||Whether the pieces of each curve are joined.

[srfoffset]
join|t||How the corners are filled: arc or sharp.

[vaultdiff]
a|t||The first version.
b|t||The second version.

[vaultrevise]
branch|t||The branch's name.

[vaultbranch]
to|t||The branch's new name.

[vaultwhereused]
scope|t||heads for the newest versions, or all.

[vplayer]
scope|t||current, all or select.

[viewdim]
a|o||One end: {e: the edge's id, t: start, mid, end or center} or {point: [x, y]}.
b|o||The other end, as for a.

[stylesmanager, tablestyle]
to|t||The new name.

[viewscene]
edges|y||Whether the edges are drawn.

[volume.measure]
subtract|hs||The bodies whose volume is taken off.

[vpclip]
object|h||A closed object to use as the edge.
polygon|lp|L|The corners of the edge.

[xbind]
names|lt||The names to take over from the reference.

[xline]
side|p|L|A point on the side the line goes to.

[moldsettings, molddraft, moldparting, moldsplit]
cavity_margin|n|mm|The mould material around the cavity.
core_margin|n|mm|The mould material around the core.
min_draft|n|D|The smallest slope of a wall.
pull|v||The direction the mould opens.
shrink|n|percent|How much the plastic shrinks.
shrink_percent|n|percent|How much the plastic shrinks.
shrink_origin|p|mm|The point the size is changed about.

[mlstyle, mleaderstyle]
arrow_size|n|L|The size of the arrow head.
arrowhead|t||The kind of arrow head.
dogleg|y||Whether there is a short level line at the text.
landing_gap|n|L|The gap between line and text.
leader_type|t||straight, spline or none.
text_style|t||The text style's name.

[mleader]
leader_type|t||straight, spline or none.
leaders|l||Several leaders, each by its points.

[mtext]
attachment|t||The side of the text the point is on, such as TL or MC.
line_spacing|n|times|The distance of the lines; 1 is normal.

[srfnetwork]
u|hs||The curves in the first direction.
v|hs||The curves in the second direction.

[srfpatch, srfsplit, srftrim, srfsweep, crvproject, crvpull]
curves|hs||The curves it is made from or cut with.
profiles|hs||The curves used as sections.

[crvblend, crvcont]
first|h||The first curve.
second|h||The second curve.
first_end|t||The end of the first curve that is used: start or end.
second_end|t||The end of the second curve that is used: start or end.

[srfrebuild]
degree_u|w||The degree in the first direction.
degree_v|w||The degree in the second direction.
poles_u|w||How many control points in the first direction.
poles_v|w||How many control points in the second direction.

[camop]
feed|n|mm/min|The feed.
rpm|n|turns per minute|The speed of the spindle.

[sunlight]
lat|n|D|The latitude of the place.
lon|n|D|The longitude of the place.
north|n|D|How far north is turned from up.
time|t||The date and time.
utc_offset|n|hours|The time zone.

[wallthickness]
high|n|mm|From this thickness on a wall is thick.
low|n|mm|Up to this thickness a wall is thin.

[bdoor, bwindow]
at|n|mm|How far along the wall its middle is; the middle of the wall when left out.

[harness]
from|o||Where the wire starts, as {node, pin}.
to|o||Where the wire ends, as {node, pin}.
id|t||The id of the thing to change.

[scaletext]
base|t||The place of the text that stays, such as MC.

[bomtable, asmbom, sheetlist]
columns|lt||The columns, by name.
rows|l||The rows, when they are given by hand.

[autoballoon, balloon]
end|t||What the leader ends with.

[xline]
end|p|L|A point the line runs through.

[splinedit]
start|v||The direction at the start.
end|v||The direction at the end.

[bgrid]
axis|t||x for lines at an x, y for lines at a y.
offset|n|mm|Where the line stands.
start|n|mm|Where the line starts.
end|n|mm|Where the line ends.

[bpushpull]
start|p|mm|The start of the piece of the face that moves.
end|p|mm|The end of the piece of the face that moves.

[-dimstyle, dimstyle*]
from|t||The style the values are taken from.

[measure]
from|t||The end to start from.

[graphconnect, graphdisconnect]
from|t||The output, as node and port.
to|t||The input, as node and port.
mode|t||replace, or add beside what is connected.

[motionstudy]
from|w||The first picture to return.

[featrollback]
to|t||The id of the last feature that counts.

[featrebuild]
start|t||The id of the feature to start from.

[layer.filter, layer.state]
to|t||The new name.

[sheetset]
start|w||The first number.
after|t||The sheet it goes behind.
index|w||The place in the list, counted from 0.

[mview]
on|hs||The viewports to turn on.

[weldsymbol]
size|t||The size of the weld, as it is written.

[ddptype]
mode|w||The number of the point style.

[box]
size|v|L|The sizes in x, y and z.

[viewaux]
edge|o||The edge of the parent view that is looked at squarely, as {e, t}.

[viewbase]
direction|t||The side that is shown: front, back, top, bottom, left, right or iso.
origin|p|mm|The point of the model in the middle of the view.
mode|t||exact or draft.

[viewprojected]
direction|t||The side of the parent it goes to: right, left, top or bottom.

[viewbase, viewaux, viewprojected, viewsection, viewdetail, partdrawing, titleblock, bview, viewport.set, plot, -plot, exportpdf, pngout, svgout, publish]
scale|nt||The scale, such as 1:50.
offset|p|mm|How far the drawing is moved on the paper.

[pan, srfisocurve]
direction|t||The direction in words.

[srfextend]
edge|o||The edge, as {body, edge}.

[analyzeusage]
offset|w||How many rows to skip.
limit|w||The most rows to return.

[viewprojection]
angle|t||first or third.

[photomatch]
axis|t||x, y or z.

[subdrevolve, srfrevolve]
axis|o||The axis: {origin, dir}, or two points.

[srfsweep]
axis|v||The direction that stays up, for a fixed frame.

[viewport.set]
center|p|L|The point of the model in the middle.

[arrayedit]
replace|o||Other objects for single copies.
path|h||The curve the copies follow.

[featrollback]
id|t||The id of the last feature that counts.

[pickstyle]
value|w||0 to 3: groups count with 1, hatch edges with 2.

[text, attdef, -attdef]
style|t||The text style's name.

[boundary, hatch, -hatch, gradient, hatchedit, hatchpick]
style|t||How areas inside areas are filled: normal, outer or ignore.

[viewscene]
style|t||The look of the model.
id|t||The id of the scene.

[requestexport]
version|t||The version of the BCF file, such as 2.1 or 3.0.

[inspection]
unit|t||The unit of the size.

[subddisplay]
mode|t||smooth, box or both.

[xbind]
names|t||The names to take over from the reference, with commas between.

[bconnect, bobject, bramp, bseparator, bspace]
start|p|mm|The start point.
end|p|mm|The end point.
at|p|mm|Where it stands; for a door or window a number, the way along the wall.

[layer.apply]
ops|l||The changes, in order, each with the layer and what to set.

[layer.list]
filter|t||Only the layers of this filter.
sort|t||The property the list is sorted by.
viewport|h||The viewport whose overrides are shown.

[layer]
list|y||Whether the layers are only listed.

[layer.rename]
to|t||The new name.

[laydel, layfrz, layiso, laylck, layoff, layon, laythw, layulk, layuniso, laymrg, laywalk]
names|lt||The names of the layers.
objects|y||Whether the objects on the layers go too.

[laymch]
target|t||The layer to move the objects to.
destination|h||An object on the layer to move them to.

[laymrg, layer.merge]
target|t||The layer that stays.

[laytrans]
mapping|o||The new layer for each layer, as {old: new}.
list_file|f||A file with the pairs of layer names.

[-insert, insert, arrayedit]
array|o||Repeats the block, as {rows, columns, row_spacing, column_spacing}.
attributes|o||The values of the attributes, by tag.

[arrayedit]
array|h||The array to change.
angle_between|n|D|The angle from copy to copy.
override|l||Changes of single copies, each with its place and values.
source_item|h||The new original.

[bstatus]
status|t||new, existing, demolish or temporary; new when left out.

[-block, block, mleader, vaultcreate]
description|t||A few words about it.

[mleader]
attach|t||What the leader points to: extents or insertion.
maxpoints|w||The most points of the leader.

[mleaderalign]
reference|h||The note the others are lined up with.

[vaultcreate]
attach|y||Whether an existing vault folder is taken up.

[weldsymbol]
arrow_side|o||The weld on the arrow side, as {kind, size, length, pitch}.
other_side|o||The weld on the other side, as {kind, size, length, pitch}.
tip|p|L|Where the arrow points.
tip_link|o||The edge of a view the arrow follows.

[viewbase, viewedit]
source|o||What the view shows, such as bodies by their handles.
changes|o||The values to change, by name.

[viewaux, viewbase, viewdetail, viewprojected, viewsection]
auto|y||Whether the scale is chosen by itself.
parent|h||The view it is taken from.
position|p|mm|Where the view goes on the sheet.
show|o||Which kinds of lines are shown.
rel|t||The side of the parent it goes to: right, left, top or bottom.
line|lp|L|The cutting line, by its points.

[partauto]
auto|y||Whether the part is worked out after every change.

[lisp]
answers|l||The answers to the questions the program asks.
code|t||The LISP code to run.

[requeststep, requestedit, rfi, submittal, reviewround, transmittal]
to|t||Who has to answer or gets it.
anyway|y||Whether to go on although something is missing.
box|ln|mm|The area on the sheet, as [x1, y1, x2, y2].
at|p|mm|The place on the sheet.
on_sheets|y||Whether the answer is written on the sheets.
official|y||Whether it is the official answer.
cost|t||What it means for the cost.
time|t||What it means for the time.
files|l||The files that belong to it.
links|l||The sheets, markups and requests it is about.
mark|t||The markup it is about.
model|t||The model it is about.
needed|t||The day it is needed on site.
pin|o||The place on a sheet it is about.
punch|t||The entry of the punch list it is about.
page|w||The page of the PDF.
set|t||The set of sheets.
priority|t||How urgent it is.
location|t||Where in the building it is.
type|t||The kind of submittal, such as shop drawing or sample.
title|t||The heading or name it is shown with.
number|t||The number; the next one when left out.
step|t||What is done with it: send, answer, remark, review, resubmit, next, close, reopen, void, comment, attach, detach, link, unlink or pin.

[requestlist]
mine|y||Whether only yours are listed.
open|y||Whether only open ones are listed.
who|t||Only those that wait for this person.

[requestexport]
filter|o||Which ones are written, as in requestlist.

[gumball]
aperture|n|L|How near the point must be to snap.
object|h||The object to line up with.
ray|l||The line of sight, as [point, direction].

[qselect, filter]
append|y||Whether the found objects are added to the selection.
conditions|l||The conditions, each as {property, operator, value}.
how|t||include to take what fits, exclude to take the rest.
join|t||and when all conditions must fit, or when one is enough.
operator|t||How it is compared, such as = or >.
property|t||The property that is compared.
scope|t||Where to look: all or selection.

[count, countlist, counttable]
scope|t||Where to look: current for this layout, or all.

[orientstudy]
apply|w||The place in the list of the position to use.
preset|t||What matters most, such as balanced.
top|w||How many positions are listed.

[printplace]
preset|t||What matters most, such as balanced.

[bcloud, brevision, bsheet]
arrange|y||Whether the views are laid out on the sheet by themselves.
box|ln|mm|The area on the sheet, as [x1, y1, x2, y2].
by|t||Who made the revision.
cloud|o||A revision cloud, as {box, view, rev}.
cloud_remove|t||The id of the cloud to remove.
code|t||The letter or number of the revision.
every|y||Whether all sheets get it.
revision|o||A revision, as {code, date, text, by}.
revision_remove|t||The code of the revision to remove.
view|t||The id of the view.
views|lt||The ids of the views on the sheet.

[mview]
arrangement|t||How several viewports are placed.
bulges|ln||How far each side bows out, one number per corner; 0 is straight.
corners|lp|L|Two opposite corners.
lock|o||The viewports to lock, as {handles, on}.
object|h||A closed object to use as the edge.
off|hs||The viewports to turn off.
polygon|lp|L|The corners of the edge.
restore|t||The saved arrangement to use.

[-attedit]
block|t||Only blocks of this name.
find|t||The text to find in the value.
replace|t||The text to put in its place.
set|o||The values to set, as {property: value}.
tag|t||Only attributes of this name.

[-attdef, attdef]
block|t||The block that gets the attribute.

[-wblock, wblock, attsync, blockreplace]
block|t||The block's name.
convert|t||What happens to the objects: retain, block or delete.
new|t||The name of the block to use instead.

[pedit]
convert|y||Whether lines and arcs become polylines.
others|hs||The objects to join.
widths|ln|L|The width at the start and at the end.

[cal, quickcalc.pick]
convert|o||A unit change, as {value, from, to}.

[dataextraction]
blocks|t||Which blocks are read, such as * for all.
output|t||file or table.

[setbylayer]
blocks|y||Whether the objects in blocks change too.

[bstorey]
set|t||The storey to work on.

[boption]
set|t||The option to set.

[-linetype, linetype]
set|t||The linetype that becomes current.
load|t||The linetypes to load, * for all.
file|f||The LIN file to read.
delete|t||The linetype to delete.
current|t||The linetype that becomes current.

[vpclip, sheetset]
delete|y||Whether it is taken away.

[sheetset]
before|t||The sheet it goes before.
create|y||Whether a missing group is made.
group|t||The group of sheets.
layouts|lt||The layouts to add.
numbers|o||The numbers of the sheets, by layout.
titles|o||The titles of the sheets, by layout.
props|o||The properties of the set, by name.

[splinedit]
before|y||Whether the point goes before the chosen one.
others|hs||The curves to join.
weight|n||The pull of the control point; 1 is normal.

[bsurface]
breaklines|l||Lines the ground does not cross.
max_edge|n|m|The longest side of a triangle.

[viewbroken]
breaks|l|mm|The pieces cut out of the view, each as {axis: x or y, lo, hi, gap}.

[bbodies]
build|y||Whether the elements are made and not only listed.
storeys|l||The heights the bodies are split at.

[textalign]
by|t||How the texts line up: left, right or center.

[vaultcomment, vaultbranch, vaultcheckin, vaultcheckout, vaultlog, vaultmerge, vaultlock, vaultpin, vaultstate, vaultundo, vaultverify, vaultgc, vaultdiff, vaulttag]
anchor|o||The place in the model the note belongs to.
from|t||The version or branch it starts from.
base|t||The version it was made from.
body|t||The text of the note.
id|w||The number of the note.
branch|t||The branch's name.
source|t||The branch that is merged in.
choices|o||What to keep for each conflict.
doc|t||The id of the drawing in the vault.
edit|y||Whether it is locked for you to edit.
entity|t||The object the note belongs to.
follow|t||What the component follows: head or a fixed version.
grace_days|w|days|How long unused data stays.
lock|y||Whether it is locked for you.
markup_svg|t||A sketch on the note, as SVG.
open|y||Whether the file is opened.
parent|t||The note it answers.
restore|y||Whether the file goes back to the version in the vault.
state|t||The new state, such as in work or released.
auto_merge|y||Whether changes of others are merged by themselves.

[tcase]
case|t||upper, lower, title, sentence or toggle.

[table.formula, tabledit]
cell|t||The cell, such as B3.
cell_ref|t||Another cell to take the value from.
equation|t||The formula, such as =A1+B1.
range|t||The cells to use, such as A1:A5.
reference|t||Another cell to take the value from.

[tablestyle]
cell_style|t||The kind of cells: title, header or data.
cell_styles|l||The settings of each kind of cells.

[table]
cells|l||The texts of the cells, row by row.

[rectang]
chamfer|ln|L|The two distances of the cut corners.
area|n|square units|The area, together with width or breadth.

[battman]
changes|o||The values to change, by name.
tags|lt||The attributes in their new order.

[mbdview]
balloons|y||Whether balloons are shown.
changes|o||The values to change, by name.
items|lt||The dimensions and notes shown in the view.
rule|t||How the dimensions are given to views: facing or all.
view|t||The view's id.

[limits]
check|y||Whether points outside are refused.

[bclassify]
system|t||The class system, such as Uniclass 2015.
title|t||The words that belong to the code.

[viewprojection]
system|t||first or third angle.

[parameters]
new|t||The new name.

[graph, graphnew]
new|y||Whether a new graph is made.

[asmconfig]
component_config|o||The configuration of each component, by its id.
copy_from|t||The configuration it starts from.
patterns|o||Which patterns are on, by id.
visible|o||Which components show, by id.

[config]
copy_from|t||The configuration it starts from.
materials|o||The material of each body.

[asmflags, asminsert, asmembed, asmmove]
config|t||The configuration of the part.
fixed|y||Whether it stays where it is.
flexible|y||Whether its own parts may still move.
props|o||Properties of the component, by name.
remove_props|lt||The properties to take away.
relative|y||Whether the move is added to where it is now.
position|p|mm|Where it goes.

[asmpattern]
ref_site|o||The place the pattern follows.
seed|t||The component that is repeated.
skip|l||The copies left out, by number.
target|t||The component that carries the pattern.

[asmsearch]
embed_cache|y||Whether the shapes are kept in the assembly file.
lightweight|y||Whether parts open without their full model.
order|lt||The order the folders are searched in.

[contactset, motionstudy]
contact|t||The id of the contact set.
pairs|l||The parts that touch, two by two.
touch|y||Whether parts that already touch count.
frames|w||How many pictures.
t|n|seconds|The moment to show.
job|t||The id of the running work.

[explodeview]
comps|lt||The components that move.
id|w||The number of the step.
save_as|t||The name to save the view under.
step|w||The step, by its number.
t|n||How far it is taken apart, from 0 to 1.

[arc]
continue|y||Whether it goes on from the last line or arc.

[blend, blendedge, filletedge]
continuity|t||How smooth the join is: tangent, or curvature or smooth.

[crvblend, crvmatch, srfmatch, srfblend]
continuity|w||How smooth the join is: 0 touches, 1 tangent, 2 curvature.
first_continuity|w||The join at the first curve: 0 touches, 1 tangent, 2 curvature.
second_continuity|w||The join at the second curve: 0 touches, 1 tangent, 2 curvature.
first_factor|n|times|How far the first curve pulls.
second_factor|n|times|How far the second curve pulls.
correspondence|t||How the points of the two edges are paired.

[crvfit]
deg_max|w||The highest degree.
deg_min|w||The lowest degree.

[crvknot]
u|n||The place on the curve.

[crvsub]
u0|n||The place on the curve where the piece starts.
u1|n||The place on the curve where the piece ends.
p0|p|L|The point where the piece starts.
p1|p|L|The point where the piece ends.

[imageclip, pdfclip, -vports, vports, moveedge]
corners|lp|L|The corners.
other|w||The number of the second viewport.

[moveedge]
drawn|o||The shape as it was drawn.
line|lp|L|The line to follow.
middle|t||Which middle line of the face is used: long or short.

[srfsweep]
correct|y||Whether the section is kept square to the rail.
corner|t||How corners are made: transformed, right or round.
frame|t||How the section turns along the rail.
profile_edges|l||Edges used as sections, each as {body, edge}.

[cage]
counts|ln||How many points in x, y and z.

[cageedit, srfpoints]
moves|l||The points to move, each with its place in the net and how far.

[extend, trim]
crossing|lp|L|Two corners of a window; everything it touches is taken.

[bodymass]
cs|t||The axes to use, by the name of a coordinate system.

[viewcutout]
cutouts|l||The cuts, each as {polygon, depth}.

[viewcutout, viewcrop, stretch]
polygon|lp|L|The corners of the area.

[delconstraint]
dangling|y||Whether those that lost their object are removed.

[compare]
data|t||The second drawing, as text.
other|f||The drawing to compare with.

[dynblock.define]
data|o||The parameters, actions and grips of the block.
parameters|l||The parameters of the block, each with its type, name and points.

[dynblock.drag]
grip|t||The grip's name.

[rscript, script]
data|t||The lines of the script.

[bconnect, bobject, bramp, bseparator, bspace]
cuts|l||The cuts of a member, each with type, end and sizes in mm.
grid|lt||The two grid lines it stands on, such as ["A", "1"].
grade|t||The steel grade, such as S355.
look|o||How a door or window looks.
mark|t||The mark of a steel member, 1 to 16 letters or digits.
material|t||What it is made of, such as Concrete or Steel.
mesh|o||The shape as verts and tris in mm.
near|p|mm|A place near which it goes.
number|t||The number of a room.
own|y||Whether the element keeps its own layers instead of those of its type.
paint|l||The colours of parts of the mesh.
priority|w||Which wall wins where two meet, from 0 to 100.
programme|l||The rooms of a mass, each as {name, area in m2}.
psets|o||Property sets, as {set: {name: value}}.
shape|t||The shape of a stair: straight, l, u, winder, uwinder or spiral.
side|t||right when a door opens to the other side.
source|t||Where the element comes from.
status|t||new, existing, demolish or temporary.
storeys|w||How many storeys a mass has.
top|n|mm|The height of the upper end.
w|n|mm|The width.
workset|t||The workset's id.
wrap|y||Whether a rough mesh is closed into a solid.
wrap_cell|n|mm|How fine the closed mesh is.
wrapped|o||The closed mesh that was made before.
z2|n|mm|The height of the second end.
face|t||The side of the wall it is on.
size|n|mm|The size.
through|t||What the opening goes through.
scale|n|times|The scale; 1 keeps the size.

[bmass]
programme|l||The rooms, each as {name, area in m2}.
ratio|n||The length of the building over its depth.
storeys|w||How many storeys.

[bdimsize]
move|t||Which side moves.
part|w||The part of the dimension, counted from 0.

[bplandim, bplan]
dir|p||The direction of the dimension line.
near|t||The element beside which free places are looked for.
p|p|mm|A place in the plan.
p0|p|mm|The first point.
side|t||The side of the building.

[bview]
phase|t||The phase the view shows.
phase_filter|t||What is shown: all, complete, before or changes.

[bspaces]
prefix|t||The text before each room number.

[bflip]
what|t||What is turned on a door: hinge or side; one after the other when left out.

[brebarmesh]
spacing|n|mm|The distance between bars.

[bsteelset]
parts|y||Whether every part gets a sheet.

[bsteelissue]
anyway|y||Issue the sheets although the check of the joints finds faults.

[bnc1in]
copies|y||Whether the quantity in a file is placed as often.
paths|l||The NC1 files, or a folder.
at|p|mm|Where the first piece goes.

[bwallbox]
line|t||Which line of the wall is drawn: outer, inner or center.

[bexport]
mapping|t||The name of a saved exchange mapping.
mvd|t||The view definition, such as reference.

[bpublish]
format|t||pdf, dxf or dwg.
sheets|lt||The ids of the sheets; all when left out.

[bpushpull]
face|t||The face, by its name in the mass.

[filelosses]
format|t||The file format, such as dxf or step.

[macrosave]
format|t||The kind of macro.

[camnest]
defects|l||Areas of a sheet that cannot be used.
dxf|l||DXF files with outlines.
from_flat|l||Bodies whose unfolded sheet metal is cut.
from_outlines|l||Bodies whose outline is cut.
kerf|n|mm|The width of the cut.
margin|n|mm|The free space at the edge of the sheet.
parts|l||The parts, each with its outline and quantity.
restarts|w||How many further tries.
rotations|l|D|The angles a part may be turned to.
seconds|n|seconds|The longest time to look for a layout.
seed|w||The number the search starts from; the same one gives the same layout.
sheets|l||The sheets, each with width, height and quantity.

[camnestexport]
nest|t||The id of the layout of parts.
options|o||The settings of the postprocessor.
order|t||The order of the cuts.
sheet|w||The number of the sheet.

[camop]
feeds|o||The feeds and the speed of the spindle.
geometry|o||The faces, edges or holes that are cut.
heights|o|mm|The heights top, bottom, clearance and retract.
tool|w||The tool's id.

[camsetup]
fixtures|hs||The clamps and vices, as bodies.
machine_profile|o||The limits of the machine.
safe|o||The safe heights and positions.
stock|o||The raw piece, by kind and sizes.
wcs|o||The work zero, with slot, origin and axes.

[camexport, camgenerate, camtime]
ops|lt||The ids of the operations; all when left out.
options|o||The settings of the postprocessor.

[camfeatures]
features|l||The features to machine.
list|y||Whether they are only listed.

[boardstep, drillexport, gerberexport]
options|o||The settings of the export.

[sheetpackage, sheetpublish]
index|y||Whether a list of sheets is made.
options|o||The settings of the print.
set_path|f||The file of the sheet set.
sheets|l||The sheets to use; all when left out.

[-plot, exportpdf, plot, pagesetup, preview, publish]
copies|w||How many copies.
corners|lp|L|Two corners of the area.
layouts|lt||The layouts to print.
links|y||Whether links stay in the PDF.
long_side|n|pixels|The longer side of the picture.
margins|ln|mm|The margins left, bottom, right and top.
sheets|l||The sheets to print.
view|t||The saved view to print.
separate|y||Whether each layout becomes its own file.

[plottermanager]
device|o||The printer to save, by its settings.
orientation|t||landscape or portrait.
output|t||The kind of file, such as pdf or png.
papers|l||The papers it can print.

[bend, box]
limit|y||Whether only the part inside the length is bent.

[subdinsertedge]
position|n||Where the new edge lies, from 0 to 1.

[subdbox, subdplane]
size|p|L|The sizes in x, y and z.
segments|p||How many pieces in x, y and z.

[subdbox, subdcylinder, subdsphere, subdtorus, subdplane, subdquadball, subdextrude, subdrevolve]
symmetry|t||The mirror planes: none, x, y, z or some of them.
radius|n|L|The radius.
major|n|L|The radius of the ring.
rings|w||How many rings from bottom to top.

[subdsymmetry]
mirror|lt||The axes to mirror about.
radial|w||How many equal parts around the axis.

[subdconvert, subdinfo]
levels|w||How often the net is made finer.
measure|y||Whether the distance to the true surface is measured.

[subddisplay]
level|w||How fine it is shown.

[subdcrease]
weight|n||How sharp the edge is.

[subduncrease]
amount|n||How much sharpness is taken away.

[subdbridge]
twist|w||How many corners the ends are turned against each other.

[curvatureanalysis]
measure|t||Which curvature is shown, such as gaussian or mean.

[deviation]
bad|n|mm|From this distance on a point is bad.
good|n|mm|Up to this distance a point is good.
max_vertices|w||The most points that are measured.
target|h||The body to measure against.

[flowsrf]
base_plane|o||The plane the shape is laid out on, by origin and axes.

[draft, shell]
pull|v||The direction the mould opens.

[draftanalysis]
pull|nt||The direction the mould opens: x, y, z or [x, y, z].

[facedraw, facepull, pushpull]
pull|n|L|How far it is pulled.
result|t||What the pull makes: auto, same, new, join or cut.
shapes|l||The shapes drawn on the face.
target|h||The body it joins or cuts.
follow|y||Whether the faces beside it lean along.

[sweepalong]
shape|t||The section: round, square or the sketch.

[diminspect]
shape|t||The frame: round, angular or none.
rate|t||How much is inspected, such as 100%.

[dsettings]
major|w||After how many lines the grid has a heavier one.

[ellipse*]
major|p|L|The end of the long axis, measured from the centre.
ratio|n|times|The short axis over the long one.

[scalelistedit]
ratio|t||The scale, such as 1:50.
paper|n||The size on paper, as 1 in 1:50.
metric|y||Whether only metric scales stay.

[torus]
major|n|L|The radius of the ring.
minor|n|L|The radius of the tube.

[array, -array, arraypath, arraypath.simple, arraypolar, arrayrect]
levels|w||How many levels.
path|h||The curve the copies follow.

[patterncirc]
step|n|D|The angle from copy to copy.

[patternrect]
step|v|L|How far each copy moves.
row_step|v|L|How far each row moves.

[lesson]
step|w||The step to open.

[tcount]
find|t||The text that is replaced by the number.
step|n||How much each number grows.
sort|t||The order: as chosen, or by x or y.
start|n||The first number.

[find]
replace|t||The text to put in its place.

[rename]
type|t||What kind of thing is renamed, such as layer or block.
new|t||The new name.
old|t||The name it has now.

[balloon]
end|t||What the leader ends with.
item|t||The text in the balloon.
part_key|t||The part the balloon stands for.

[bodyrename]
item|t||The body's handle or name.

[autoballoon, bomtable]
source|o||Where the rows come from; the view's own parts when left out.
table|h||The parts list to use.

[smtable]
table|o||The bend table.

[stylesmanager]
table|o||The plot style table.
fields|o||The values of the style, by name.
styles|l||The styles in the table.

[autoconstrain]
types|lt||The kinds of constraint to look for.

[modelitems]
items|lt||The dimensions to show, by id.
views|hs||The views that get them.

[blockreplace, rename]
old|t||The name it has now.

[bedit]
create|y||Whether a missing block is made.
save|y||Whether changes are kept.

[bclose]
save|y||Whether changes are kept.

[boolcheck, boolop, combine]
fuzzy|n|mm|How far faces may be apart and still count as touching.

[bstatus, crvoffset]
side|p|L|A point on the side the copy goes to.

[vpoint]
side|t||The side to look from, such as top, front or isometric.

[chspace, vplayer]
viewport|h||The viewport to work in.
viewports|hs||The viewports to work in.

[interfere, interferesweep]
ignore|l||Pairs of parts that may overlap.
start|n||The value it starts at.
end|n||The value it ends at.

[jointdrive, matedrive, matedrag]
start|n||The value it starts at.
end|n||The value it ends at.
target|p|mm|Where the point is pulled to.
point|p|mm|The point that is pulled.

[overkill]
ends|y||Whether lines that meet end to end are joined.
ignore|lt||The properties that may differ.

[xline]
ends|lp|L|The points the lines run through.

[datalink]
sheet|t||The sheet of the workbook.
start_row|w||The first row that is read.

[dimbreak]
object|h||The only object the dimension is broken at.

[dimoverride]
overrides|o||The dimension variables, by name.

[drawdetail, holecallouts, viewdim]
overrides|o||The dimension variables, by name.
marks|o||The signs on the dimension, by name.
model_item|t||The id of the model's dimension it shows.
edge|t||The id of the edge in the view.

[draworder*]
reference|hs||The objects it goes before or behind.

[rotate, scale]
reference|n||The present angle or length that becomes the new one.

[ecadpush]
doc|t||The id of the open part.

[ecadsync]
ref|o||The part the board belongs to.

[gdtedit, gdtframe, pmitol]
order|lt||The order of the parts of the frame.
leader|p|L|Where the leader points.
tolerance|t||The width of the tolerance, as it is written.
refs|l||The faces and edges it belongs to.

[pmidim]
dtype|t||What is measured: distance, angle, diameter or radius.
refs2|l||The faces and edges at the other end.

[genapply, genrun, dynamics, simcontrol, simfixture, simload, simstudy, simprobe, simcontact]
study|t||The study's id; the last one when left out.
geometry|o||The bodies that are calculated.
mesh|o||The settings of the mesh, such as maxh_mm.
select|t||The faces, in words such as the lowest face.
mode|w||The number of the shape, for vibration.

[graphbake, graphgroup, graphconnect, graphdisconnect, graphnode, graphparams]
name_of_graph|t||The graph's id or name.
nodes|lt||The ids of the nodes.
options|o||How the results are added to the model.
settings|o||The settings of the node, by name.
wire|t||The id of the wire.
x|n|pixels|How far right the node stands.
y|n|pixels|How far down the node stands.

[graphungroup, sheetlist]
group|t||The name of the group.
grouped|y||Whether the list is split by group.
widths|ln|L|The widths of the columns.

[hatchedit]
boundary|hs||The objects that form the edge of the fill.
gradient|o||The gradient, as {name, angle, tint, centered}.
recreate|t||The kind of edge to make again: polyline or region.

[-hatch, gradient, hatch]
picked|hs||The objects to fill.

[hatchpick]
hatch|h||The hatch to look at.

[impliedloops]
max_pairs|w||The most pairs of ends that are looked at.
space|t||model or the layout's name.

[impliedloops, sectionbox]
min|p|L|The low corner.
max|p|L|The high corner.
show|t||The name of the box to show.

[imageadjust, pdfadjust]
show|y||Whether the picture shows.

[analysisoff]
which|t||Which display to turn off; all when left out.

[dynmode, grid, lwdisplay, ortho, osnap, polar, snap, otrack, isodraft, ucsicon]
state|t||on or off; the other one when left out.

[lengthen]
angle|y||Whether the numbers are angles.

[layout*]
to|t||The new name, or the place in the row of layouts.

[leader]
copy|h||A note whose text is used.
lines|lt||The lines of the text.
text|t||The words to write.

[materiallib]
material|o||The material, with its name, density and look.

[meshfill]
max_edges|w||The most sides of a hole that is filled.
max_size|n|mm|The largest hole that is filled; 0 for any.

[meshfromsolid]
detail|n|times|How fine the mesh is; 1 is normal.

[mline]
justification|t||The side that follows the points: top, zero or bottom.

[mlstyle, mleaderstyle]
elements|l||The lines, each with offset, colour and linetype.
end_cap|o||How the end is closed.
start_cap|o||How the start is closed.
fill|t||The colour between the lines.
joints|y||Whether the corners show a line.
to|t||The new name.

[motionsettings]
gravity|v|m/s2|The pull of gravity.

[new, newfromtemplate, qnewtemplate]
template|f||The drawing it starts from.

[schemnumber]
template|t||The pattern of the names, such as R%d.

[opensample]
sample|t||The name of the sample.

[paintface]
look|o||The look, by colour, shine and roughness.
whole|y||Whether the whole body is painted.

[partdrawing]
projection|t||first or third angle.
title|y||Whether the title block is filled.

[partsketch]
entities|hs||Objects to take into the sketch.

[pipebender, pipecutlist, pipeexport]
run|t||The id of the pipe run.

[plan]
world|y||Whether the world axes are used.

[printcheck]
wall|n|mm|The thinnest wall that can be printed.

[printplay]
parts|n|mm|The free space between parts.
thread|n|mm|The free space in threads.

[printsplit]
bed|ln|mm|The size of the print bed, as [x, y].
pins|y||Whether pins join the pieces.
planes|l|mm|Where it is cut; by itself when left out.
plate|t||The plate's id.

[printthread]
hand|t||right or left.
size|t||The thread, such as M6.

[additiveexport, arrangeplate, orientstudy, printplace, slic*]
plate|t||The plate's id.
rotations|l|D|The angles a part may be turned to.

[splitbody]
planes|l||The planes that cut, each by origin and normal.

[pluginenable]
id|t||The plugin's id.

[revedit]
rev|t||The revision to change.

[sketch, sketchconstruction, sketchstatus]
flag|y||Whether the lines are help lines.

[spell]
word|t||The word to add or skip.
words|lt||The words to add or skip.

[spline, spline.cv]
object|h||A polyline to turn into a spline.
selection|y||Whether the selected polylines are used.

[srfnetwork]
u_edges|l||Edges in the first direction, each as {body, edge}.
v_edges|l||Edges in the second direction, each as {body, edge}.

[srfpatch]
supports|l||The faces it joins smoothly, each as {body, edge, face}.

[srfsplit, srftrim]
remove_points|lp|L|Points on the pieces that go.

[srfisocurve]
knots|y||Whether a curve is made at every knot.
normalized|y||Whether the place is given from 0 to 1.

[srfjoin]
non_manifold|y||Whether more than two faces may share an edge.

[crvproject, crvpull, join, srfchamfer, srffillet, srfblend]
join|y||Whether the pieces are joined to one.
close|y||Whether the last end is joined to the first.

[standardsbatch, audit]
fix|y||Whether the faults are repaired.
standard|f||The standard to check against.

[subtract]
from|hs||The bodies that are cut.
subtract|hs||The bodies that cut.

[area, measuregeom]
subtract|hs||The objects whose area is taken off.

[datumsym]
filled|y||Whether the triangle is filled.

[flatexport]
notes|y||Whether bend notes are written.

[harnessexport]
sep|t||What stands between the columns.

[takeoffjob]
what|t||The job to do.

[text]
point2|p|L|The second point, for aligned and fitted text.

[align]
s1|p|L|The first point on the object.
d1|p|L|Where the first point goes.
s2|p|L|The second point on the object.
d2|p|L|Where the second point goes.
scale|y||Whether the size is fitted to the points.

[toolboximport, toolboxinsert]
extra|n|mm|The length the screw reaches out at the end.
mapping|o||Which column of the file holds which size.
row|o||The sizes of the part, by name.
seat|o||The face the head rests on, as {component, body, face}.
mates|y||Whether the part is mated to the hole.
flip|y||Whether it is turned round.

[toolboxinsert]
source|o||The part, by family and sizes.

[toolboximport]
source|t||Where the sizes come from.

[ucs]
x_point|p|L|A point on the new x axis.

[viewport.set]
annoScale|t||The annotation scale, such as 1:50.
scaleText|t||The scale, such as 1:50.
viewCenter|p|L|The point of the model in the middle.
viewHeight|n|L|The height of the model that shows.
zoomExtents|y||Whether everything in the model shows.

[viewscene]
explode|n||How far it is taken apart, from 0 to 1.

[wipeout]
frames|t||Whether the frames show: on, off or display.

[xclip]
polyline|h||The polyline to use as the edge.
rect|lp|L|Two opposite corners.

[chamfer, fillet]
polyline|h||A polyline whose corners all change.

[-xref, xattach]
say|y||Whether it also tells in words.

[-group, group]
to|w||The last place in the order.
from|w||The first place in the order.

[pdfimport]
layers|t||How the layers are made: by the PDF, by kind or on one.
page|w||The page, counted from 1.

[objectscale]
scale|t||The scale, such as 1:50.

[zoom]
factor|t||The factor, such as 2 or 0.5x or 1xp.

[dimbaseline, dimcontinue, dimspace]
base|h||The dimension it starts from.

[dimordinate]
feature|p|L|The point that is measured.
leader|p|L|The end of the leader.

[ellipse*]
start|n|D|The angle it starts at.
end|n|D|The angle it ends at.

[dimangular]
pick2|p|L|A point on the second line.
handle2|h||The second line.

[counttable]
point|p|L|Where the table goes.

[featdelete]
sketch|y||Whether the sketch of the feature goes too.

[-attdef, attdef]
Align|x||
Annotative|x||
Constant|x||
Fit|x||
Invisible|x||
Preset|x||
Verify|x||

[-hatch, gradient, hatch, hatchedit]
one|x||

[-plot, exportpdf, plot, pngout, publish, svgout]
center|y||Whether the drawing is put in the middle of the sheet.
compress|y||Whether the PDF is packed smaller.
device|t||The plotter's name.
display|x||
display_styles|y||Whether plot styles count in the picture of a layout.
extents|x||
fit|y||Whether the drawing is scaled to fill the sheet.
geometry|x||
height|n|mm|The height of a paper of your own; give width too.
hyperlinks|y||Whether links stay in the PDF.
include_off|y||Whether layers that are off are drawn too.
layers|x||
limits|x||
links|l||Links to put into the PDF, each as {handle, url}.
output|t||pdf, png or svg.
style_table|t||The plot style table.
text|x||
text_mode|t||text to keep letters as text, geometry to turn them into lines.
title|t||The title kept in the file.
transparency|y||Whether see-through objects are printed so.
view|o|L|The part of the drawing, as {center, height, width}.
width|n|mm|The width of a paper of your own; give height too.

[-style, style]
created|x||

[-units, units]
angbase|n|D|The direction that counts as 0.
angdir|w||0 to count angles counter-clockwise, 1 clockwise.
aunits|w||How angles are written: 0 decimal, 1 with minutes and seconds, 2 grads, 3 radians, 4 surveyor's.
auprec|w||How many decimals angles have.
insunits|w||The unit of the drawing by its number: 1 inches, 2 feet, 4 mm, 5 cm, 6 m.
lunits|w||How lengths are written: 1 scientific, 2 decimal, 3 engineering, 4 architectural, 5 fractions.
luprec|w||How many decimals lengths have.

[analysisramp]
kind|t||gradient, zones or bands.
center|n||The value in the middle of the colours.
limits|ln||The values between which a zone counts as right.
max|n||The value at the last colour; found by itself when left out.
min|n||The value at the first colour; found by itself when left out.
stops|l||The colours, each as [place from 0 to 1, colour as #rrggbb].
symmetric|y||Whether the scale reaches equally far on both sides of zero.
reset|y||Whether the usual colours come back.

[asminsert, asmmove]
frame|x||

[balloon, datumsym, finishmark, gdtedit, gdtframe, weldsymbol, centermark]
h|x||
e|x||
t|x||
left|x||
right|x||
note_above|t||A line of text above the frame.
note_below|t||A line of text below the frame.

[balloon]
tip_link|o||The edge the balloon points to, as {e: the edge's id, t: start, mid, end or center}.

[bend]
deform_bend|x||

[blend, chamfer, fillet]
first|h||The first line or curve.
second|h||The second line or curve.

[blendedge, filletedge]
fillet_edge|x||
g1|x||
g2|x||
[chamferedge]
chamfer_edge|x||

[-block, block]
convert|t||What happens to the objects: retain, block or delete.

[bplandim]
beam|x||
ceiling|x||
curtain|x||
opening|x||
space|x||
slab|x||
roof|x||
x|x||
y|x||
e|x||
t|x||
g|x||
g2|x||
i|x||
plan|x||
s|x||
depth|x||
p0|x||
p|x||
near|x||
type|x||
side|x||
p1|x||
at|p|mm|A place on the dimension line.
points|lp|mm|Two or more places to measure between.
tolerance|n|mm|How far a place may be from the wall it means.
locked|y||Whether the measured size is held.
refs|x||

[bview]
type|t||plan, section, elevation, axon, schedule, drawlist, member, bending, assembly, arrangement, part, bars, legend or a site view.
detail|t||auto, coarse, medium or fine.
renovation|t||all, existing or proposed.
storey|t||The storey's id, such as L0, for a plan.
cut|n|mm|The height above the floor at which a plan is cut.
dims|y||Whether a plan carries its dimensions.
grids|y||Whether the grid is drawn.
p0|p|mm|The start of a section line.
p1|p|mm|The end of a section line.
depth|n|mm|How far the view looks.
label|t||The letter of a section or elevation.
side|t||The side an elevation shows: north, south, east or west.
element|t||The member or element a shop drawing shows.
piece|t||The mark of the piece on a part drawing.
azimuth|n|D|The direction a 3D view looks from.
altitude|n|D|How steeply a 3D view looks down.
of|t||What a legend lists, such as wall, door or keynote.
schedule|t||What a schedule lists: door, window, space or the name of a schedule of the project.
hide|lt||The kinds of elements left out.
without|lt||The ids of elements left out.
tags|y||Whether tags are drawn.
marks|y||Whether section and elevation marks are drawn.
mark|p|mm|Where the mark of an elevation stands.
template|t||The view template to use.
crop|ln|mm|The part shown, as [x0, y0, x1, y1].
fill|t||What a plan is coloured by, such as room or department.
look|t||up for a ceiling plan.
parent|t||The view that this one enlarges.
page|w||The page of a long schedule, counted from 1.

[bwallbox]
a|p|mm|The first corner.
b|p|mm|The opposite corner.
room|t||The name of a room to put inside; none when left out.
line|t||Which line of the wall is drawn.

[bworkset]
active|y||Whether new elements go to this workset.
locked|y||Whether its elements are kept from changes.
visible|y||Whether its elements show.
ids|lt||The ids of the elements to put into the workset.

[bphase]
after|t||The phase it follows.
ids|lt||The ids of the elements that get the phase.

[bstatus]
ids|lt||The ids of the elements.
status|t||new, existing, demolish or temporary; new when left out.

[bmass]
at|x||

[bmassbuild]
mass|t||The id of the mass.
roof|t||The shape of the roof.

[bdimsize]
value|n|mm|The new size.

[camop]
bottom|x||
top|x||
retract|x||
clearance|x||
feed|x||
rpm|x||
fz|x||
vc|x||
vf_cut|x||
vf_plunge|x||
vf_ramp|x||
material|x||
feeds|o||The feeds: rpm, vc in m/min, fz in mm per tooth, vf_cut, vf_plunge and vf_ramp in mm/min.
heights|o|mm|The heights, as {top, bottom, clearance, retract} from the zero of the setup.
kind|x||
type|t||The operation, such as face, pocket, contour, drill or rest.
params|o||The settings of the operation by name, such as stepdown in mm.

[centermark]
radius|n|mm|The radius of the circle on the sheet, when no edge is given.

[crvmatch]
target|h||The curve that stays.
target_end|t||The end of that curve: start or end.
scale|n|times|How far the match pulls; 1 is normal.
end|t||The end that moves: start or end.
start|x||

[crvextend]
end|t||The end that grows: start or end.
start|x||
style|t||How it goes on: line, arc or smooth.

[crvblend, crvcont]
start|x||
end|x||

[datumsym]
height|n|mm|The height of the letters.

[deviation]
source|hs||The bodies that are checked.
faces|l||The faces of the target that count, by their pids.
target|h||The surface that is measured against.
points|lp|L|Measured points to check instead of bodies.

[-group, group]
handles|hs||The objects of the group.

[dsettings]
grid|n|L|The distance of the grid points.
snap|n|L|The distance of the snap points.

[dynamics]
contacts|l||The ids of the contact sets that count; all when left out.
free|l||The components that may fall and move freely.
record_fps|n|pictures per second|How many pictures a second are kept.
stop_on_contact|y||Whether the run ends at the first touch.
duration|n|seconds|How long the run lasts.

[flatpattern]
rule|o||The sheet metal values, when the body has no sheet metal features.
fixed_face|w||The face that stays, by its pid.
align|t||bbox to lay it flat along its longest side, or none.
on|y||Whether the flat pattern shows.
flip|y||Whether it is seen from the other side.

[flow]
base|o||The curve they lie along: {handle}, {body, edge} or {line: [start, end]}.
target|o||The curve they go to: {handle}, {body, edge} or {line: [start, end]}.
a|x||
b|x||
deform_flow|x||
kind|x||

[flowsrf]
target|o||The surface they go to, as {body, face}.
base|o||The surface they lie on, as {body, face}.
base_plane|lp|L|The plane they lie on instead: a corner and the ends of its two sides.
deform_flow_surface|x||
body|x||
face|x||
face_index|x||
origin|x||
reverse_u|y||Whether the first direction runs the other way.
reverse_v|y||Whether the second direction runs the other way.
swap_uv|y||Whether the two directions change places.
x|x||
y|x||

[genapply, topoapply]
keep_mesh|y||Whether the mesh stays beside the solid.
unite_preserve|y||Whether the kept places are joined on again.
y|x||
yes|x||
true|x||
smooth|w||How many times the surface is smoothed.

[graphbake]
drafting|y||Whether 2D results are drawn too.
ports|l||The outputs to take.
selected|y||Whether only the chosen nodes are taken.
colour|t||The colour of what is made.

[graphconnect, graphdisconnect, graphgroup, graphungroup, graphparams, graphnode]
connect|x||
disconnect|x||
set|x||
ungroup|x||
new|x||
[graphungroup]
group|t||The id of the group.
[graphgroup]
group|x||

[gumball]
snap_handles|hs||The objects whose points it may snap to.
base|p|L|The point the snap directions are measured from.
mode|t||How it lines up: world, cplane, view or object.
plane|o||The plane to line up with, as {origin, x, z}.

[imageadjust, imageattach, imageclip]
image|x||

[inspection]
critical|x||
key|x||
major|x||
minor|x||
pmi|x||
view|h||The view the size stands in.
method|t||How it is measured.
dimension|h||The dimension that is checked.

[layer]
new_vp_freeze|y||Whether the layer is frozen in viewports made later.
lineweight|n|mm|The line weight, such as 0.25.
make|y||Whether it becomes the current layer.
current|y||Whether it becomes the current layer.

[layer.new, layer.set]
new_vp_freeze|y||Whether the layer is frozen in viewports made later.
plot_style|t||The plot style's name.
props|o||The properties by name, instead of giving them beside it.
current|y||Whether it becomes the current layer.

[layer.set]
names|lt||Several layers to change at once.
viewport|h||The viewport, when only its overrides change.
vp|o||The overrides in that viewport, by property.

[layer.delete]
name|t||The layer to delete.
names|lt||Several layers to delete.
objects|y||Whether the objects on it go too.

[layer.current, layer.rename]
name|t||The layer.

[layer.merge]
names|lt||The layers that go.
target|t||The layer that stays.

[layer.filter]
expr|o||The conditions of a property filter, by property, such as {color: 1}.
add|lt||The layers to add.
remove|lt||The layers to take out.
layers|lt||The layers of a group filter.
name|t||The filter's name.
kind|t||group or property.

[laydel, layfrz, layiso, laylck, laymcur, laymrg, layoff, layulk, laywalk, vplayer, layer.state]
layers|lt||The names of the layers.

[meshboolean, meshintersect, meshsubtract, meshunion, meshreduce, meshremesh, meshrepair, meshsection, meshtobrep]
y|x||
yes|x||
true|x||
base|h||The first mesh.
tools|hs||The other meshes.

[meshreduce]
lock_boundary|y||Whether open edges stay as they are.
mode|t||proportion, count or tolerance.
value|n||The part of the triangles that stays from 0 to 1, their number, or the largest deviation, as mode says.

[meshremesh]
lock_boundary|y||Whether open edges stay as they are.
iterations|w||How many rounds are made.
edge_length|n|L|The length the edges get.
feature_angle|n|D|Edges sharper than this stay sharp.

[meshrepair]
degenerate|y||Whether triangles without an area go.
duplicates|y||Whether double triangles go.
fill_edges|w||Holes with up to this many edges are closed; 0 closes none.
resolve_intersections|y||Whether parts that cut through each other are joined.
self_check|y||Whether it is checked that the mesh does not cut itself.
unify|y||Whether all triangles are made to face outwards.

[meshsection]
closed_only|y||Whether only closed outlines are kept.

[meshselfx]
max_pairs|w||The most places that are listed.

[meshtobrep]
confirm_large|y||Whether a very large mesh is turned into a solid too.
keep_mesh|y||Whether the mesh stays.
merge_cylinders|y||Whether round places become true cylinders.
angle|n|D|How far neighbours may be turned and still count as one round place.

[shell]
normal|x||
origin|x||
pull|x||
value|n|L|The thickness of the walls.

[mleader]
handle|x||
leaders|x||
straight|x||
angle1|x||
angle2|x||
content|x||
content_pos|x||
dogleg_dir|x||
mtext|x||
none|x||
spline|x||
content_type|t||What it carries: mtext, block or none.
landing|y||Whether there is a short level line at the text.

[mleaderstyle]
create|x||
new|x||
styles|x||
content_type|t||What it carries: mtext, block or none.
landing|y||Whether there is a short level line at the text.
max_points|w||How many points the leader line may have.

[mlstyle]
create|x||
new|x||
styles|x||

[moldblock, molddraft, moldparting, moldsettings, moldsplit]
grid|w||How finely each face is checked: this many places each way.
shrink_convention|t||How the percentage is counted.
cavity_margin|n|mm|The mould material around the cavity.
core_margin|n|mm|The mould material around the core.
min_draft|n|D|The smallest slope of a wall.
pull|v||The direction the mould opens.
shrink|o||The shrinkage as {percent, convention, origin}, or a number of percent.
shrink_percent|n|percent|How much the plastic shrinks.
shrink_origin|p|mm|The point the size is changed about.
height|n|mm|The height of the block.
margin|n|mm|The mould material at the sides.
keep_block|y||Whether the block stays beside core and cavity.
keep_part|y||Whether the enlarged part stays.

[motionsettings]
contact_time|n|seconds|How softly bodies touch; more is softer.
damping_ratio|n||How a drive settles; 1 does not overshoot.
friction|n||The friction between bodies, such as 0.6.
servo_hz|n|hertz|How stiffly a drive follows.
solref_loop|n|seconds|How softly closed chains hold together.

[motionstudy]
plots|l||The curves that are recorded.
tracks|l||The drives, each with its joint and values over time.

[movecopybody]
store|x||
base|x||
message|x||
op|x||
from|x||

[paintface]
meshbody|x||
solidbody|x||
turn|n|D|How far the picture is turned.
size|n||How large the picture lies on the face.
offset|ln||How far the picture is moved on the face, in two directions.
look|o||The whole look, as an earlier answer gave it.
path|f||The picture to put on.
whole|y||Whether the whole body is painted.

[partfromspec]
geometry|x||
steel|x||
abs|x||
al|x||
alu|x||
aluminium|x||
aluminum|x||
fixtures|x||
loads|x||
mesh|x||
nu|x||
nylon|x||
pa|x||
pa12|x||
polyamide|x||
records|x||
rho|x||
select|x||
sigma_y|x||
ss|x||
stainless|x||
surfwork|x||
ti|x||
titanium|x||
axis|x||
direction|x||
label|x||
spec|x||
study|x||
type|x||
value|x||
force_n|n|newtons|The load the part carries.
reach_mm|n|mm|How far out the load hangs.
safety|n|times|How much stronger than needed the part is; 2 when left out.
material|t||The material, such as steel or aluminium.
text|t||The task in words, such as 300 N at 150 mm.

[pdfimport]
colors|y||Whether the colours are kept.
fills|y||Whether filled areas are taken.
vectors|y||Whether lines are taken.
text|y||Whether text is taken.
lineweights|y||Whether line widths are kept.
current|x||
kind|x||

[pdfadjust, pdfattach, pdfclip, pdfimport]
pdf|x||

[photomatch]
x|x||
y|x||
new_id|x||
z|x||
x_lines|l||Two lines in the photo along the x direction, each by two points in its pixels.
y_lines|l||Two lines in the photo along the y direction, each by two points in its pixels.
origin|ln|pixels|The place in the photo where the model has its zero.
end|ln|pixels|The other end of the known length in the photo.
length|n|mm|The true length from origin to end.

[plasticcheck]
samples|w||How many places are measured.
pull|v||The direction the mould opens.
method|t||auto, ray or sphere.

[plasticrule]
features|x||
rule|x||

[printfit]
tool|h||The inner part, which stays.
body|h||The outer part, which is cut.
gap|n|mm|The free space on every side.

[printgap]
other|h||The second part.
body|h||The first part.

[printsplit]
gap|n|mm|The play of the pins.
height|n|mm|The largest height of a piece.
body|h||The part to cut.

[printthread]
axis|v||The direction of the thread.
gap|n|mm|The play of the thread.
diameter|n|mm|The diameter of the thread, when no size is given.
length|n|mm|The length of the thread.
size|t||The size, such as M8.
kind|t||rod, hex_screw, socket_screw, nut, pair or hole.
mate|t||The other part: printed or metal.
hand|t||right or left.

[revedit]
revision|x||
description|t||The new words.
revisions|x||
tables|x||

[seamcheck, srfpatch]
samples|w||How many places along an edge are measured.

[simcontact]
a|o||The first faces, by a rule such as x 200, face 3 or all.
b|o||The second faces, by a rule such as z 10, face 3 or all.

[smtable]
source|t||Where the values come from.
tables|x||
set|x||
edit|x||
add|x||
gauges|x||
sets|l||The sets, each as {thickness, radius, points [[x, value]]}.
table|o||The whole table, as get returns it.
name|t||The table's name.
mode|t||What the values are: k for K-factors, ba for allowances, bd for deductions.
axis|t||What the points run over: angle or ratio.
tolerance|n|mm|How far a thickness may differ from a set.

[solidmove]
scale_origin|p|L|The point the size is changed about.
rotate|o||The turn, as {origin, axis, degrees}.
matrix|l||The position as a 4 by 4 matrix.

[patternrect]
step|p|L|How far each copy is moved, instead of spacing.
row_step|p|L|How far each row is moved, instead of row_spacing.

[patterncirc, -array]
rotate|x||

[draft]
value|n|D|The slope.
origin|p|L|A point of the plane where the size stays.
normal|x||

[srfblend]
continuity_a|w||The join at the first edge: 0 touches, 1 tangent, 2 curvature.
continuity_b|w||The join at the second edge: 0 touches, 1 tangent, 2 curvature.
influence|n|times|How far both edges pull.
influence_a|n|times|How far the first edge pulls.
influence_b|n|times|How far the second edge pulls.
method|t||How it is made; auto when left out.
body|x||
edge|x||
face|x||
report|x||

[srfmatch]
moving|o||The edge that moves, as {body, edge}.
target|o||The edge that stays, as {body, edge}.
body|x||
edge|x||
face|x||

[seamcheck]
body|x||
edge|x||
face|x||

[srfchamfer, srffillet, srfvarfillet]
chamfer|x||
fillet|x||
variable|x||
from|x||
kind|x||
distance|n|L|The first distance of a chamfer.
[srfvarfillet]
radii|l||The radii along the edge, each as [place from 0 to 1, radius].
radius|x||
distance|x||
distance2|x||
[srffillet]
radii|x||
distance|x||
distance2|x||
[srfchamfer]
radius|x||
radii|x||

[srfcontour]
curves|x||
targets|hs||The bodies that are cut.
base|p|L|The point the spacing is counted from.

[srfisocurve]
u|ln||The places in the first direction.
v|ln||The places in the second direction.
curves|x||
both|x||
param|x||
range|x||
count|x||
report|x||
dir|x||
knots|y||Whether a curve is made at every knot.
normalized|y||Whether u and v run from 0 to 1.
direction|t||u, v or both.

[srfnetwork, srfpatch]
iterations|w||How many rounds are made to come closer.
points|w||How many places along each curve are used.
degree|w||The degree of the surface, 1 to 8.
[srfpatch]
points|lp|L|Points the surface runs through.
segments|w||How many pieces it may have.
supports|l||Neighbour surfaces to match, each as {body, edge, order}.
order|x||

[srfedge]
style|t||curved or stretch.

[subdfillhole]
style|t||How the hole is filled: ngon, quads or star.

[revcloud, revcloud.freehand, revcloud.polygonal]
style|w||0 for normal, 1 for calligraphy.

[vscurrent]
style|t||The look of the model, such as shaded or wireframe.

[plotstyle]
style|t||The plot style of new objects, such as ByLayer.

[zebra]
style|t||zebra or isophote.
direction|t||vertical, horizontal or custom; custom takes axis.
axis|v||The direction of the stripes, for custom.
band|n|D|The width of a stripe.
isophote|x||
zebra|x||
mode|x||
light|v||The direction the light comes from, for isophote.
view|v||The direction it is looked at from.

[curvatureanalysis, deviation, draftanalysis, wallthickness, zebra]
targets|x||

[subddelete, subdcrease, subdmove, subdrotate, subdscale, subduncrease]
vertices|l||The points of the form, by their numbers.
edges|l||The edges of the form, each by the numbers of its two points.
faces|l||The faces of the form, by their numbers.
[subdbridge, subddivideface]
faces|l||The faces of the form, by their numbers.
[subdbridge, subdfillhole, subdinsertedge]
edges|l||The edges of the form, each by the numbers of its two points.
[subdextrude, subdrevolve]
profile|h||The closed curve to use.
[subdrotate]
axis|v||The direction of the axis.
delta|x||
factor|x||
[subdmove]
axis|x||
angle|x||
pivot|x||
factor|x||
[subdscale]
axis|x||
angle|x||
delta|x||
[subdsphere, subdcylinder]
segments|w||How many pieces around.

[sunlight]
sun|x||

[tablebreak]
heights|ln|L|The height of each part of the table.
max_height|n|L|The largest height of a part.
offsets|lp|L|How far each part is moved from its place.
repeat_bottom|y||Whether the last rows stand under every part.
repeat_top|y||Whether the heading stands over every part.
direction|t||Where the next part goes: right, left or down.
spacing|n|L|The gap between the parts.

[tablestyle]
header_row|y||Whether there is a row with column names.
title_row|y||Whether there is a row with a title.

[vaultmerge]
v|x||
cm|x||
cs|x||
ct|x||
cv|x||
dt|x||
ea|x||
ex|x||
fb|x||
ia|x||
info|x||
lv|x||
xv|x||
comment|x||
order|x||

[vaultverify]
object|x||
objects|x||
bad|x||
checked|x||
identical|x||
ok|x||
problem|x||
short|x||
versions|x||

[wallthickness]
max_vertices|w||The most points that are measured.
mode|x||
method|t||auto, ray or sphere.

[weldsymbol]
all_around|y||Whether the weld runs all around.
dashed|y||Whether the dashed line is drawn.
field_weld|y||Whether it is welded on site.

[plot, -plot]
style|x||

[arrangeplate]
spacing|n|mm|The free space between the parts.

[flatexport]
profile|t||What the layers are named for, such as bending.
version|t||The DXF version, such as R2018.

[camturnprofile]
profile|l|mm|The outline of the turned part, as points [radius, z].

[toolboxinsert]
offset|n|mm|How far it stands off its seat.
params|o||The sizes of the part, by name.
at|p|mm|Where it goes, when there is no hole.

[stretch]
window|lp|L|Two corners of a window; what it crosses is stretched.

[imageattach, pdfattach]
scale|n|times|The size; 1 is the size kept in the file.
width|n|L|The width in the drawing, instead of scale.

[insert, -insert, minsert, xattach, -xref]
position|p|L|Where to put it.

[lengthen]
to|p|L|Where the end goes, for dynamic.
value|n||The change, the percentage or the new total, as mode says; in document units, percent or degrees.
mode|t||delta, percent, total or dynamic.
angle|y||Whether the value is an angle, for an arc.
pick|p|L|A point near the end that changes.

[ellipse*]
distance|n|L|Half the length of the second axis.

[geomconstraint, gc*, dcaligned, dcangular, dcdiameter, dchorizontal, dclinear, dcradius, dcvertical]
force|y||Whether it is added although it contradicts others.
refs|l||The points or lines it holds, each by handle and part.
value|n||The size it holds, in document units or degrees.
type|x||
[geomconstraint]
type|t||The kind of constraint, such as parallel or tangent.
kind|t||The kind of constraint, such as parallel or tangent.
[mate]
force|y||Whether it is added although it contradicts others.
value|n||The distance in mm or the angle in degrees.
[mateedit, matedrive, jointdrive]
value|n||The new value, in mm or degrees.
[asmmove]
force|y||Whether a component that is fixed moves too.
[featrebuild]
force|y||Whether everything is built again, also what did not change.
[vaultbranch]
force|y||Whether it goes although its work is nowhere else.

[finishmark]
value|t||The finish, such as Ra 3.2.
[pmidim]
value|n|mm|The size; measured when left out.
[pmidatum, pmidim, pmitol]
offset|p|mm|How far the text stands from the face.

[boolcheck, boolop]
base|h||The body that stays.
tools|hs||The bodies that cut or join.
op|t||What is done: union, subtract or intersect.

[vplayer]
value|t||The value of the property, such as a colour.
[thickness]
value|n|L|The thickness that new objects get.
[ltscale]
value|n|times|The scale of all linetypes.
[lweight]
value|n|1/100 mm|The line weight that becomes current.
[setvar]
value|nt||The new value.

[viewsection]
kind|t||The kind of section; a wrong word is answered with the right ones.
direction|x||
flip|y||Whether the section looks the other way.
[viewdim]
kind|t||linear, aligned, radius, diameter or ordinate.
text|t||The text instead of the measured size.
[viewaux, viewdetail, viewprojected, viewsection]
gap|n|mm|The free space to the parent view.
[viewdetail]
radius|n|L|The radius of the circle that is shown.
center|p|L|The middle of the circle that is shown.

[measuregeom]
mode|t||distance, radius, angle, area, volume or quick.
height|n|L|The height of a volume over the area.
[volume.measure]
height|n|L|The height over the area.
add|hs||The objects whose area is added.

[requestlist]
text|t||Only those that hold these words.
kind|t||Only this kind: rfi, submittal, review or transmittal.
status|t||Only those in this state.
ids|lt||Only these.

[featadd]
angle|x||
cut|x||
depth|x||
kind|x||
path|x||
sections|x||
sketch|x||
type|t||The type of feature, such as extrude or fillet.

[draftanalysis]
lower|n|D|The slope below which a face counts as undercut.
upper|n|D|The slope from which a face counts as good.
mode|x||

[pedit]
angle|n|D|The direction of the tangent.
[splinedit]
tolerance|n|L|How far the curve may lie from its points.
point|p|L|The new place of the point.

[sheetpublish]
pdf|x||
[plasticgroove, plasticlip, plasticrib, plasticboss, snaphook, sm*]
type|x||
cut|x||
path|x||
sections|x||
kind|x||
sketch|t||The sketch's id or name.

[bramp]
direction|n|D|The direction it climbs to.
slope|n|percent|How steep it is; 8.33 when left out.
shape|t||straight, l, u or zigzag.
turn|t||The side it turns to: left or right.
flight|n|mm|The most one flight climbs before a landing.
landing|n|mm|The length of a landing.
width|n|mm|The width.
rise|n|mm|The height climbed; the height of the storey when left out.
thickness|n|mm|The thickness.
material|t||What it is made of, such as Concrete or Steel.
start|p|mm|Where it starts.

[bseparator]
start|p|mm|One end of the line.
end|p|mm|The other end.

[bobject]
definition|t||The object in the library.
at|p|mm|Where it stands.
params|o||The sizes of the object, by name.
rotation|n|D|The turn, counter-clockwise.

[bspace]
name|t||The name of the room, which it needs.
number|t||The number of the room.
outline|lp|mm|The outline, in order.
height|n|mm|The height; the height of the storey when left out.
finishes|o||The finishes, as {floor, base, wall, ceiling}.
department|t||The part of the organisation it belongs to.
occupancy|t||The use of the room.
follow|p|mm|A point inside walls; the outline then follows them.
room_type|t||The room type's id.
holes|l|mm|The openings in the outline, each by its points.

[bconnect]
type|t||The kind of connection, such as endplate, fin, clip, splice, gusset, moment or baseplate.
members|lt||The ids of the members: two, or one column for a base plate or a cap.
end|t||The end of the beam: start or end.
bolts|o|mm|The bolts, as {rows, cols, d, pitch, gauge, grade}.
plate|o|mm|The plate, as {t, w, h, grade}.
weld|n|mm|The size of the welds.
forces|o|kN and kNm|The design forces, as {V, N, M}.
edge|n|mm|The distance from the bolts to the edge.
gap|n|mm|The gap between beam and support.
slot|n|mm|The length of slotted holes; 0 for round ones.
grout|n|mm|The size of the grout hole.
angle|o|mm|The angle of a clip, as {a, b, t}.
stiffeners|y||Whether stiffeners are added.
field|y||Whether it is made on site.

[bclassify]
code|t||The code of the class, such as Ss_25_10.
[vaultrevise, revadd]
title|t||What the revision is called.
[simreport, requestexport]
title|t||The heading on the first page.
[bomtable, revtable]
title|t||The heading of the table.
[surveyfile]
order|t||What the columns hold; auto finds it.
[brailing]
path|lp|mm|The line it follows, when it stands on no stair or ramp.
host|t||The stair or ramp it stands on.
side|t||The side of the stair: left or right.
spacing|n|mm|The distance between posts.
infill|t||none, balusters, rails or glass.
[bdoor, bwindow]
material|t||What it is made of, by name.
[bview]
phase|t||The phase the view shows.
phase_filter|t||What is shown: all, complete, before or changes.
[-view, view, -vports, vports, ucs]
names|lt||Several names to delete at once.
[bwall, bslab, broof, bcolumn, bbeam, bstair, bdoor, bwindow, bcurtain, brailing]
type|t||The id of the element type it takes its make-up from.
[brailing]
material|t||What it is made of, such as Steel.
[smbendrelief]
bends|l||The bends that get a relief, as smbends lists them.
[mtext]
exact|y||Whether the lines keep their distance also where letters are larger.
"""


def _read(text: str) -> tuple:
    general, special, heads = {}, [], None
    for line in text.strip().splitlines():
        line = line.strip()
        if line.startswith("["):
            heads = tuple(h.strip() for h in line.strip("[]").split(","))
        elif line:
            name, kind, unit, words = line.split("|")
            entry = (KINDS[kind], {"L": "length", "D": "degrees"}.get(unit, unit), words)
            if heads:
                special.append((heads, name, entry))
            else:
                general[name] = entry
    return general, special


GENERAL, SPECIAL = _read(TEXT)


@functools.lru_cache(maxsize=2048)
def of(command: str) -> dict:
    """The texts that count for this command only. A text without words marks a name that is only a word in a table and no parameter."""
    return {name: entry for heads, name, entry in SPECIAL if any(h == command or "*" in h and fnmatch.fnmatchcase(command, h) for h in heads)}
