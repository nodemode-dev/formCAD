import { commands } from './ui/commands';
import { docStore } from './ui/doc-store';
import { buildMenus, ENGINE_COMMANDS } from './ui/menu-spec';
import { idsOf, TOOL_SETS } from './ui/tool-sets';
import { view3d } from './view3d/mount';

Object.assign(window, { formcadShell: { commands, docStore, buildMenus, ENGINE_COMMANDS, idsOf, TOOL_SETS, view3d } });
