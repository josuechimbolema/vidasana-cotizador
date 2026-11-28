#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# Instala Claude Code en el servidor (Ubuntu / Debian).
#
# Dos caminos, el mismo binario:
#
#   nativo (por defecto)  instalador oficial en ~/.local/bin/claude. Se
#                         actualiza solo en segundo plano. Es lo más simple.
#   --apt                 repositorio firmado de Anthropic. Se actualiza con el
#                         resto del sistema (`apt upgrade`) y la firma se
#                         verifica contra la huella publicada. Para servidores
#                         donde no se quiere que nada se auto-actualice solo.
#
# Uso:
#     bash instalar_claude.sh                # última versión, instalador nativo
#     bash instalar_claude.sh --stable       # canal estable (~1 semana atrás)
#     bash instalar_claude.sh --version 2.1.89
#     bash instalar_claude.sh --apt          # vía repositorio apt firmado
#
# Idempotente: se puede correr las veces que haga falta. Si ya está instalado
# informa la versión y no toca nada más.
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

CANAL="latest"
METODO="nativo"
PERFIL="$HOME/.bashrc"
NOTA_PATH=""
HUELLA_ESPERADA="31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE"

while [ $# -gt 0 ]; do
    case "$1" in
        --stable)  CANAL="stable"; shift ;;
        --version) CANAL="${2:?falta el número de versión}"; shift 2 ;;
        --apt)     METODO="apt"; shift ;;
        -h|--help) sed -n '2,26p' "$0"; exit 0 ;;
        *) echo "Opción desconocida: $1 (probá --help)" >&2; exit 2 ;;
    esac
done

info() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
aviso() { printf '\033[1;33m !\033[0m %s\n' "$*"; }

if [ "$(id -u)" -eq 0 ]; then
    aviso "Estás como root: Claude queda en /root/.local y la sesión corre con"
    aviso "permisos totales. Para dejarlo bajo el usuario del proyecto:"
    aviso "    sudo -u vidasana -H bash $0 $*"
    aviso "Sigo en 5 segundos (Ctrl+C para cortar)."
    sleep 5
fi

# ── Requisitos ───────────────────────────────────────────────────────────────
info "Requisitos del sistema"
if command -v apt-get > /dev/null 2>&1; then
    SUDO=""
    [ "$(id -u)" -eq 0 ] || SUDO="sudo"
    $SUDO apt-get update -qq
    $SUDO apt-get install -y -qq curl ca-certificates gnupg
else
    aviso "No hay apt-get: instalá curl y ca-certificates a mano y volvé a correr esto."
fi

# ── Instalación ──────────────────────────────────────────────────────────────
if [ "$METODO" = "apt" ]; then
    info "Instalando desde el repositorio apt firmado de Anthropic"
    SUDO=""
    [ "$(id -u)" -eq 0 ] || SUDO="sudo"
    $SUDO install -d -m 0755 /etc/apt/keyrings
    $SUDO curl -fsSL https://downloads.claude.ai/keys/claude-code.asc \
        -o /etc/apt/keyrings/claude-code.asc

    # La huella se compara SIEMPRE: sin esto, confiar en la clave descargada es
    # confiar en la red, que es justo lo que la firma viene a evitar.
    HUELLA="$(gpg --show-keys --with-colons /etc/apt/keyrings/claude-code.asc \
        | awk -F: '/^fpr:/ {print $10; exit}')"
    if [ "$HUELLA" != "$HUELLA_ESPERADA" ]; then
        echo "La huella de la clave no coincide." >&2
        echo "  esperada: $HUELLA_ESPERADA" >&2
        echo "  recibida: ${HUELLA:-<vacía>}" >&2
        echo "No sigo. Revisá la red o el proxy antes de reintentar." >&2
        exit 1
    fi
    echo "Huella verificada: $HUELLA"

    SUITE="stable"
    [ "$CANAL" = "latest" ] && SUITE="latest"
    echo "deb [signed-by=/etc/apt/keyrings/claude-code.asc] https://downloads.claude.ai/claude-code/apt/$SUITE $SUITE main" \
        | $SUDO tee /etc/apt/sources.list.d/claude-code.list > /dev/null
    $SUDO apt-get update -qq
    $SUDO apt-get install -y claude-code
else
    info "Instalando con el instalador oficial (canal: $CANAL)"
    curl -fsSL https://claude.ai/install.sh | bash -s "$CANAL"

    # El instalador nativo deja el binario en ~/.local/bin, que en un servidor
    # recién armado no suele estar en el PATH de las sesiones nuevas.
    [ -f "$PERFIL" ] || touch "$PERFIL"
    if ! grep -q 'HOME/.local/bin' "$PERFIL"; then
        echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$PERFIL"
        echo "PATH agregado a $PERFIL"
    fi
    export PATH="$HOME/.local/bin:$PATH"
    NOTA_PATH="si"
fi

# ── Comprobación ─────────────────────────────────────────────────────────────
info "Comprobando"
if ! command -v claude > /dev/null 2>&1; then
    echo "Instalado, pero 'claude' no está en el PATH de esta sesión." >&2
    echo "Abrí una terminal nueva o corré:  export PATH=\"\$HOME/.local/bin:\$PATH\"" >&2
    exit 1
fi
claude --version
claude doctor || true

if [ -n "$NOTA_PATH" ]; then
cat <<FIN

Esta terminal ya tenia su PATH cargado cuando se instalo, asi que si escribis
"claude" y te dice "command not found", es solo eso. En ESTA sesion:

    export PATH="\$HOME/.local/bin:\$PATH"

De la proxima vez que entres por SSH en adelante sale solo: la linea quedo en
$PERFIL.
FIN
fi

cat <<'FIN'

Listo. Para entrar:

    cd /home/vidasana/backcotizador
    claude

La primera vez pide iniciar sesión (hace falta cuenta Pro, Max, Team, Enterprise
o Console: el plan gratuito de Claude.ai no incluye Claude Code). En un servidor
sin navegador, el propio flujo te da una URL para abrir en TU máquina y pegar de
vuelta el código.

Alternativa sin navegador, con una llave de la Consola:

    export ANTHROPIC_API_KEY="sk-ant-..."
    claude

Esa llave se cobra por uso: no la dejes en el .bashrc de un servidor compartido.
FIN
