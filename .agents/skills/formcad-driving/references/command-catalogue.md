# Command catalogue by registry group

Generated from the live registry; names marked with a star have no programmatic form or are barred to outside agents (use the FormCAD window). Regenerate the live tool list with scripts/list_tools.py, which is authoritative.

Counts when generated: 727 commands, 693 MCP tools (23 fixed formcad_ tools plus cmd_[id] tools), 40 in the core set. Added by hand in 0.26.0: imageattach and pdfattach (block), imageclip, pdfclip, imageadjust and pdfadjust (modify). Added by hand in 0.27.0: gcmidpoint (constraints). Added by hand in 0.28.0: holetable, holetableupdate, revtable, revadd, revedit and revremove (annotation), asmresolve and asmlightweight (solids). Added by hand in 0.29.0: srffillet, srfchamfer, srfvarfillet, srfuntrim, srfshrink and srfpoints (solids). Added by hand in 0.30.0: crvproject, crvpull, srfcontour, srfisocurve, bend, flow, flowsrf, cage, cageedit and cageoff (solids). Added by hand in 0.81.0: every command registered since, checked against the registry. Checked again in 0.91.0: 994 commands, 15 tools in the first list, 78 tools beside the commands. Most of these names are run with `formcad_execute`; the standard profile lists few of them as tools. Costing, DFM, design check and sustainability have no commands or MCP tools: they are engine routes only (see sub-skills/manufacture).

## Contents

- additive
- annotate
- annotation
- automation
- block
- building
- constraints
- draw
- edit
- extra
- file
- format
- harness
- inquiry
- insert
- layout
- lisp
- macro
- modify
- output
- review
- script
- settings
- solids
- toolbox
- tools
- vault
- view

## additive

additiveexport sendtoslicer

## annotate

-dimstyle dim dimaligned dimangular dimarc dimbaseline dimbreak dimcenter dimcontinue dimdiameter dimdisassociate dimedit dimedit.oblique diminspect dimjogged dimjogline dimlinear dimordinate dimoverride dimradius dimreassociate dimregen dimspace dimstyle dimstyle.compare* dimstyle.current* dimstyle.delete* dimstyle.dimension dimstyle.list* dimstyle.override* dimstyle.rename* dimstyle.update dimtedit dimtedit.angle dimtedit.center dimtedit.home dimtedit.left dimtedit.right qdim

## annotation

aiobjectscaleadd aiobjectscaleremove annoallvisible annoreset annotationvisibility annoupdate autoballoon balloon bomtable bomupdate centermark centermarks datalink datalinkupdate datumsym drawdetail finishmark gdtedit gdtframe holecallouts holetable holetableupdate leader mleader mleaderalign mleadercollect mleaderedit mleaderedit.add* mleaderedit.remove* modelitems objectscale revadd revedit revremove revtable scalelistedit sectionhatch table table.align table.border table.cellstyle table.colwidth table.deletecolumn table.deleterow table.fill table.format table.formula table.insertcolumn table.insertrow table.merge table.recalc table.rowheight table.setcell table.textheight table.unmerge tablebreak tabledit tableexport titleblock viewbaseline viewdim viewordinate weldcuttable weldcutupdate weldsymbol

## automation

pluginenable* plugins

## block

-xref bclose bdescription bedit bsave bsaveas dynblock.define dynblock.drag dynblock.grips dynblock.props dynblock.read dynblock.set imageattach pdfattach refclose refedit refset resetblock xattach xbind xclip xopen xref

## constraints

autoconstrain constraintbar constraintinfer constraintsettings constraintstatus dcaligned dcangular dcdiameter dcdisplay dchorizontal dclinear dcradius dcvertical delconstraint dimconstraint gcblock gccoincident gccollinear gcconcentric gcequal gcfix gchorizontal gcmidpoint gcparallel gcperpendicular gcsmooth gcsymmetric gctangent gcvertical geomconstraint parameters parametersclose sketch sketchdefine sketchdim sketchrelations sketchstatus

## draw

