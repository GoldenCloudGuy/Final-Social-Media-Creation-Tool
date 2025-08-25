import os
import json
from typing import Optional, Dict, Any

import requests
from fastapi import FastAPI, Request, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

app = FastAPI(title="Social Media Constructor")

templates = Jinja2Templates(directory="templates")


CONFIG_DIR = "/app/data"
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")


def ensure_config_dir() -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)


def default_config() -> Dict[str, Any]:
    return {
        "basic_local_ai": {"port": 5000},
        "powerpoint_editor": {"port": 5000},
    }


def read_config() -> Dict[str, Any]:
    ensure_config_dir()
    if not os.path.exists(CONFIG_FILE):
        cfg = default_config()
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        return cfg
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default_config()


def write_config(cfg: Dict[str, Any]) -> None:
    ensure_config_dir()
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def host_base(port: int) -> str:
    # Prefer host.docker.internal for cross-container -> host calls
    return f"http://host.docker.internal:{port}"


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    cfg = read_config()
    basic_port = cfg.get("basic_local_ai", {}).get("port", 5000)
    ppt_port = cfg.get("powerpoint_editor", {}).get("port", 5000)
    return templates.TemplateResponse(
        "index.html",
        {"request": request, "basic_port": basic_port, "ppt_port": ppt_port},
    )


@app.post("/configure")
def configure_ports(basic_port: int = Form(...), ppt_port: int = Form(...)):
    cfg = read_config()
    cfg["basic_local_ai"]["port"] = basic_port
    cfg["powerpoint_editor"]["port"] = ppt_port
    write_config(cfg)
    return RedirectResponse(url="/", status_code=303)


@app.get("/health")
def health_check():
    return {"status": "healthy"}


# -------- Basic-Local-AI proxies --------
@app.get("/basic/health")
def basic_health():
    cfg = read_config()
    port = cfg["basic_local_ai"]["port"]
    try:
        r = requests.get(f"{host_base(port)}/health", timeout=10)
        return JSONResponse(status_code=r.status_code, content=r.json())
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})


@app.post("/basic/generate")
def basic_generate(prompt: str = Form(...)):
    cfg = read_config()
    port = cfg["basic_local_ai"]["port"]
    try:
        r = requests.post(f"{host_base(port)}/generate", json={"prompt": prompt}, timeout=180)
        return JSONResponse(status_code=r.status_code, content=r.json())
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})


# -------- PowerPoint Editor proxies --------
@app.get("/ppt/health")
def ppt_health():
    cfg = read_config()
    port = cfg["powerpoint_editor"]["port"]
    try:
        r = requests.get(f"{host_base(port)}/health", timeout=10)
        return JSONResponse(status_code=r.status_code, content=r.json())
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})


@app.post("/ppt/upload")
def ppt_upload(file: UploadFile = File(...)):
    cfg = read_config()
    port = cfg["powerpoint_editor"]["port"]
    try:
        files = {"file": (file.filename, file.file, file.content_type or "application/octet-stream")}
        r = requests.post(f"{host_base(port)}/upload", files=files, timeout=120)
        return JSONResponse(status_code=r.status_code, content=r.json())
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})


@app.get("/ppt/templates")
def ppt_templates():
    cfg = read_config()
    port = cfg["powerpoint_editor"]["port"]
    try:
        r = requests.get(f"{host_base(port)}/templates", timeout=20)
        return JSONResponse(status_code=r.status_code, content=r.json())
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})


@app.get("/ppt/results")
def ppt_results():
    cfg = read_config()
    port = cfg["powerpoint_editor"]["port"]
    try:
        r = requests.get(f"{host_base(port)}/results", timeout=20)
        return JSONResponse(status_code=r.status_code, content=r.json())
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})


@app.post("/ppt/process")
def ppt_process(template_name: str = Form(...), replacements_json: str = Form("{}")):
    cfg = read_config()
    port = cfg["powerpoint_editor"]["port"]
    try:
        replacements = json.loads(replacements_json) if replacements_json else {}
    except Exception:
        return JSONResponse(status_code=400, content={"status": "error", "message": "Invalid JSON for replacements"})
    try:
        r = requests.post(
            f"{host_base(port)}/process",
            json={"template_name": template_name, "replacements": replacements},
            timeout=120,
        )
        return JSONResponse(status_code=r.status_code, content=r.json())
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})


@app.get("/ppt/download/{filename}")
def ppt_download(filename: str):
    cfg = read_config()
    port = cfg["powerpoint_editor"]["port"]
    try:
        r = requests.get(f"{host_base(port)}/download/{filename}", stream=True, timeout=120)
        if r.status_code != 200:
            try:
                return JSONResponse(status_code=r.status_code, content=r.json())
            except Exception:
                return JSONResponse(status_code=r.status_code, content={"status": "error", "message": "Download failed"})
        def iter_stream():
            for chunk in r.iter_content(chunk_size=8192):
                if chunk:
                    yield chunk
        return StreamingResponse(iter_stream(), media_type=r.headers.get("content-type", "application/octet-stream"))
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})



