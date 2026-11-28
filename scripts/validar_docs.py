# -*- coding: utf-8 -*-
"""Valida el vault de documentacion (.ai/docs/) contra el codigo real del repo.

Idempotente y de solo lectura, salvo con --links (regenera un bloque de
_mapa_codigo.md). No toca la base de datos ni levanta Django.

Uso:
    python scripts/validar_docs.py            valida y reporta
    python scripts/validar_docs.py --links    ademas regenera los accesos directos
"""
import io
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(REPO, ".ai", "docs")

EXTENSIONES = (".py", ".html", ".css", ".js", ".json", ".php", ".md", ".txt")
IGNORAR_PREFIJOS = ("http", "www.", "media/", "static/admin", "node_modules")
CAMPOS_OBLIGATORIOS = ("tags", "estado", "actualizado", "resumen")
ESTADOS_VALIDOS = ("vigente", "vivo", "parcial", "backlog", "pendiente", "historico", "archivado")

PATRON_RUTA = re.compile(r"`([a-z_][a-z0-9_]*(?:/[A-Za-z0-9_.\-]+)+)`")
PATRON_WIKILINK = re.compile(r"\[\[([^\]|#]+)")
PATRON_REF_VIEJA = re.compile(r"`([a-z0-9_\-]+)\.md`")
PATRON_BLOQUE_CODIGO = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)
PATRON_MEMORIA = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)+$")

_indice_sufijos = None


def indice_sufijos():
    """Mapa 'cola de ruta' -> True para resolver rutas citadas sin el prefijo de la app."""
    global _indice_sufijos
    if _indice_sufijos is not None:
        return _indice_sufijos
    _indice_sufijos = set()
    saltar = {".git", "__pycache__", "node_modules", "venv", "staticfiles", "media",
              "logs", "backups", ".idea", ".obsidian", "migrations"}
    for raiz, dirs, archivos in os.walk(REPO):
        dirs[:] = [d for d in dirs if d not in saltar]
        rel = os.path.relpath(raiz, REPO).replace(os.sep, "/")
        for archivo in archivos:
            ruta = archivo if rel == "." else rel + "/" + archivo
            partes = ruta.split("/")
            for i in range(len(partes)):
                _indice_sufijos.add("/".join(partes[i:]))
    return _indice_sufijos


def leer_frontmatter(texto):
    """Devuelve (dict_frontmatter, cuerpo). Parser minimo: claves planas y listas '  - '."""
    if not texto.startswith("---\n"):
        return {}, texto
    fin = texto.find("\n---\n", 4)
    if fin == -1:
        return {}, texto

    datos = {}
    clave_lista = None
    for linea in texto[4:fin].split("\n"):
        if linea.startswith("  - ") and clave_lista:
            datos[clave_lista].append(linea[4:].strip())
            continue
        if ":" in linea:
            clave, _, valor = linea.partition(":")
            clave = clave.strip()
            valor = valor.strip()
            if valor:
                datos[clave] = valor
                clave_lista = None
            else:
                datos[clave] = []
                clave_lista = clave
    return datos, texto[fin + 5:]


def existe(ruta):
    return os.path.exists(os.path.join(REPO, ruta.replace("/", os.sep)))


def main():
    docs = sorted(f for f in os.listdir(DOCS) if f.endswith(".md"))
    nombres = set(f[:-3] for f in docs)

    rutas_muertas = []
    frontmatter_incompleto = []
    estados_invalidos = []
    wikilinks_rotos = []
    wikilinks_memoria = []
    refs_viejas = []
    declarado = {}

    for archivo in docs:
        nombre = archivo[:-3]
        with io.open(os.path.join(DOCS, archivo), encoding="utf-8") as fh:
            texto = fh.read()
        meta, cuerpo = leer_frontmatter(texto)

        faltantes = [c for c in CAMPOS_OBLIGATORIOS if not meta.get(c)]
        if faltantes:
            frontmatter_incompleto.append((nombre, ", ".join(faltantes)))

        estado = meta.get("estado")
        if estado and estado not in ESTADOS_VALIDOS:
            estados_invalidos.append((nombre, estado))

        for ruta in meta.get("codigo", []):
            if existe(ruta):
                declarado.setdefault(ruta, []).append(nombre)
            else:
                rutas_muertas.append((nombre, ruta, "frontmatter"))

        prosa = PATRON_BLOQUE_CODIGO.sub("", cuerpo)

        for ruta in set(PATRON_RUTA.findall(prosa)):
            if ruta.startswith(IGNORAR_PREFIJOS) or not ruta.endswith(EXTENSIONES):
                continue
            if existe(ruta) or ruta in indice_sufijos():
                continue
            rutas_muertas.append((nombre, ruta, "cuerpo"))

        sin_codigo = re.sub(r"`[^`\n]*`", "", prosa)
        for destino in set(PATRON_WIKILINK.findall(sin_codigo)):
            destino = destino.strip()
            if destino in nombres or destino.upper().startswith("IMAGEN"):
                continue
            if PATRON_MEMORIA.match(destino):
                wikilinks_memoria.append((nombre, destino))
            else:
                wikilinks_rotos.append((nombre, destino))

        for ref in set(PATRON_REF_VIEJA.findall(prosa)):
            if ref in nombres:
                refs_viejas.append((nombre, ref))

    def bloque(titulo, filas, formato):
        print("\n%s (%d)" % (titulo, len(filas)))
        if not filas:
            print("  ok")
            return
        for fila in sorted(filas):
            print("  " + formato % fila)

    print("Vault: %s  (%d docs)" % (DOCS, len(docs)))
    bloque("Rutas de codigo que ya no existen", rutas_muertas, "%-38s %-55s [%s]")
    bloque("Frontmatter incompleto", frontmatter_incompleto, "%-38s faltan: %s")
    bloque("Estados invalidos", estados_invalidos, "%-38s %s")
    bloque("Wikilinks a docs inexistentes", wikilinks_rotos, "%-38s -> [[%s]]")
    bloque("Wikilinks a memorias del asistente (informativo)", wikilinks_memoria, "%-38s -> [[%s]]")
    bloque("Referencias viejas `doc.md` (deberian ser [[doc]])", refs_viejas, "%-38s `%s.md`")

    if "--links" in sys.argv:
        ruta_mapa = os.path.join(DOCS, "_mapa_codigo.md")
        with io.open(ruta_mapa, encoding="utf-8") as fh:
            mapa = fh.read()
        lineas = []
        for ruta in sorted(declarado):
            absoluta = os.path.join(REPO, ruta.replace("/", os.sep))
            url = "file:///" + absoluta.replace("\\", "/").replace(" ", "%20")
            docs_ruta = ", ".join("[[%s]]" % d for d in sorted(declarado[ruta]))
            lineas.append("- [%s](%s) — %s" % (ruta, url, docs_ruta))
        nuevo = "<!--LINKS-->\n" + "\n".join(lineas) + "\n<!--/LINKS-->"
        mapa = re.sub(r"<!--LINKS-->.*?<!--/LINKS-->", nuevo, mapa, flags=re.DOTALL)
        with io.open(ruta_mapa, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(mapa)
        print("\nAccesos directos regenerados en _mapa_codigo.md (%d rutas)" % len(lineas))

    total = len(rutas_muertas) + len(frontmatter_incompleto) + len(estados_invalidos) + len(wikilinks_rotos)
    print("\nProblemas: %d" % total)
    if refs_viejas:
        print("Sugerencia: pasar esas referencias a wikilinks para que cuenten en los backlinks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
