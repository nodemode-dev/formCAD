use std::path::PathBuf;

use serde_json::{Map, Value};
use tauri::{AppHandle, Manager};

const FILE: &str = "window-store.json";
const MAX_BYTES: usize = 8 * 1024 * 1024;

fn file(app: &AppHandle) -> Option<PathBuf> {
    app.path().app_config_dir().ok().map(|dir| dir.join(FILE))
}

fn saved(app: &AppHandle) -> Map<String, Value> {
    file(app)
        .and_then(|path| std::fs::read_to_string(path).ok())
        .and_then(|text| serde_json::from_str::<Map<String, Value>>(&text).ok())
        .map(|map| map.into_iter().filter(|(_, value)| value.is_string()).collect())
        .unwrap_or_default()
}

pub fn script(app: &AppHandle, origin: &str) -> String {
    let entries = Value::Object(saved(app)).to_string();
    format!(
        "(function(){{if(window.location.origin!=={origin:?}||window.top!==window)return;var s;try{{s=window.localStorage;}}catch(e){{return;}}if(!s)return;var saved={entries};try{{for(var k in saved){{if(Object.prototype.hasOwnProperty.call(saved,k))s.setItem(k,saved[k]);}}}}catch(e){{}}\
var P=Storage.prototype,set=P.setItem,del=P.removeItem,clr=P.clear,t=0;\
function save(){{t=0;var all={{}};for(var i=0;i<s.length;i++){{var k=s.key(i);if(k!==null)all[k]=s.getItem(k);}}var I=window.__TAURI_INTERNALS__;if(I)I.invoke('window_store_set',{{entries:all}}).catch(function(){{}});}}\
function later(o){{if(o===s&&!t)t=setTimeout(save,250);}}\
P.setItem=function(k,v){{set.call(this,k,v);later(this);}};P.removeItem=function(k){{del.call(this,k);later(this);}};P.clear=function(){{clr.call(this);later(this);}};\
window.addEventListener('pagehide',function(){{if(t){{clearTimeout(t);save();}}}});document.addEventListener('visibilitychange',function(){{if(document.visibilityState==='hidden'&&t){{clearTimeout(t);save();}}}});}})();"
    )
}

#[tauri::command]
pub fn window_store_set(app: AppHandle, entries: Map<String, Value>) -> Result<(), String> {
    let kept: Map<String, Value> = entries.into_iter().filter(|(_, value)| value.is_string()).collect();
    let text = Value::Object(kept).to_string();
    if text.len() > MAX_BYTES {
        return Err("The window's settings are larger than 8 MB and were not kept.".into());
    }
    let path = file(&app).ok_or("FormCAD has no settings folder on this computer.")?;
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    let part = path.with_extension("json.tmp");
    std::fs::write(&part, text).map_err(|e| e.to_string())?;
    std::fs::rename(&part, &path).map_err(|e| e.to_string())
}
