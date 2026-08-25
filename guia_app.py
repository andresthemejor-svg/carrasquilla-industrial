"""Servidor web simple para publicar y consultar guias escolares."""

from __future__ import annotations

from email.parser import BytesParser
from email.policy import default
import json
import os
import re
import uuid
from datetime import datetime
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote


BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"
UPLOADS_DIR = BASE_DIR / "uploads"
DATA_DIR = BASE_DIR / "datos_guias"
GUIDES_FILE = DATA_DIR / "guias.json"
TEACHERS_FILE = DATA_DIR / "docentes.json"
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin")


def ensure_storage() -> None:
    PUBLIC_DIR.mkdir(exist_ok=True)
    UPLOADS_DIR.mkdir(exist_ok=True)
    DATA_DIR.mkdir(exist_ok=True)
    if not GUIDES_FILE.exists():
        GUIDES_FILE.write_text("[]", encoding="utf-8")
    if not TEACHERS_FILE.exists():
        TEACHERS_FILE.write_text("[]", encoding="utf-8")


def read_guides() -> list[dict]:
    ensure_storage()
    try:
        return json.loads(GUIDES_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def write_guides(guides: list[dict]) -> None:
    ensure_storage()
    GUIDES_FILE.write_text(
        json.dumps(guides, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def read_teachers() -> list[dict]:
    ensure_storage()
    try:
        return json.loads(TEACHERS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def write_teachers(teachers: list[dict]) -> None:
    ensure_storage()
    TEACHERS_FILE.write_text(
        json.dumps(teachers, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def clean_id(value: str) -> str:
    return re.sub(r"\D+", "", value)


def clean_filename(filename: str) -> str:
    name = Path(filename).name.strip()
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name)
    return name or "guia"


class GuiaHandler(SimpleHTTPRequestHandler):
    """Atiende la interfaz, los archivos subidos y una API minima."""

    def translate_path(self, path: str) -> str:
        decoded = unquote(path.split("?", 1)[0])
        if decoded.startswith("/uploads/"):
            rel = decoded.removeprefix("/uploads/").lstrip("/")
            return str((UPLOADS_DIR / rel).resolve())
        if decoded == "/":
            return str(PUBLIC_DIR / "index.html")
        return str((PUBLIC_DIR / decoded.lstrip("/")).resolve())

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self) -> None:
        if self.path.startswith("/api/guides"):
            self.send_json(read_guides())
            return
        super().do_GET()

    def do_POST(self) -> None:
        if self.path == "/api/teachers":
            self.create_teacher()
            return
        if self.path == "/api/teachers/login":
            self.login_teacher()
            return
        if self.path != "/api/guides":
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        fields, files = self.parse_multipart_form()

        teacher_id = clean_id(self.headers.get("X-Teacher-Id", ""))
        teacher = self.find_teacher(teacher_id)
        if not teacher:
            self.send_json({"error": "Debes ingresar con una cedula registrada."}, HTTPStatus.UNAUTHORIZED)
            return

        title = fields.get("title", "").strip()
        subject = fields.get("subject", "").strip()
        grade = fields.get("grade", "").strip()
        description = fields.get("description", "").strip()
        if not title or not subject or not grade:
            self.send_json({"error": "Titulo, area y grado son obligatorios."}, HTTPStatus.BAD_REQUEST)
            return

        stored_name = ""
        original_name = ""
        file_item = files.get("file")
        if file_item and file_item["filename"]:
            original_name = clean_filename(file_item["filename"])
            stored_name = f"{uuid.uuid4().hex}_{original_name}"
            with (UPLOADS_DIR / stored_name).open("wb") as output:
                output.write(file_item["content"])

        guide = {
            "id": uuid.uuid4().hex,
            "title": title,
            "subject": subject,
            "grade": grade,
            "description": description,
            "teacherCedula": teacher["cedula"],
            "teacherName": teacher["name"],
            "fileName": original_name,
            "fileUrl": f"/uploads/{stored_name}" if stored_name else "",
            "createdAt": datetime.now().isoformat(timespec="seconds"),
        }
        guides = read_guides()
        guides.insert(0, guide)
        write_guides(guides)
        self.send_json(guide, HTTPStatus.CREATED)

    def do_PUT(self) -> None:
        if not self.path.startswith("/api/guides/"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        guide_id = self.path.rsplit("/", 1)[-1]
        guides = read_guides()
        guide = next((item for item in guides if item.get("id") == guide_id), None)
        if not guide:
            self.send_json({"error": "Guia no encontrada."}, HTTPStatus.NOT_FOUND)
            return
        if not self.can_manage_guide(guide):
            self.send_json({"error": "No tienes permiso para editar esta guia."}, HTTPStatus.FORBIDDEN)
            return

        fields, files = self.parse_multipart_form()
        title = fields.get("title", "").strip()
        subject = fields.get("subject", "").strip()
        grade = fields.get("grade", "").strip()
        description = fields.get("description", "").strip()
        if not title or not subject or not grade:
            self.send_json({"error": "Titulo, materia y grado son obligatorios."}, HTTPStatus.BAD_REQUEST)
            return

        guide["title"] = title
        guide["subject"] = subject
        guide["grade"] = grade
        guide["description"] = description
        guide["updatedAt"] = datetime.now().isoformat(timespec="seconds")

        file_item = files.get("file")
        if file_item and file_item["filename"]:
            if guide.get("fileUrl"):
                self.delete_uploaded_file(guide["fileUrl"])
            original_name = clean_filename(file_item["filename"])
            stored_name = f"{uuid.uuid4().hex}_{original_name}"
            with (UPLOADS_DIR / stored_name).open("wb") as output:
                output.write(file_item["content"])
            guide["fileName"] = original_name
            guide["fileUrl"] = f"/uploads/{stored_name}"

        write_guides(guides)
        self.send_json(guide)

    def do_DELETE(self) -> None:
        if not self.path.startswith("/api/guides/"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        guide_id = self.path.rsplit("/", 1)[-1]
        guides = read_guides()
        next_guides = [guide for guide in guides if guide.get("id") != guide_id]
        if len(next_guides) == len(guides):
            self.send_json({"error": "Guia no encontrada."}, HTTPStatus.NOT_FOUND)
            return

        removed = next(guide for guide in guides if guide.get("id") == guide_id)
        if not self.can_manage_guide(removed):
            self.send_json({"error": "No tienes permiso para eliminar esta guia."}, HTTPStatus.FORBIDDEN)
            return
        if removed.get("fileUrl"):
            self.delete_uploaded_file(removed["fileUrl"])
        write_guides(next_guides)
        self.send_json({"ok": True})

    def create_teacher(self) -> None:
        if not self.is_admin_request():
            self.send_json({"error": "Solo el superusuario puede registrar docentes."}, HTTPStatus.UNAUTHORIZED)
            return

        fields, _files = self.parse_multipart_form()
        name = fields.get("name", "").strip()
        cedula = clean_id(fields.get("cedula", ""))
        subject = fields.get("subject", "").strip()
        if not name or not cedula:
            self.send_json({"error": "Nombre y cedula son obligatorios."}, HTTPStatus.BAD_REQUEST)
            return

        teachers = read_teachers()
        existing = self.find_teacher(cedula)
        if existing:
            existing["name"] = name
            existing["subject"] = subject
            existing["updatedAt"] = datetime.now().isoformat(timespec="seconds")
            teachers = [existing if clean_id(t.get("cedula", "")) == cedula else t for t in teachers]
        else:
            existing = {
                "id": uuid.uuid4().hex,
                "name": name,
                "cedula": cedula,
                "subject": subject,
                "createdAt": datetime.now().isoformat(timespec="seconds"),
            }
            teachers.insert(0, existing)
        write_teachers(teachers)
        self.send_json(existing, HTTPStatus.CREATED)

    def login_teacher(self) -> None:
        fields, _files = self.parse_multipart_form()
        cedula = clean_id(fields.get("cedula", ""))
        teacher = self.find_teacher(cedula)
        if not teacher:
            self.send_json({"error": "No hay un docente registrado con esa cedula."}, HTTPStatus.NOT_FOUND)
            return
        self.send_json(teacher)

    def find_teacher(self, cedula: str) -> dict | None:
        if not cedula:
            return None
        for teacher in read_teachers():
            if clean_id(teacher.get("cedula", "")) == cedula:
                return teacher
        return None

    def is_admin_request(self) -> bool:
        return (
            self.headers.get("X-Admin-User", "") == ADMIN_USER
            and self.headers.get("X-Admin-Password", "") == ADMIN_PASSWORD
        )

    def can_manage_guide(self, guide: dict) -> bool:
        if self.is_admin_request():
            return True
        teacher_id = clean_id(self.headers.get("X-Teacher-Id", ""))
        if not self.find_teacher(teacher_id):
            return False
        owner_id = clean_id(guide.get("teacherCedula", ""))
        return bool(owner_id and owner_id == teacher_id)

    def delete_uploaded_file(self, file_url: str) -> None:
        stored_name = file_url.removeprefix("/uploads/")
        file_path = (UPLOADS_DIR / stored_name).resolve()
        if UPLOADS_DIR.resolve() in file_path.parents and file_path.exists():
            file_path.unlink()

    def parse_multipart_form(self) -> tuple[dict[str, str], dict[str, dict]]:
        content_type = self.headers.get("Content-Type", "")
        content_length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(content_length)
        message = BytesParser(policy=default).parsebytes(
            b"Content-Type: "
            + content_type.encode("utf-8")
            + b"\r\nMIME-Version: 1.0\r\n\r\n"
            + body
        )

        fields: dict[str, str] = {}
        files: dict[str, dict] = {}
        for part in message.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if not name:
                continue
            filename = part.get_filename()
            payload = part.get_payload(decode=True) or b""
            if filename:
                files[name] = {"filename": filename, "content": payload}
            else:
                charset = part.get_content_charset() or "utf-8"
                fields[name] = payload.decode(charset, errors="replace")
        return fields, files

    def send_json(self, data: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def main() -> None:
    ensure_storage()
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), GuiaHandler)
    print(f"Aplicacion de guias lista en http://localhost:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
