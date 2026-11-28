# Saca un respaldo de su base de datos LOCAL (PostgreSQL de Windows) en backups\vidasana.dump,
# para restaurarlo dentro del contenedor y tener los mismos datos (usuarios, IA, catálogo...).
# Uso:  .\respaldar_bd.ps1
$ErrorActionPreference = 'Stop'
$c = Get-Content -Raw -Encoding UTF8 credenciales.json | ConvertFrom-Json
$usuario = if ($c.POSTGRES_USER) { $c.POSTGRES_USER } else { 'postgres' }

# Busca pg_dump: primero el de credenciales.json, luego el PATH, luego las carpetas típicas.
$pgdump = $c.PG_DUMP_CMD
if (-not $pgdump) { $pgdump = (Get-Command pg_dump -ErrorAction SilentlyContinue).Source }
if (-not $pgdump) {
    $pgdump = Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\pg_dump.exe' -ErrorAction SilentlyContinue |
              Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $pgdump) { throw 'No encontré pg_dump.exe. Revise la carpeta C:\Program Files\PostgreSQL\<versión>\bin' }

New-Item -ItemType Directory -Force backups | Out-Null
$env:PGPASSWORD = $c.POSTGRES_PASSWORD
& $pgdump -U $usuario -h localhost -p $c.POSTGRES_PORT -Fc --no-owner --no-privileges -f backups\vidasana.dump $c.POSTGRES_DBNAME
Remove-Item Env:PGPASSWORD
if ($LASTEXITCODE -ne 0) { throw 'pg_dump falló.' }
Write-Host "Respaldo creado: backups\vidasana.dump ($([math]::Round((Get-Item backups\vidasana.dump).Length/1MB,1)) MB)" -ForegroundColor Green
Write-Host "Usado: $pgdump"
