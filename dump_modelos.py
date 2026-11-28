from django.apps import apps

lineas = []
for m in apps.get_models():
    lineas.append(f"\n## {m._meta.label}")
    for f in m._meta.get_fields():
        if f.auto_created and not f.concrete:
            continue
        # Salta campos que no sean columnas de base de datos reales (como GenericForeignKey)
        if not hasattr(f, "get_internal_type"):
            continue
        rel = f" -> {f.related_model._meta.label}" if f.is_relation and f.related_model else ""
        lineas.append(f"  {f.name}: {f.get_internal_type()}{rel}")

with open("modelos.txt", "w", encoding="utf-8") as archivo:
    archivo.write("\n".join(lineas))
print("Listo:", len(lineas), "líneas escritas en modelos.txt")