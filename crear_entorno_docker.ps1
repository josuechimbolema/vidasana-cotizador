# Crea credenciales.docker.json y .env a partir de su credenciales.json.
# Uso (en C:\backcotizador-master):   .\crear_entorno_docker.ps1
# No muestra ni copia contraseñas en pantalla. Ninguno de los dos archivos se sube a GitHub.
$ErrorActionPreference = 'Stop'

if (-not (Test-Path credenciales.json)) { throw 'No encuentro credenciales.json en esta carpeta.' }
$c = Get-Content -Raw -Encoding UTF8 credenciales.json | ConvertFrom-Json

function Fijar($obj, $nombre, $valor) {
    if ($obj.PSObject.Properties[$nombre]) { $obj.$nombre = $valor }
    else { $obj | Add-Member -NotePropertyName $nombre -NotePropertyValue $valor }
}

if (-not $c.POSTGRES_USER) { Fijar $c 'POSTGRES_USER' 'postgres' }
Fijar $c 'POSTGRES_HOST' 'db'          # el contenedor de PostgreSQL
Fijar $c 'POSTGRES_PORT' '5432'
Fijar $c 'DEBUG' $false               # modo producción: estáticos los sirve Nginx
Fijar $c 'USE_SSL' $false             # en local no hay HTTPS
Fijar $c 'WINDOWS' $false
Fijar $c 'PG_DUMP_CMD' ''

# UTF-8 SIN BOM: Python no lee el JSON si el archivo empieza con BOM.
$utf8 = New-Object System.Text.UTF8Encoding $false
[IO.File]::WriteAllText((Join-Path $PWD 'credenciales.docker.json'), ($c | ConvertTo-Json -Depth 10), $utf8)

$envTxt = "POSTGRES_DB='$($c.POSTGRES_DBNAME)'`nPOSTGRES_USER='$($c.POSTGRES_USER)'`nPOSTGRES_PASSWORD='$($c.POSTGRES_PASSWORD)'`n"
[IO.File]::WriteAllText((Join-Path $PWD '.env'), $envTxt, $utf8)

Write-Host 'Listo: credenciales.docker.json y .env creados.' -ForegroundColor Green
Write-Host "Base de datos: $($c.POSTGRES_DBNAME) | usuario: $($c.POSTGRES_USER)"