-attdef -block -hatch -insert 3dpoly addselected* arc arc.continue* arc.csa* arc.cse* arc.csl* arc.sca* arc.sce* arc.scl* arc.sea* arc.sed* arc.ser* attdef base block blocks.list blockspalette boundary centerline circle circle.2p* circle.3p* circle.cd* circle.ttr circle.ttt crv crvblend crvinterp divide donut ellipse ellipse.arc ellipse.axis gradient hatch hatch.patterns hatchpick helix insert line measure mline mtext pline point point.multiple polygon ray rectang region revcloud revcloud.freehand revcloud.polygonal minsert rectang.3p slot solid spline spline.cv text wipeout xline

## edit

copybase copyclip cutbase cutclip filter find mredo* pasteblock pasteclip pasteorig qselect redo spell u undo

## extra

breakline

## file

-purge -wblock audit close closeall compare compareclose compareexport comparenext compareprevious dataextraction defaultsaveformat drawingrecovery export filelosses import lesson new newfromtemplate open opensample purge qnew qnewtemplate recover save saveas surveyfile wblock

## format

-layer* -linetype -style -units color copytolayer ddptype laycur laydel layer layer.apply layer.current layer.delete layer.filter layer.list layer.merge layer.new layer.rename layer.set layer.state layerp layerstate* layfrz layiso laylck laymch laymcur laymrg layoff layon laythw layulk layuniso laytrans laywalk limits linetype ltscale lweight mleaderstyle mlstyle rename standards standardsbatch style style.current style.delete style.list style.rename tablestyle thickness units

## harness

harness harnessexport

## inquiry

analysisoff analyzeshapes analyzeusage angle.measure area bodymass cal count countlist counttable crvcont curvatureanalysis curvaturecomb dblist* deviation dist* draftanalysis id* impliedloops inspectdrawing list massprop measuregeom nakededges queryentities querytexts quickcalc.pick radius.measure seamcheck status surfreport time volume.measure wallthickness weldcutlist zebra

## insert

pdfimport

## layout

etransmit layout layout.copy layout.delete layout.list layout.move layout.new layout.rename layout.saveas layout.set layout.template model mspace mview pagesetup partdrawing pspace sheetlist sheetpackage sheetpublish sheetset viewaux viewbase viewbroken viewcrop viewcutout viewdelete viewdetail viewedit viewport.list viewport.set viewprojected viewprojection viewsection viewupdate vpclip vplayer vpmax vpmin

## lisp

appload* lisp

## macro

lispconsole macroplay* macrorecord macrorecorder macrosave* macrostop

## modify

-array -attedit align array arrayclose arrayedit arraypath arraypath.simple arraypolar arrayrect attedit attsync battman blend block.description blockdesc blockreplace break breakatpoint burst chamfer change chprop chspace copy crvdegree crvextend crvfit crvknot crvmatch crvoffset crvperiodic crvrebuild crvreverse crvsimplify crvsub draworder draworderabove drawordertoback drawordertofront draworderunder erase explode extend fillet flatten gumball hatchedit hatchtoback imageadjust imageclip intersect join justifytext lengthen matchprop mirror mledit mocoro move ncopy offset oops overkill pdfadjust pdfclip pedit properties properties.set reverse rotate scale scaletext select* selectall* selectsimilar setbylayer splinedit stretch subtract tcase tcount textalign textedit trim txt2mtxt union

## output

-plot bomexport exportpdf plot plotstyle plottermanager pngout preview publish stylesmanager svgout

## review

requestedit requestexport requestlist requeststep reviewround reviewshare rfi submittal transmittal

## script

delay resume rscript script

## settings

aliasedit* asmsearch* docprops* dsettings dynmode elev fill* gdtstyle* getvar* grid isodraft isoplane lwdisplay materiallib* matesettings* modeltol* motionsettings* multiple* ortho osnap otrack polar qpmode reinit* selectioncycling setvar snap sysvars* transparencydisplay

## solids

