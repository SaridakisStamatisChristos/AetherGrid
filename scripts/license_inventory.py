"""Inventory actual installed distributions and copy available license notices."""
import hashlib,importlib.metadata as md,json,sys
from pathlib import Path

def main():
    root=Path(sys.argv[1]);root.mkdir(parents=True,exist_ok=True)
    report=[]
    for d in sorted(md.distributions(),key=lambda x:x.metadata["Name"].lower()):
        name=d.metadata["Name"];version=d.version
        entries=[]
        for p in d.files or []:
            parts=Path(str(p)).parts
            if not any(x.lower().startswith(("license","copying","notice","authors")) for x in parts):continue
            source=d.locate_file(p)
            if not source.is_file():continue
            data=source.read_bytes()
            # Preserve text/bytes under unique filenames; no path traversal.
            digest=hashlib.sha256(data).hexdigest()
            target=root/(name.replace("/","_")+"-"+digest[:12]+"-"+Path(str(p)).name)
            target.write_bytes(data);entries.append({"path":target.name,"sha256":digest})
        report.append({"name":name,"version":version,"license_expression":d.metadata.get("License-Expression"),"license":d.metadata.get("License"),"classifiers":d.metadata.get_all("Classifier") or [],"license_files":entries})
    (root/"inventory.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
if __name__=="__main__":main()
