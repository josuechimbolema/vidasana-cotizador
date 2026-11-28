# -*- coding: utf-8 -*-
"""Hook PostToolUse: avisa que docs de .ai/docs/ documentan el archivo recien editado.

Lee el JSON del hook por stdin, resuelve el archivo tocado y lo cruza contra el campo
codigo: del frontmatter de cada doc del vault. Si hay coincidencia devuelve un
additionalContext para el asistente. Silencioso si no hay nada que avisar.
"""
import io
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(REPO, ".ai", "docs")


def docs_del_archivo(relativo):
    exactos = []
    por_carpeta = []
    if not os.path.isdir(DOCS):
        return []
    for archivo in sorted(os.listdir(DOCS)):
        if not archivo.endswith(".md"):
            continue
        try:
            with io.open(os.path.join(DOCS, archivo), encoding="utf-8") as fh:
                cabecera = fh.read(4000)
        except Exception:
            continue
        if not cabecera.startswith("---\n"):
            continue
        fin = cabecera.find("\n---\n", 4)
        if fin == -1:
            continue

        rutas = []
        dentro = False
        for linea in cabecera[4:fin].split("\n"):
            if linea.startswith("codigo:"):
                dentro = True
                continue
            if dentro:
                if linea.startswith("  - "):
                    rutas.append(linea[4:].strip())
                    continue
                dentro = False

        if relativo in rutas:
            exactos.append(archivo[:-3])
            continue
        for ruta in rutas:
            if ruta.endswith("/") and relativo.startswith(ruta):
                por_carpeta.append(archivo[:-3])
                break
    return exactos or por_carpeta


def main():
    try:
        datos = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0

    entrada = datos.get("tool_input") or {}
    respuesta = datos.get("tool_response") or {}
    ruta = respuesta.get("filePath") or entrada.get("file_path") or ""
    if not ruta:
        return 0

    try:
        relativo = os.path.relpath(os.path.abspath(ruta), REPO).replace(os.sep, "/")
    except ValueError:
        return 0
    if relativo.startswith(".."):
        return 0
    if relativo.startswith(".ai/docs/"):
        return 0

    encontrados = docs_del_archivo(relativo)
    if not encontrados:
        return 0

    lista = ", ".join("`.ai/docs/%s.md`" % d for d in encontrados)
    mensaje = (
        u"Documentacion viva: acabas de tocar `%s`, declarado en el frontmatter `codigo:` de %s. "
        u"Si el cambio altera lo descrito ahi, actualiza esos docs en ESTE mismo cambio y "
        u"refresca su campo `actualizado:`." % (relativo, lista)
    )
    print(json.dumps({
        "suppressOutput": True,
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": mensaje,
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
