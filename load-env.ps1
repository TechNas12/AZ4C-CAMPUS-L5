# Loads KEY=value lines from .env into THIS terminal's environment, so llm.py can read them with os.environ.
# llm.py itself never reads .env. Usage, from the project folder:   .\load-env.ps1
# Prints only the variable names it set, never the values.
param([string]$Path = (Join-Path $PSScriptRoot ".env"))

if (-not (Test-Path $Path)) {
    Write-Error "No .env found at $Path. Copy .env.example to .env and fill it in."
    return
}

$loaded = @()
foreach ($line in Get-Content $Path) {
    $line = $line.Trim()
    if ($line -eq "" -or $line.StartsWith("#")) { continue }      # skip blank lines and comments
    $name, $value = $line -split "=", 2                            # split on the FIRST "=" only
    $name = $name.Trim()
    $value = "$value".Trim().Trim('"').Trim("'")                   # allow KEY="value" or KEY='value'
    if ($value -eq "") { continue }                                # leave empty settings unset
    Set-Item -Path "env:$name" -Value $value
    $loaded += $name
}
Write-Host "Loaded into this terminal: $($loaded -join ', ')"