arrangeplate asmbom asmconfig asmembed asmfind asmflags asminsert asmlightweight asmmove asmpattern asmrebase asmrefresh asmreload asmremove asmreplace asmresolve bend blendedge boardstep* boolcheck boolop box cage cageedit cageoff camdelete camexport camfeatures camgenerate cammachine camnest camnestexport camop camprobe camprocess camsetup camtime camtool camturnprofile chamferedge combine cone config contactset crvproject crvpull cylinder designtable drillexport* dynamics ecaderc ecadpush* ecadsync* explodeview extrude featadd featcut featdelete featedit featextrude featforcerebuild featrebuild featrevolve featrevolvecut featrollback featsuppress featunsuppress features filletedge flatexport flatpattern flow flowsrf genapply genrun gerberexport* idfexport* info3dm interfere interferesweep joint jointdelete jointdrive jointedit jointlink jointlinkdelete mate matedelete matedrag matedrive mateedit material matesolve matestatus meshboolean meshfill meshfromsolid meshintersect meshnaked meshreduce meshremesh meshrepair meshreport meshsection meshselfx meshsubtract meshtobrep meshunify meshunion meshweld moldblock moldclear molddraft moldfitting moldparting moldsettings moldsplit motionstudy movecopybody orientstudy partauto partprops partsketch partsketchdone partworkspace pcbdrc pipebender pipecutlist pipeexport pipefitting piperoute pipespec plasticboss plasticcheck plasticgroove plasticlip plasticrib plasticrule pmidatum pmidelete pmidim pmiedit pmitol refgeo schemdevice schemdraw schemexport schemnumber schemwire schemwirelist simcontact simcontrol simfixture simload simmaterial simprobe simreport simrun simstudy slice smbaseflange smbendrelief smbends smcheck smconvert smcornerrelief smedgeflange smhem smjog smmiterflange smrule smsketchbend smtable snaphook solidmove sphere splitbody srfblend srfchamfer srfcontour srfedge srfextend srfextrude srffillet srfisocurve srfjoin srfloft srfmatch srfnetwork srfoffset srfpatch srfplanar srfpoints srfrevolve srfshrink srfsplit srfsweep srftrim srfuntrim srfvarfillet subdbox subdbridge subdconvert subdcrease subdcylinder subddelete subddisplay subddivideface subdextrude subdfillhole subdinfo subdinsertedge subdmove subdplane subdquadball subdrevolve subdrotate subdscale subdsphere subdsymmetry subdtorus subduncrease topoapply toporun toposhape torus weldendcap weldframe weldgusset weldjoint weldmember

bodydelete bodygroup bodyrename compclose compedit compexplode component compplace compset compunique deleteface draft facedraw faceerase facepull facestroke hole loft mirrorbody moveface offsetface outliner paintface partfromspec patterncirc patternrect pushpull revolve rib roundedge sectionanalysis shell sketchconstruction sketchfinish sketchintersect sketchplane sketchproject solidintersect solidsubtract solidunion srfrebuild srfunroll sweep sweepalong

compopening faceoffset moveedge printcheck printcopies printfill printfit printgap printplace printplay printsplit printthread sketchconvert

## toolbox

inspection inspectionexport mbdview toolboximport toolboxinsert

## tools

-group analysisramp* graph* graphbake graphconnect graphdisconnect graphexport graphgroup graphimport graphnew graphnode graphparams graphrun graphungroup group groupedit groups.list help pickstyle ungroup

## vault

vaultbranch vaultcheckin vaultcheckout vaultcomment vaultcreate* vaultdiff vaultgc* vaultlock* vaultlog vaultmerge vaultpin* vaultrevise* vaultstate* vaulttag vaultundo vaultverify vaultwhereused

## building

bbodies bclassify bcobie bcolumn bconnect bcurtain bdoor bexport bfind bgrid bmass bmassbuild bnc1 bobject boption bpublish brailing brebarmesh broof bsheet bsheetset bslab bspace bspaces bstair bstatus bstorey bsurface blandxml bpushpull bdae bgbxml bview bwall bwindow bbeam bcloud bdimdrop bdimlock bdimsize bflip bids bnc1in bphase bplan bplandim bramp brevision broomtype bseparator bsteelissue bsteelset bwallbox bworkset takeoffjob

## view

-view -vports attdisp guideline3d hideobjects isolateobjects pan photomatch redraw regen regenall sectionbox sunlight unisolateobjects view viewscene vports zoom 2dview 3dorbit about closeallother commandline commandlinehide filetab filetabclose hide hidepalettes livesection menubar navvcube options plan propertiesclose quit render renderwin saveall showpalettes statusbar textscr toolpalettes toolpalettesclose ucs ucsicon ucsman vpoint vscurrent zoomall zoomextents zoomprevious
