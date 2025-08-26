import os
import json
import re
from datetime import datetime
from typing import Optional, Dict, Any

import requests
from fastapi import FastAPI, Request, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

app = FastAPI(title="Social Media Constructor")

templates = Jinja2Templates(directory="templates")


CONFIG_DIR = "/app/data"
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
DESIGNS_DIR = os.path.join(CONFIG_DIR, "designs")


def ensure_config_dir() -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    os.makedirs(DESIGNS_DIR, exist_ok=True)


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


def slugify_filename(text: str) -> str:
    s = text.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = s.strip("-")
    return s or "topic"


def extract_json_from_text(text: str) -> Optional[Dict[str, Any]]:
    try:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return None
        candidate = text[start:end + 1]
        return json.loads(candidate)
    except Exception:
        return None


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


# -------- Instagram design generation --------
@app.post("/design/instagram")
def design_instagram(topic: str = Form(...)):
    cfg = read_config()
    port = cfg["basic_local_ai"]["port"]

    system_instructions = (
        "Erzeuge NUR gültiges, minimales JSON ohne Einleitung, Erklärungen oder Markdown. "
        "Halte dich exakt an dieses Schema. Alle Texte in freundlichem 'du'-Ton auf Deutsch. "
        "Slides: 4 bis 6 Einträge. 'cover_title' und jede 'title' sehr kurz und prägnant. "
        "'icon_suggestion' sind nur ein einzelnes Stichwort wie 'handshake', 'briefcase', 'checklist'."
    )

    schema_hint = (
        '{\n'
        '  "platform": "instagram",\n'
        '  "topic": "<THEMA>",\n'
        '  "cover_title": "string",\n'
        '  "slides": [\n'
        '    { "title": "string", "icon_suggestion": "string" }\n'
        '  ],\n'
        '  "caption": "string",\n'
        '  "pinned_comment": "string"\n'
        '}'
    )

    prompt = (
        f"{system_instructions}\n\n"
        f"Thema: '{topic}'.\n\n"
        f"Gib die Antwort ausschließlich als JSON im folgenden Schema zurück (kein Codeblock):\n{schema_hint}\n"
    )

    try:
        r = requests.post(f"{host_base(port)}/generate", json={"prompt": prompt}, timeout=180)
        if r.status_code != 200:
            try:
                return JSONResponse(status_code=502, content={"status": "error", "message": r.json()})
            except Exception:
                return JSONResponse(status_code=502, content={"status": "error", "message": "Upstream error"})

        data = r.json()
        generated_text = (data or {}).get("generated_text", "")
        design = extract_json_from_text(generated_text)
        if not design:
            return JSONResponse(status_code=500, content={"status": "error", "message": "AI did not return valid JSON"})

        # Normalize required fields
        design.setdefault("platform", "instagram")
        design.setdefault("topic", topic)

        # Save to file
        ensure_config_dir()
        filename = f"instagram_{slugify_filename(topic)}_{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}.json"
        filepath = os.path.join(DESIGNS_DIR, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(design, f, ensure_ascii=False, indent=2)

        return JSONResponse(status_code=200, content={
            "status": "success",
            "filename": filename,
            "design": design
        })
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})


@app.get("/designs")
def list_designs():
    ensure_config_dir()
    try:
        files = [f for f in os.listdir(DESIGNS_DIR) if f.endswith(".json")]
        files.sort(reverse=True)
        return {"status": "success", "files": files}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})


@app.get("/designs/download/{filename}")
def download_design(filename: str):
    try:
        path = os.path.join(DESIGNS_DIR, filename)
        if not os.path.isfile(path):
            return JSONResponse(status_code=404, content={"status": "error", "message": "Not found"})
        with open(path, "rb") as f:
            data = f.read()
        return StreamingResponse(iter([data]), media_type="application/json")
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})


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


# Additional PPT proxies used by Instagram workflow
@app.post("/ppt/delete-slides")
def ppt_delete_slides(template_name: str = Form(...), slide_indices_json: str = Form("[]")):
    cfg = read_config()
    port = cfg["powerpoint_editor"]["port"]
    try:
        indices = json.loads(slide_indices_json) if slide_indices_json else []
        if not isinstance(indices, list):
            return JSONResponse(status_code=400, content={"status": "error", "message": "slide_indices_json must be a JSON array"})
    except Exception:
        return JSONResponse(status_code=400, content={"status": "error", "message": "Invalid JSON for slide_indices_json"})
    try:
        r = requests.post(
            f"{host_base(port)}/delete-slides",
            json={"template_name": template_name, "slide_indices": indices},
            timeout=120,
        )
        return JSONResponse(status_code=r.status_code, content=r.json())
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})


@app.get("/ppt/debug-template/{filename}")
def ppt_debug_template(filename: str):
    cfg = read_config()
    port = cfg["powerpoint_editor"]["port"]
    try:
        r = requests.get(f"{host_base(port)}/debug-template/{filename}", timeout=60)
        return JSONResponse(status_code=r.status_code, content=r.json())
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(e)})


