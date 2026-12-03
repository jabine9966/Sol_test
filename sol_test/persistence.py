import json,os,tempfile
from .config import STATE
DEFAULT={"schema_version":1,"trades":{},"predictions":[],"strategy_registry":{"consensus":{"version":"1.0.0","status":"active"}},"optimization_audit":[],"last_successful_run_ms":None,"data_quality":{}}
def load():
 if not STATE.exists():return json.loads(json.dumps(DEFAULT))
 with STATE.open(encoding="utf-8") as f:s=json.load(f)
 for k,v in DEFAULT.items():s.setdefault(k,v)
 return s
def save(s):
 STATE.parent.mkdir(parents=True,exist_ok=True);fd,p=tempfile.mkstemp(dir=STATE.parent)
 with os.fdopen(fd,"w",encoding="utf-8") as f:json.dump(s,f,ensure_ascii=False,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
 os.replace(p,STATE)
